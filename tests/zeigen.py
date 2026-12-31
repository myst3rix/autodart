"""Mit dem Finger erst auf einen steckenden Dart, dann auf das richtige Feld zeigen: Wird genau dieser Dart korrigiert?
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


class Tippen(Anfrage):
    def __init__(self, **b):
        self.b = b

    async def json(self):
        return self.b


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


def kommen(darts, ziel):
    for k in (500, 250, 100):
        schicken(darts, 0.1, ziel + [k, k * .6])


def gehen(darts, ziel):
    for k in (100, 250, 500):
        schicken(darts, 0.1, ziel + [k, k * .6])
    schicken(darts, 1)


def punkt(winkel, r):
    return S.proj(cam, (*A.polar(winkel, r), 0))[0]


def kamera():
    return A.plaetze[0].kamera()


def waehlen(darts, i):
    ziel = S.flight(cam, darts[i])
    kommen(darts, ziel)
    schicken(darts, 1.3, ziel)
    pruefen(kamera()["pruefen"] == [i] and "Zeig jetzt" in kamera()["meldung"], "Auswahl", i, kamera())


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
            waehlen(darts, 0)
            schicken(darts, 1.5, S.flight(cam, darts[0]))          # weiter auf demselben Dart: nichts passiert
            gehen(darts, S.flight(cam, darts[0]))
            pruefen(felder() == soll, "Nur ausgewaehlt", felder(), soll)
            schicken(darts, 12)
            pruefen(not kamera()["meldung"] and auge.wahl is None, "Auswahl verfaellt nicht", kamera())
    pruefen(felder() == soll, "Wuerfe", felder(), soll)

    for i, winkel, r, name, absetzen in ((0, 18, 135, "1", False), (1, 90, 103, "T6", True), (2, 216, 60, "7", False),
                                         (1, 180, 166, "D3", False), (2, 306, 135, "9", True), (0, 0, 0, "Bull", False)):
        waehlen(darts, i)
        ziel, alt = punkt(winkel, r), felder()[i]
        if absetzen:                           # Hand zwischendurch ganz weg
            gehen(darts, S.flight(cam, darts[i]))
            kommen(darts, ziel)
        schicken(darts, 0.9, ziel)
        pruefen(kamera()["feld"] == name and felder() == soll, "Vorschau", name, kamera(), felder())
        schicken(darts, 1.2, ziel)
        soll[i] = name
        if "Hand wegnehmen" in kamera()["meldung"]:                # die Hand verdeckt den Dart
            gehen(darts, ziel)
        pruefen(felder() == soll and kamera()["meldung"] == f"Dart {i + 1} korrigiert: {name} statt {alt}.", felder(), soll, kamera())
        print(kamera()["meldung"])
        gehen(darts, ziel)
        pruefen(felder() == soll, "Nach dem Wegnehmen", felder(), soll)

    asyncio.run(A.api_aktion(Tippen(typ="korrektur", i=0, x=0, y=-135)))     # angetippt und danach mit dem Finger
    soll[0] = "20"
    pruefen(felder() == soll, "Antippen", felder())
    waehlen(darts, 0)
    schicken(darts, 2.2, punkt(270, 135))
    soll[0] = "11"
    pruefen(felder() == soll, "Nach dem Antippen", felder(), soll)
    gehen(darts, punkt(270, 135))

    for k in range(3):                         # Ziehen, dabei jeden Dart erst eine Weile festhalten
        d = darts[0]
        kommen(darts, S.flight(cam, d))
        schicken(darts, 1.8, S.flight(cam, d))
        darts.pop(0)
        for r in (0, 60):                      # die Hand bleibt noch vor der Scheibe
            schicken(darts, 1.8, punkt(200, r))
        gehen(darts, S.flight(cam, d))
        schicken(darts, 0 if k < 2 else 1)
        erste = A.spiel.leg["aufnahmen"][0]
        pruefen([d["name"] for d in erste["darts"]] == soll, "Beim Ziehen geaendert", erste["darts"], soll)
    pruefen(erste["zu"] and len(A.spiel.leg["aufnahmen"]) == 1, "Ziehen nicht erkannt")
    print("Der Finger korrigiert den richtigen Dart, Ziehen aendert nichts")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as t:
        A.DATEN, A.BILDER = Path(t) / "daten.json", Path(t) / "bilder"
        A.plaetze[0].auge.datei = None
        runde()
