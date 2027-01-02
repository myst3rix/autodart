"""Spielt die Webversion (_site) in einem echten Browser durch, mit kuenstlichen Kamerabildern.

python web/bauen.py && python tests/webseite.py [handy|online]
Ohne Zusatz: Kamera und Anzeige auf einem Geraet. handy: zweites Geraet per QR-Link. online: Runde gegen einen Freund
in einem anderen Browser, jeder mit eigener Kamera. Bei beiden laeuft der Vermittler hier auf Port 9123 (npx peer@1.0.2 --port 9123). CHROMIUM: Pfad zu einem vorhandenen Browser."""
import base64
import functools
import hashlib
import http.server
import os
import random
import re
import sys
import threading
import time
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

import simulation as S
import autodart as A

HANDY, ONLINE = "handy" in sys.argv, "online" in sys.argv
KAMERA = """(()=>{const c=document.createElement('canvas');c.width=1280;c.height=720;const g=c.getContext('2d');
let b=new Image();window.kamerabild=s=>new Promise(r=>{const n=new Image();n.onload=()=>{b=n;r()};n.src='data:image/jpeg;base64,'+s});
setInterval(()=>{if(b.width)g.drawImage(b,0,0)},60);
if(navigator.mediaDevices)navigator.mediaDevices.getUserMedia=async()=>c.captureStream(15)})()"""

PASSWORT = (Path(__file__).resolve().parents[1] / "web" / "passwort.js").read_text("utf-8")
SALZ, HASH = re.search(r"SALZ='(\w+)',HASH='(\w+)'", PASSWORT).groups()
ENTSPERRT = f"try{{localStorage.easydartsPasswort='{HASH}'}}catch(e){{}}"


class Leise(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def warten(was, f, sekunden=60):
    ende = time.time() + sekunden
    while time.time() < ende:
        if f():
            return
        time.sleep(0.3)
    sys.exit(f"Zeit abgelaufen: {was}")


site = Path(__file__).resolve().parents[1] / "_site"
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Leise, directory=site))
threading.Thread(target=server.serve_forever, daemon=True).start()
adresse = f"http://localhost:{server.server_port}/" + ("?vermittler=9123" if HANDY or ONLINE else "")
cam, rng, rd = S.kamera(35, 0), np.random.default_rng(3), random.Random(3)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    fehler = []

    def seite(kontext, url):
        s = kontext.new_page()
        s.on("pageerror", lambda e: fehler.append(str(e)))
        s.goto(url)
        return s

    def neuer_browser(breite=1280, hoehe=900):
        k = b.new_context(viewport={"width": breite, "height": hoehe})
        k.add_init_script(KAMERA)
        k.add_init_script(ENTSPERRT)
        return k

    def felder(s):
        return [x.split("\n")[0] for x in s.locator("#aufnahme button").all_inner_texts()]

    def adresse_handy(s):
        return s.evaluate("""GAST?new URL('ferngast.html'+location.search+'#'+localStorage.easydartsGastSchluessel,location.href).href
            :S.kamera.adresse""")

    class Scheibe:
        """Kuenstliche Kamera einer Anzeige s; k ist die Kameraseite."""
        def __init__(self, s, k):
            self.s, self.k, self.darts = s, k, []
            self.zeige()
            k.click("#an")
            warten("Scheibe finden", lambda: k.locator("#passt").is_enabled())
            k.click("#passt")
            warten("Ausrichten", lambda: "eingelesen" not in (t := k.locator("#text").inner_text())
                   and (t == "Bereit" or "ist dran" in t))

        def zeige(self):
            self.k.evaluate("s=>kamerabild(s)", base64.b64encode(S.szene(cam, self.darts, rng)).decode())

        def sparsam(self):
            """Tut sich nichts, schickt die Kamera nur etwa ein Bild je Sekunde: sonst wird das Handy warm."""
            self.k.page.wait_for_timeout(2000)
            n = self.k.evaluate("""async()=>{const f=window.fetch;let n=0;window.fetch=(a,o)=>{n+=a=='api/bild';return f(a,o)};
                await new Promise(r=>setTimeout(r,5000));window.fetch=f;return n}""")
            print(f"In Ruhe {n} Bilder in 5 s")
            if not 3 <= n <= 7:
                sys.exit("In Ruhe sollte die Kamera etwa ein Bild je Sekunde schicken")

        def werfen(self):                              # klar getrennte Felder, jeweils mitten hinein
            soll = []
            for ring, zahl in (("T", 20), ("", 5), ("D", 11)):
                x, y = A.polar(A.ZAHLEN.index(zahl) * 18, {"T": 103, "D": 166, "": 135}[ring])
                self.darts.append({**S.dart(rd), "x": x, "y": y})
                soll.append(f"{ring}{zahl}")
                self.zeige()
                warten(f"Dart {soll[-1]}", lambda: felder(self.s)[len(soll) - 1] != "–")
            print("Geworfen:", soll, "erkannt:", felder(self.s))
            if felder(self.s) != soll:
                sys.exit("Falsch erkannt")

        def ziehen(self, dran):
            self.darts.clear()
            self.zeige()
            warten(f"Darts gezogen, {dran} ist dran", lambda: f"{dran} ist dran" in self.s.locator("#hinweis").inner_text()
                   and felder(self.s) == ["–"] * 3)

    def kamera_hier(s):
        s.click("#hierkamera")
        r = Scheibe(s, s.wait_for_selector("#hier iframe").content_frame())
        s.wait_for_selector("#hier.still", state="attached")
        return r

    def handy_scannt(s):
        """QR-Code scannen, Kamera ausrichten: danach zeigt das Handy das Menue, die Kamera laeuft unsichtbar weiter."""
        warten("QR-Code", lambda: (s.get_attribute("#kqr", "src") or "").startswith("blob:"))
        k = b.new_context(**p.devices["Pixel 7"])
        k.add_init_script(KAMERA)
        k.add_init_script(ENTSPERRT)
        h = seite(k, re.sub(r"fern(gast)?\.html", "kamera.html", adresse_handy(s)) if ONLINE else adresse_handy(s))
        r = Scheibe(s, h.wait_for_selector("#hier iframe", timeout=30000).content_frame())
        h.wait_for_selector("#hier.still", state="attached")
        return h, r

    def fertig():
        if fehler:
            sys.exit("Fehler auf der Seite: " + "; ".join(fehler))
        b.close()

    def passwort_pruefen():
        """Ohne Passwort startet keine Seite. Das echte steht nicht im Repository, deshalb gilt hier ein eigenes."""
        k = b.new_context()
        probe = hashlib.pbkdf2_hmac("sha256", b"Probe", bytes.fromhex(SALZ), 600000).hex()

        def mit_probe(r):
            r.fulfill(body=(site / r.request.url.split("/")[-1].split("?")[0]).read_text("utf-8").replace(HASH, probe),
                      content_type="text/html; charset=utf-8")
        k.route(re.compile(r"\.html"), mit_probe)
        for name in ("index", "gast", "fern", "ferngast", "kamera"):
            s = seite(k, adresse.split("?")[0] + name + ".html#easydarts-probe")
            s.wait_for_selector("#passwort")
            if s.evaluate("!!(window.EasyDarts||window.Peer||document.querySelector('#laden,#modi,#v'))"):
                sys.exit(f"{name}.html startet ohne Passwort")
            if name != "index":
                s.close()
            else:
                start = s
        start.fill("#passwort", "falsch")
        start.click("button")
        warten("Falsches Passwort", lambda: "stimmt nicht" in start.locator("#passwortfehler").inner_text())
        start.fill("#passwort", "Probe")
        start.click("button")
        start.wait_for_selector("#laden", state="attached")
        if not start.url.endswith("#easydarts-probe"):
            sys.exit(f"Die Adresse ging verloren: {start.url}")
        start.reload()                                 # danach fragt dieses Geraet nicht mehr
        start.wait_for_selector("#laden", state="attached")
        k.close()
        print("Passwort wird abgefragt und gemerkt")

    if not HANDY and not ONLINE:
        passwort_pruefen()
    kontext = neuer_browser()
    t = time.time()
    s = seite(kontext, adresse)
    stufen = set()

    def geladen():
        stufen.add(s.evaluate("document.querySelector('#laden.balken b')?.textContent"))
        return s.locator("#modi").is_visible()
    warten("Startseite", geladen, 90)
    if len(stufen) < 4:
        sys.exit(f"Der Ladescreen zeigt keinen Fortschritt: {stufen}")
    print(f"Startseite nach {time.time() - t:.0f} s")
    if not HANDY and not ONLINE:                       # alte Seite aus dem Zwischenspeicher: laedt sich genau einmal neu
        alt, geladen = kontext.new_page(), []
        alt.route("**/version.txt*", lambda r: r.fulfill(body="neu"))
        alt.on("request", lambda r: geladen.append(r.url) if r.is_navigation_request() else None)
        alt.goto(adresse + "#offline")
        warten("Neue Fassung laden", lambda: alt.wait_for_timeout(300) or len(geladen) == 2)
        alt.wait_for_timeout(1500)
        if len(geladen) != 2 or "v=neu" not in geladen[1] or not alt.url.endswith("/#offline"):
            sys.exit(f"Neuladen klappt nicht: {geladen} {alt.url}")
        alt.close()
    rest = str(501 - 60 - 5 - 22)

    if ONLINE:
        s.click("#monline")
        warten("Einladung", lambda: s.locator("#olink").input_value()
               and (s.get_attribute("#oqr", "src") or "").startswith("blob:"))
        gast = seite(neuer_browser(), s.locator("#olink").input_value())
        gast.fill("#gastname", "Max", timeout=60000)
        gast.click("text=Mitspielen")
        warten("Freund verbunden", lambda: "Max ist verbunden" in s.locator("#otext").inner_text())
        s.locator("#namen input").first.fill("Flo")
        s.click("#los")
        s.wait_for_selector("#aufnahme")
        warten("Spiel beim Freund", lambda: "Flo ist dran" in gast.locator("#hinweis").inner_text())
        flo, (handy, max_) = kamera_hier(s), handy_scannt(gast)
        flo.werfen()
        warten("Freund sieht die Darts", lambda: felder(gast) == felder(s))
        flo.ziehen("Max")
        max_.werfen()
        warten("Gastgeber sieht die Darts", lambda: felder(gast) == felder(s))
        warten("Handy des Freundes sieht die Darts", lambda: felder(handy) == felder(s))
        if ordner := os.environ.get("BILDER"):
            s.screenshot(path=f"{ordner}/online-gastgeber.png")
            gast.screenshot(path=f"{ordner}/online-freund.png")
        max_.ziehen("Flo")
        s.wait_for_timeout(1500)
        s.reload()                                     # die Runde geht nach dem Neuladen weiter
        s.wait_for_selector("#aufnahme", timeout=90000)
        warten("Runde nach dem Neuladen", lambda: s.locator("#spieler").inner_text().count(rest) == 2
               and "online" in s.locator("#spieler").inner_text())
        s.click("#null")
        s.click("#weiter")
        warten("Freund wieder verbunden", lambda: "Max ist dran" in gast.locator("#hinweis").inner_text())
        s.click("#zumenue")
        s.click("#monline")
        s.click("#oende")
        warten("Beendet", lambda: "getrennt" in gast.locator("#kstat").inner_text().lower()
               or "Keine Verbindung" in gast.locator("#kstat").inner_text())
        fertig()
        print("Online-Runde laeuft, auch nach dem Neuladen")
        sys.exit()

    handy = s
    if HANDY:                                          # nach dem Ausrichten waehlt das Handy das Spiel aus
        handy, scheibe = handy_scannt(s)
        handy.wait_for_selector("#modi")
        if ordner := os.environ.get("BILDER"):
            handy.screenshot(path=f"{ordner}/handy-menue.png")
    handy.click("a[href='#offline']")
    handy.locator("#namen input").first.fill("Anna")
    handy.click("#los")
    s.wait_for_selector("#aufnahme")
    handy.wait_for_selector("#aufnahme")
    if not HANDY:
        scheibe = kamera_hier(s)
    scheibe.sparsam()
    scheibe.werfen()
    if ordner := os.environ.get("BILDER"):
        s.wait_for_timeout(1500)
        s.screenshot(path=f"{ordner}/anzeige{'-handy' if HANDY else ''}.png")
    scheibe.ziehen("Spieler 2")
    s.wait_for_timeout(2000)

    s.reload()                                         # Spielstand bleibt im Browser gespeichert
    s.wait_for_selector("#aufnahme", timeout=90000)
    warten("Spielstand nach dem Neuladen", lambda: rest in s.locator("#spieler").inner_text())
    if HANDY:                                          # das Handy findet die Anzeige von selbst wieder
        warten("Handy wieder verbunden", lambda: s.locator("#cam").is_visible())
        warten("Handy zeigt den Spielstand", lambda: handy.evaluate("S.spieler[0].rest") == s.evaluate("S.spieler[0].rest"))
    fertig()
    print("Webversion laeuft, Spielstand bleibt nach dem Neuladen erhalten")
