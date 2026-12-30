"""Prueft Match-Ende, Revanche, Ranked-Wertung und die Trainingsspiele."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import autodart as A


def werfen(s, *felder):
    for f in felder:
        if f == "Bull":
            s.wurf({"name": f, "punkte": 50, "mult": 2, "x": 0, "y": 0})
            continue
        mult = {"T": 3, "D": 2}.get(f[0], 1)
        s.wurf({"name": f, "punkte": mult * int(f.lstrip("TD")), "mult": mult, "x": 0, "y": 0})


def aufnahme(s, *felder):
    werfen(s, *felder)
    s.weiter()


def leg_gewinnen(s, wer):
    """170 in einer Aufnahme; der andere wirft daneben."""
    if s.stand()["dran"] != wer:
        aufnahme(s, "0", "0", "0")
    werfen(s, "T20", "T20", "Bull")
    assert s.stand()["sieger"] == wer


with tempfile.TemporaryDirectory() as t:
    A.DATEN = Path(t) / "daten.json"
    s = A.Spiel()

    # Ohne Leg-Ziel geht es immer weiter
    s.neu(["Flo", "Max"], 170, True)
    assert not s.stand()["weiterspielen"]                    # noch kein Dart geworfen
    werfen(s, "0"); assert s.stand()["weiterspielen"]
    s.zurueck()
    leg_gewinnen(s, 0)
    assert not s.stand()["ende"] and not s.stand()["weiterspielen"]
    s.naechstes_leg()
    assert s.stand()["weiterspielen"]
    assert s.stand()["leg_nr"] == 2 and s.stand()["spieler"][0]["legs"] == 1

    # Ranked: First to 2, danach Revanche als neues Match
    s.neu(["Flo", "Max"], 170, True, ziel_legs=2, ranked=True)
    leg_gewinnen(s, 0); assert s.stand()["weiterspielen"]    # Leg vorbei, Match noch nicht
    s.naechstes_leg(); leg_gewinnen(s, 1); s.naechstes_leg()
    assert s.stand()["leg_nr"] == 3 and s.stand()["match_sieger"] is None and not s.rangliste()
    leg_gewinnen(s, 0)
    st = s.stand()
    assert st["ende"] and not st["weiterspielen"] and st["match_sieger"] == 0 and [p["elo"]["punkte"] for p in st["spieler"]] == [1016, 984]
    s.zurueck()                                              # Siegwurf zurueckgenommen: Wertung auch
    assert not s.rangliste() and s.stand()["spieler"][0]["elo"]["punkte"] == 1000
    werfen(s, "Bull")
    s.naechstes_leg()
    st = s.stand()
    assert st["leg_nr"] == 1 and st["ranked"] and st["dran"] == 1 and st["spieler"][0]["elo"]["punkte"] == 1016
    s.neu(["flo", "Max"], 170, True, ziel_legs=1, ranked=True)    # das angefangene Match zaehlt nicht
    leg_gewinnen(s, 1)
    m = s.menue()
    assert [(z["name"], z["punkte"], z["siege"], z["spiele"]) for z in m["rangliste"]] == \
        [("Max", 1001, 1, 2), ("flo", 999, 1, 2)], m

    # Rund um die Uhr: Ring egal, Reihenfolge zaehlt, zum Schluss Bull
    s.neu(["Flo"], 0, True, training="uhr")
    werfen(s, "T1", "3", "2"); assert s.stand()["spieler"][0]["rest"] == "3" and s.stand()["finish"] == []
    s.weiter(); assert s.stand()["finish"] == ["3", "4", "5"]
    for i in range(3, 21, 3):
        aufnahme(s, *(str(i + k) for k in range(3)))
    assert s.stand()["spieler"][0]["rest"] == "Bull", s.stand()
    werfen(s, "25")
    st = s.stand()
    assert st["ende"] and not st["weiterspielen"] and st["training"]["ergebnis"] == 22 and not st["training"]["neuer_rekord"]
    s.naechstes_leg()
    for i in range(1, 21, 3):
        aufnahme(s, *(str(i + k) if i + k < 21 else "Bull" for k in range(3)))
    assert s.stand()["ende"] and s.stand()["training"]["ergebnis"] == 21 and s.stand()["training"]["neuer_rekord"]

    # Bob's 27: 27 + 2 Treffer auf D1 (4), dann D2 dreimal daneben (-4) ...
    s.neu(["Flo"], 0, True, training="bob")
    aufnahme(s, "D1", "1", "D1"); assert s.stand()["spieler"][0]["rest"] == 31 and s.stand()["finish"] == ["D2"]
    werfen(s, "2", "D1"); assert s.stand()["spieler"][0]["rest"] == 31
    s.weiter(); assert s.stand()["spieler"][0]["rest"] == 27
    for _ in range(3, 7):
        aufnahme(s, "0", "0", "0")
    assert s.stand()["ende"] and s.stand()["training"]["ergebnis"] == -9, s.stand()

    s.neu(["Flo"], 0, True, training="punkte")
    for _ in range(9):
        aufnahme(s, "T20", "20", "20")
    assert s.stand()["training"]["wert"] == "10/10" and not s.stand()["ende"]
    werfen(s, "T20", "T20", "T20")
    assert s.stand()["ende"] and s.stand()["spieler"][0]["rest"] == 1080 and s.stand()["spieler"][0]["average"] == 108.0
    assert s.menue()["rekorde"]["Flo"] == {"uhr": 21, "bob": -9, "punkte": 1080}
    assert "Highscore" in s.als_csv()
    # Darts gezogen: Highscore beginnt von selbst neu, der letzte Durchgang bleibt korrigierbar
    s.gezogen()
    st = s.stand()
    assert not st["ende"] and st["spieler"][0]["rest"] == 0 and st["training"]["wert"] == "1/10"
    assert st["training"]["letztes"] == 1080 and not st["training"]["letztes_rekord"] and st["training"]["rekord"] == 1080
    s.zurueck()
    assert s.stand()["spieler"][0]["rest"] == 1020 and s.stand()["training"]["wert"] == "10/10"
    werfen(s, "T19"); assert s.stand()["training"]["ergebnis"] == 1077
    s.wurf({"name": "1", "punkte": 1, "mult": 1, "x": 0, "y": 0}, kamera=True)    # Darts stecken noch
    assert s.stand()["ende"]
    werfen(s, "T20")                                         # von Hand: zaehlt schon fuer den neuen Durchgang
    assert s.stand()["spieler"][0]["rest"] == 60 and "letztes" not in s.stand()["training"]
    for _ in range(9):
        s.weiter()
    werfen(s, "20", "20"); s.gezogen()                       # letzte Aufnahme mit nur zwei erkannten Darts
    assert s.stand()["training"]["letztes"] == 100 and s.stand()["training"]["wert"] == "1/10"
    s.speichern()
    assert A.Spiel().menue() == s.menue()                    # uebersteht einen Neustart
print("Alle Modi rechnen richtig")
