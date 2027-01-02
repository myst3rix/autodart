"""Wie schnell steht ein Treffer fest, und zaehlt eine kurz stillgehaltene Hand faelschlich als Dart?"""
import sys

import cv2
import numpy as np

import simulation as S
import autodart as A

TAKT = 0.1                 # Sekunden zwischen zwei Kamerabildern
cam, rng = S.kamera(35, 0), np.random.default_rng(1)
auge, uhr = A.Erkennung(), 0.0
auge.kalibrieren([(S.proj(cam, (*A.polar(a, 170), 0))[0] / [S.W, S.H]).tolist() for a in A.KALIB_WINKEL], S.W, S.H)


def schicken(jpg, sekunden):
    """Dasselbe Motiv eine Weile zeigen. Rueckgabe: [(Sekunden seit Beginn, Ereignis)]"""
    global uhr
    beginn, out = uhr, []
    while uhr < beginn + sekunden - 1e-6:
        r = auge.bild(jpg, uhr)
        if r:
            out.append((round(uhr - beginn, 2), r))
        uhr += TAKT
    return out


darts = []
if schicken(S.szene(cam, darts, rng), 1.5):
    sys.exit("Auf der leeren Scheibe wurde etwas erkannt")
for x, y in ((0, -103), (-60, 60), (90, 20)):
    darts.append({"x": x, "y": y, "u": np.array([0.03, -0.05, -1.0]) / np.linalg.norm([0.03, -0.05, -1.0]),
                  "farbe": (40, 40, 220)})
    r = schicken(S.szene(cam, darts, rng), 1.5)
    if len(r) != 1 or r[0][1][0] != "wurf" or r[0][1][1]["name"] != A.werten(x, y)["name"]:
        sys.exit(f"Dart falsch erkannt: {r}")
    print(f"{r[0][1][1]['name']} nach {r[0][0]} s")
    if r[0][0] > 0.45:
        sys.exit("Der Treffer steht zu spaet fest")

# In Ruhe kommt nur ein Bild je Sekunde, mit dem neuen Dart dann wieder viele
TAKT = 1.0
if schicken(S.szene(cam, darts, rng), 4):
    sys.exit("In Ruhe wurde etwas erkannt")
TAKT = 0.1
if (r := schicken(S.szene(cam, [], rng), 1.0)) and [e[1][0] for e in r] != ["gezogen"] or not r:
    sys.exit(f"Ziehen nach Ruhe falsch erkannt: {r}")
TAKT = 1.0
if schicken(S.szene(cam, [], rng), 4):
    sys.exit("In Ruhe wurde etwas erkannt")
TAKT = 0.1
r = schicken(S.szene(cam, darts[:1], rng), 1.5)
if len(r) != 1 or r[0][1][0] != "wurf" or r[0][1][1]["name"] != "T20" or r[0][0] > 0.45:
    sys.exit(f"Dart nach Ruhe falsch erkannt: {r}")
print(f"Dart nach ruhiger Zeit nach {r[0][0]} s")
schicken(S.szene(cam, darts, rng), 1.5)

hand = cv2.imdecode(np.frombuffer(S.szene(cam, darts, rng), np.uint8), cv2.IMREAD_COLOR)
cv2.line(hand, (760, 719), (680, 420), (120, 150, 205), 130, cv2.LINE_AA)
if r := schicken(cv2.imencode(".jpg", hand)[1].tobytes(), 0.6):
    sys.exit(f"Hand vor der Scheibe als Dart gezaehlt: {r}")
if (r := schicken(S.szene(cam, [], rng), 1.0)) and [e[1][0] for e in r] != ["gezogen"]:
    sys.exit(f"Ziehen falsch erkannt: {r}")
if not r:
    sys.exit("Ziehen nicht erkannt")
print("Hand ignoriert, Ziehen erkannt")
