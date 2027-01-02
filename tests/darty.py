"""Darty, der Sprachassistent: versteht er die Saetze, und stimmt danach der Spielstand?

python tests/darty.py     Braucht playwright. CHROMIUM: Pfad zu einem vorhandenen Browser.
Die Spracherkennung des Browsers ist hier nachgebaut, sie "hoert" die Saetze aus dem Test."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

PROGRAMM = Path(__file__).resolve().parents[1] / "autodart.py"
ADRESSE = "http://localhost:8000/"
OHR = """window.gestartet=0;window.SpeechRecognition=class{static async available(o){window.gefragt=o;return'available'}static async install(){return true}
 start(){window.lokal=this.processLocally;if(this.continuous){window.lauscher=this;window.gestartet++;setTimeout(()=>this.onstart(),5);return}
 setTimeout(()=>{if(window.satz==='gesperrt')this.onerror({error:'not-allowed'});
 else if(window.satz){const r=[window.satz.map(t=>({transcript:t}))];window.satz=null;this.onresult({results:r})}this.onend()},30)}stop(){}abort(){if(window.lauscher==this)window.lauscher=null}}"""

# Satz, Darts der Aufnahme, erwartet: (Dart ab 0, Feld), Name der Aktion oder "?" fuer eine Rueckfrage
D = ["20", "5", "1"]
SAETZE = [
    ("Dart 2 war Triple 20", D, (1, "T20")), ("Dart zwei war eine Triple zwanzig", D, (1, "T20")),
    ("Der zweite Dart war Doppel 16.", D, (1, "D16")), ("Der 3. Dart war die 19", D, (2, "19")),
    ("Dart 1 ist T20", D, (0, "T20")), ("Dart 1 war eine einfache 20", D, (0, "20")),
    ("Dart 3 war Doppelzwanzig", D, (2, "D20")), ("Dart drei war dreifach neunzehn", D, (2, "T19")),
    ("Dart 1 war Trippel 20", D, (0, "T20")), ("Dart 1 war Triplezwanzig", D, (0, "T20")),
    ("dart 220", D, (1, "20")), ("Dart 2 war Bullseye", D, (1, "Bull")), ("Dart 2 war Bull's Eye", D, (1, "Bull")),
    ("Dart 2 war Single Bull", D, (1, "25")), ("Dart 2 war die 25", D, (1, "25")), ("Dart 2 war Doppel Bull", D, (1, "Bull")),
    ("Dart 2 ging daneben", D, (1, "0")), ("Dart 2 war ein Fehlwurf", D, (1, "0")), ("Dart 2 hat nicht getroffen", D, (1, "0")),
    ("20 statt 5", D, (1, "20")), ("Triple 20 statt 20", D, (0, "T20")), ("Das war nicht die 5, sondern die 20", D, (1, "20")),
    ("Statt der 1 war es die 18", D, (2, "18")), ("Dart 2 war keine 5 sondern Triple 5", D, (1, "T5")),
    ("Das war Triple 1", D, (2, "T1")), ("Der letzte Dart war Triple 18", D, (2, "T18")),
    ("Dart 3 war Triple 20", ["20", "20"], (2, "T20")), ("Triple 20 fehlt", ["20", "20"], (2, "T20")),
    ("Dart 1 war Doppel eins", D, (0, "D1")), ("Dart 2 war Triple drei", D, (1, "T3")), ("Dart 2 war Doppel 2", D, (1, "D2")),
    ("20 statt 5", ["5", "5"], "?"), ("20 statt 7", D, "?"), ("Dart 2 war Triple 25", D, "?"), ("Dart 2 war 21", D, "?"),
    ("Dart 2 war falsch", D, "?"), ("Dart 1 war 20 und Dart 2 war 5", D, "?"), ("Dart 2 war 20 oder 5", D, "?"),
    ("Nächster Spieler", D, "weiter"), ("Nächster Spieler bitte", D, "weiter"), ("weiter", D, "weiter"),
    ("Wie viel Rest habe ich?", D, "rest"), ("Wieviel brauche ich noch", D, "rest"),
    ("Letzten Dart zurücknehmen", D, "zurueck"), ("Lösch den letzten Dart weg", D, "zurueck"),
    ("Wie wird das Wetter", D, None), ("Hallo Darty", D, None),
    ("Um 20 Uhr kommt Besuch", D, None), ("Triple 19 bitte", D, (2, "T19"))]

# Satz, Ansicht, erwartet. Ansicht "kamera": die Einrichtung ist offen
BEFEHLE = [
    ("Zurück zum Menü", "spiel", "gehe wohin="), ("Öffne den Online Modus", "", "gehe wohin=online"),
    ("Training", "", "gehe wohin=training"), ("Zeig mir die Rangliste", "", "info was=rangliste"),
    ("Starte 501 mit Flo und Max", "", "spiel modus=offline los=True start=501 namen=['Flo', 'Max']"),
    ("501 mit flo und max", "", "spiel modus=offline los=True start=501 namen=['Flo', 'Max']"),
    ("Starte ein Spiel mit Flo, Max und Tim 301 ohne Doppel", "",
     "spiel modus=offline los=True start=301 doppel=False namen=['Flo', 'Max', 'Tim']"),
    ("Starte Highscore", "", "spiel modus=training los=True training=punkte"),
    ("Rund um die Uhr mit Flo", "", "spiel modus=training los=False training=uhr namen=['Flo']"),
    ("Flo gegen Max", "ranked", "spiel modus=ranked los=False namen=['Flo', 'Max']"),
    ("Füge Max und Tim hinzu", "offline", "spielerdazu namen=['Max', 'Tim']"), ("Max entfernen", "offline", "spielerweg name=Max"),
    ("Ohne Doppel, drei Legs", "offline", "spiel modus=offline los=False doppel=False legs=3"),
    ("Spiel starten", "offline", "spiel modus=offline los=True"), ("Spiel starten", "", "was"),
    ("Revanche", "spiel", "leg"), ("Kamera einrichten", "", "kamera wie=an"), ("Schalte die Kamera aus", "", "kamera wie=aus"),
    ("Raster passt", "kamera", "kknopf was=passt"), ("Wie steht es?", "spiel", "info was=stand"),
    ("Triple 20 eintragen", "spiel", "wurf"), ("Andere Stimme", "", "stimme wie=andere"), ("Stimme einstellen", "", "einstellungen an=True"),
    ("Zurück", "assistent", "einstellungen an=False"), ("Kamera einstellen", "", "kamera wie=an"), ("Danke", "", "schluss"),
    ("Verbindung beenden", "online", "trennen"), ("Dart 2 war Triple 20", "spiel", None), ("20 statt 5", "spiel", None),
    ("Das war Triple 20", "spiel", None), ("Dart 2 war Doppel 16", "offline", None), ("Nächster Spieler", "spiel", None),
    ("Letzten Dart zurücknehmen", "spiel", None), ("Wie viel Rest habe ich", "spiel", None), ("Wie wird das Wetter", "", None)]


def post(weg, daten):
    a = urllib.request.Request(ADRESSE + "api/" + weg, json.dumps(daten).encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(a, timeout=5).read()


def steuern(s, sagen, stand):
    """Die App nur mit der Stimme bedienen."""
    ansicht = lambda: s.evaluate("ansicht")
    sagen("Zurück zum Menü")
    assert ansicht() == ""
    sagen("Offline Modus")
    assert ansicht() == "offline"
    sagen("Mit Anna und Ben")
    sagen("Chris hinzufügen")
    sagen("Ben entfernen")
    sagen("301 ohne Doppel, 3 Legs")
    assert s.evaluate("[namen().join(),gewaehlt('start'),gewaehlt('legs'),$('dopp').checked]") == ["Anna,Chris", "301", "3", False]
    assert "Anna beginnt" in sagen("Spiel starten") and ansicht() == "spiel"
    stand(0, None, None, 301, 301)
    sagen("Triple 20 eintragen")
    stand(0, None, "T20", 241, 301)
    assert "Ben hat" in sagen("Wie steht es?").replace("Chris", "Ben")
    assert "Es läuft noch ein Spiel" in sagen("Starte 501 mit Dora und Emil")   # nichts ohne Rueckfrage beenden
    s.evaluate("window.satz=['nein']")
    s.wait_for_function("document.getElementById('cantwort').textContent.includes('lasse ich')", timeout=15000)
    stand(0, None, "T20", 241, 301)
    assert "Es läuft noch ein Spiel" in sagen("Starte 501 mit Dora und Emil")
    s.evaluate("window.satz=['ja']")
    s.wait_for_function("document.getElementById('cantwort').textContent.includes('Dora beginnt')", timeout=15000)
    stand(0, None, None, 501, 501)
    sagen("Starte Highscore mit Flo")
    assert s.evaluate("S.training.titel") == "Highscore"
    sagen("Zeig die Rangliste")
    assert ansicht() == "ranked"
    sagen("Sprich langsamer")
    assert s.evaluate("JSON.parse(localStorage.easydartsStimme).tempo") == .8
    sagen("Sei still")
    assert s.evaluate("JSON.parse(localStorage.easydartsStimme).stumm")
    sagen("Einstellungen")                                              # eigene Seite, von Hand und per Sprache
    assert ansicht() == "assistent" and s.locator("#cseite").is_visible() and not s.locator("#claut").is_checked()
    s.click("#czu")
    s.check("#claut")
    assert s.evaluate("JSON.parse(localStorage.easydartsStimme).stumm") is False
    s.uncheck("#claut")
    s.click("#ceinstzu")
    s.wait_for_function("ansicht=='ranked'")
    s.click("#darty")
    s.click("#ceinst")
    s.wait_for_selector("#cseite")
    assert not s.locator("#cfenster").is_visible()
    s.check("#cimmer")                                                 # der Haken wirkt sofort, ohne das Fenster zu öffnen
    s.wait_for_function("$('cmarke').className=='an'")
    s.uncheck("#cimmer")
    assert s.evaluate("wache===null&&$('cmarke').className==''")
    s.evaluate("localStorage.removeItem('easydartsCally');gestartet=0;lauscher=null")   # wie frisch fuer hey_darty
    sagen("Zurück")
    assert ansicht() == "ranked"
    sagen("Kamera einrichten")
    s.wait_for_selector("#hier iframe")
    sagen("Abbrechen")
    assert not s.evaluate("!!kam")
    s.click("#czu")
    s.evaluate("location.hash='spiel'")
    print("App per Sprache bedient")


def hey_darty(s, stand, spiel, wurf):
    def hoeren(satz, final=True, nr=0):
        """Der Dauerlauscher bekommt einen Satz; nr: der wievielte seit seinem Start."""
        s.evaluate("""([t,f,n])=>{const l=lauscher;l.r=l.r||[];l.r[n]=Object.assign([{transcript:t}],{isFinal:f});l.onresult({resultIndex:n,results:l.r})}""",
                   [satz, final, nr])
    offen = lambda: s.locator("#cfenster").is_visible()
    lauscht = lambda: s.wait_for_function("window.lauscher&&document.getElementById('cmarke').className=='an'", timeout=15000)
    antwort = lambda t: s.wait_for_function("t=>document.getElementById('cantwort').textContent.includes(t)", arg=t, timeout=15000)

    spiel()
    wurf((0, -135), (0, -135))
    s.wait_for_timeout(500)
    assert not s.evaluate("window.gestartet"), "lauscht ohne Erlaubnis"
    s.evaluate("window.satz=null")
    s.click("#cmarke")                                                 # ein Klick schaltet es ein
    lauscht()
    for satz in ("Was für ein Wurf", "Dart 2 war Triple 20", "Hey Datum", "Darty wirft", "Alle hey", "Hey Cally", "okay Dart 2 war Triple 20", "Hey Darts ziehen"):
        hoeren(satz)
        assert not offen(), satz
    for name in ("Hey Darty", "hey Dati", "Hey, Daddy!", "Hi Darti", "heydarty", "Hallo Dartie", "na gut, hey Party", "Hey Dart"):
        assert s.evaluate("t=>WACHWORT.test(t)", name), name
    hoeren("hey Dati", False, 5)                                      # erst nur der Name, dann der ganze Satz
    assert offen()
    hoeren("Hey Dart 2 war Triple 20", True, 5)                          # der Name ging in "Dart" unter
    antwort("Dart 2 ist jetzt Triple 20 statt 20.")
    assert s.locator("#cverlauf p").all_inner_texts() == ["Was kann ich für dich tun?", "Dart 2 war Triple 20",
                                                          "Dart 2 ist jetzt Triple 20 statt 20."]
    stand(0, None, "20 T20", 421, 501)
    s.wait_for_selector("#cfenster", state="hidden", timeout=15000)
    lauscht()
    hoeren("Hey Darty")                                                # Pause nach dem Namen
    hoeren("Dart 1 war 5", True, 1)
    antwort("Dart 1 ist jetzt 5 statt 20.")
    s.click("#czu")
    lauscht()
    wurf((0, -103))
    s.evaluate("window.satz=['Dart 2']")                               # Rueckfrage: Darty hoert von selbst wieder zu
    hoeren("Hey Darty, 19 statt Triple 20")
    antwort("steht dort mehrmals")
    antwort("Dart 2 ist jetzt 19 statt Triple 20.")
    stand(0, None, "5 19 T20", 417, 501)
    s.click("#czu")
    lauscht()
    vorher = s.evaluate("gestartet")
    s.evaluate("lauscher.onend()")                                     # der Browser beendet das Zuhoeren
    s.wait_for_function("n=>gestartet>n", arg=vorher)
    s.reload()                                                         # bleibt nach dem Neuladen eingeschaltet
    lauscht()
    s.evaluate("sessionStorage.easydartsFern=1")                       # das gekoppelte Handy antwortet nicht auch noch
    s.reload()
    s.wait_for_function("typeof S!='undefined'&&S")
    s.wait_for_timeout(500)
    assert not s.evaluate("window.gestartet") and not s.evaluate("!document.getElementById('cimmerzeile').hidden")
    print("Hey Darty weckt, fragt nach und bleibt am Handy still")


def laufen(s):
    def sagen(*satz):
        if s.locator("#cfenster").is_visible():
            s.click("#czu")
        s.evaluate("t=>{window.satz=t}", satz[0] if satz == ("gesperrt",) else list(satz))
        s.click("#darty")
        s.click("#csprechen")
        s.wait_for_function("!['hoert','denkt'].includes(document.getElementById('cfenster').className)")
        time.sleep(.3)
        return s.locator("#cantwort").inner_text()

    def stand(*soll):
        ist = tuple(s.evaluate("[S.dran,S.sieger,S.letzte&&S.letzte.darts.map(d=>d.name).join(' '),...S.spieler.map(p=>p.rest)]"))
        assert ist == soll, (ist, soll)

    def spiel(punkte=501):
        post("spiel", {"spieler": ["Flo", "Max"], "start": punkte, "doppel_aus": True, "ziel_legs": 0})
        time.sleep(.3)

    wurf = lambda *orte: [post("aktion", {"typ": "wurf", "x": x, "y": y}) for x, y in orte]
    spiel()
    s.goto(ADRESSE + "#spiel")
    s.wait_for_function("typeof S!='undefined'&&S")
    for satz, darts, soll in SAETZE:
        v = s.evaluate("([a,b])=>verstehen(a,b)", [satz, darts])
        ist = v and ("?" if "frage" in v else (v["i"], v["feld"]) if v["art"] == "ansage" else v["art"])
        assert ist == soll, (satz, ist, soll)
    for f in ("20", "T20", "D1", "25", "Bull", "0", "T3", "D16"):      # die gesagte Stelle liegt auch wirklich im Feld
        assert s.evaluate("n=>api('aktion',{typ:'ansage',i:0,x:feldmitte(n)[0],y:feldmitte(n)[1]}).then(r=>r.ok)", f)
        time.sleep(.1)
        assert s.evaluate("S.letzte.darts[0].name") == f
    print(f"{len(SAETZE)} Sätze verstanden")

    for satz, wo, soll in BEFEHLE:
        c = s.evaluate("([a,b])=>befehl(a,b=='kamera'?'':b,b=='kamera')", [satz, wo])
        ist = c and " ".join([c.pop("tu")] + [f"{k}={v}" for k, v in c.items()])
        assert ist == soll, (satz, ist, soll)
    print(f"{len(BEFEHLE)} Befehle verstanden")

    s.click("#darty")                                                  # anklicken oeffnet nur, zugehoert wird noch nicht
    s.wait_for_timeout(200)
    assert s.locator("#csprechen").inner_text() == "Gespräch starten" and s.evaluate("window.lokal===undefined&&!window.gefragt")
    spiel()
    wurf((0, -135), (0, -135))
    assert sagen("Dart 2 war Triple 20") == "Dart 2 ist jetzt Triple 20 statt 20."
    assert s.evaluate("lokal&&gefragt.processLocally"), "Sprache bleibt nicht auf dem Gerät, obwohl es ginge"
    stand(0, None, "20 T20", 421, 501)
    sagen("Gart 3 quer", "Dart 3 war Triple 20")                       # erst die zweite Deutung ergibt Sinn
    stand(0, None, "20 T20 T20", 361, 501)
    sagen("Nächster Spieler")
    stand(1, None, "20 T20 T20", 361, 501)
    assert sagen("Dart 1 war Triple 20") == "Dart 1 von Flo ist jetzt Triple 20 statt 20."       # schon gezogen
    stand(1, None, "T20 T20 T20", 321, 501)
    assert "501" in sagen("Wie viel Rest habe ich?")
    assert "nicht verstanden" in sagen("Wie wird das Wetter?")
    assert "nichts gehört" in sagen()
    wurf((0, -135))                                                    # jetzt ist der Dart von Max gemeint
    sagen("Dart 1 war 5")
    stand(1, None, "5", 321, 496)
    sagen("Letzten Dart zurücknehmen")
    stand(1, None, "T20 T20 T20", 321, 501)

    spiel(170)
    wurf((0, -103), (0, -103), (0, -11))                               # 145, Rest 25: das war doch das Bull
    sagen("Nächster Spieler")
    sagen("Dart 3 war Bull")
    stand(1, 0, "T20 T20 Bull", 0, 170)
    sagen("Dart 3 war Single Bull")
    stand(1, None, "T20 T20 25", 25, 170)
    print("Korrekturen stimmen, auch nach dem Ziehen")

    spiel()
    steuern(s, sagen, stand)
    spiel(170)
    wurf((0, -103), (0, -103), (0, -11))
    sagen("Nächster Spieler")
    assert "gesperrt" in sagen("gesperrt")                             # ohne Mikrofon geht es mit Tippen
    s.fill("#csatz", "Dart 3 war Bull")
    s.press("#csatz", "Enter")
    time.sleep(.3)
    stand(1, 0, "T20 T20 Bull", 0, 170)
    s.wait_for_selector("#cfenster", state="hidden", timeout=15000)    # schliesst sich nach getaner Arbeit
    print("Tippen geht, Fenster schließt sich von selbst")
    hey_darty(s, stand, spiel, wurf)


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:     # Kopie, damit der Spielstand unberuehrt bleibt
    shutil.copy(PROGRAMM, t)
    p = subprocess.Popen([sys.executable, str(Path(t) / "autodart.py"), "--kern", "--kein-update", "--kein-browser"],
                         stdout=subprocess.DEVNULL)
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(ADRESSE, timeout=5).read()
                break
            except OSError:
                time.sleep(.5)
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
            s = b.new_context(permissions=["microphone"]).new_page()
            fehler = []
            s.on("pageerror", lambda e: fehler.append(str(e)))
            s.add_init_script(OHR)
            laufen(s)
            assert not fehler, fehler
            b.close()
    finally:
        p.terminate()
        p.wait()
