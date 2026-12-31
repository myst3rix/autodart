"""Auf einen steckenden Dart zeigen: Wird genau dieser nochmal gemessen und ein falsches Feld korrigiert?
python tests/zeigen.py [Winkel seitlich] [Winkel hoch]"""
import asyncio
import math
import random
import sys
import tempfile
from pathlib import Path

import numpy as np

import simulation as S
import autodart as A

AZ, EL = map(int, sys.argv[1:3]) if len(sys.argv) > 2 else (35, 0)
cam, rng, rd = S.kamera(AZ, EL), np.random.default_rng(2), random.Random(2)
uhr = 0.0
A.time.monotonic = lambda: uhr                 # das Programm soll dieselbe Uhr sehen wie die Testbilder


class Anfrage:
    app = {A.ORT: A.HIER}

    def __init__(self, jpg):
        self.jpg = jpg

    async def read(self):
        return self.jpg


def bild(darts, finger=None):
    jpg = S.szene(cam, darts, rng, 1 + rd.gauss(0, .01))
    return jpg if finger is None else S.hand(jpg, finger + [rd.gauss(0, 1.5), rd.gauss(0, 1.5)])   # niemand haelt ganz still


def schicken(darts, sekunden, finger=None, takt=0.1):
    async def lauf():
        global uhr
        for _ in range(round(sekunden / takt)):
            uhr += takt
            await A.api_bild(Anfrage(bild(darts, finger)))
    asyncio.run(lauf())


def felder():
    return [d["name"] for d in A.spiel.leg["aufnahmen"][-1]["darts"]]


def zeigen(darts, d):
    ziel = S.flight(cam, d)
    for k in (500, 250, 100):                  # Hand kommt ins Bild
        schicken(darts, 0.1, ziel + [k, k * .6])
    schicken(darts, 1.4, ziel)
    meldung = A.plaetze[0].kamera()
    for k in (100, 250, 500):
        schicken(darts, 0.1, ziel + [k, k * .6])
    schicken(darts, 1.5)
    return meldung


def pruefen(gut, *was):
    if not gut:
        sys.exit("Fehler: " + " ".join(map(str, was)))


def runde():
    auge = A.plaetze[0].auge
    auge.kalibrieren([(S.proj(cam, (*A.polar(a, 170), 0))[0] / [S.W, S.H]).tolist() for a in A.KALIB_WINKEL], S.W, S.H)
    A.spiel.neu(["Flo", "Max"], 501, True)
    darts = []
    schicken(darts, 1)
    soll = []
    for winkel, r in ((0, 103), (108, 135), (252, 166)):
        x, y = A.polar(winkel, r)
        darts.append({"x": x, "y": y, "u": np.array([.03, -.05, -1.]) / math.hypot(.03, .05, 1), "farbe": (40, 40, 220)})
        soll.append(A.werten(x, y)["name"])
        schicken(darts, 1)
        if len(darts) == 2:                    # auch mitten in der Aufnahme: die Hand ist kein dritter Dart
            zeigen(darts, darts[0])
            pruefen(felder() == soll, "Hand mitten in der Aufnahme", felder(), soll)
    pruefen(felder() == soll, "Wuerfe", felder(), soll)

    for i in range(3):                         # so, als haette die Kamera beim Wurf danebengelegen
        falsch = A.werten(*A.polar(200, 60))
        auge.darts[i]["wurf"] = A.spiel.leg["aufnahmen"][-1]["darts"][i] = falsch
        m = zeigen(darts, darts[i])
        pruefen(m["pruefen"] == [i] and "nochmal" in m["meldung"], "Meldung beim Zeigen", i, m)
        m = A.plaetze[0].kamera()["meldung"]
        pruefen(felder() == soll and m == f"Dart {i + 1} korrigiert: {soll[i]} statt {falsch['name']}.", felder(), m)
        print(m)
    zeigen(darts, darts[1])
    pruefen("Dart 2 stimmt" in A.plaetze[0].kamera()["meldung"], A.plaetze[0].kamera())
    pruefen(felder() == soll, felder())

    A.spiel.korrektur(0, A.werten(0, 0))       # von Hand gesetzt: Das Wort des Spielers gilt
    m = zeigen(darts, darts[0])
    pruefen(felder() == ["Bull", *soll[1:]] and "von Hand" in m["meldung"], felder(), m)

    vorher = felder()
    for k in range(3):                         # Ziehen, dabei jeden Dart erst eine Weile festhalten
        d = darts[0]
        schicken(darts, 0.2, S.flight(cam, d) + 250)
        schicken(darts, 1.2, S.flight(cam, d))
        darts.pop(0)
        schicken(darts, 0.2, S.flight(cam, d) + 250)
        schicken(darts, 1 if k < 2 else 2)
        pruefen(A.spiel.leg["aufnahmen"][0]["darts"] and [d["name"] for d in A.spiel.leg["aufnahmen"][0]["darts"]] == vorher,
                "Beim Ziehen geaendert", A.spiel.leg["aufnahmen"])
    pruefen(A.spiel.leg["aufnahmen"][0]["zu"] and len(A.spiel.leg["aufnahmen"]) == 1, "Ziehen nicht erkannt")
    print("Zeigen prueft den richtigen Dart, Ziehen aendert nichts")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as t:
        A.DATEN, A.BILDER = Path(t) / "daten.json", Path(t) / "bilder"
        A.plaetze[0].auge.datei = None
        runde()
