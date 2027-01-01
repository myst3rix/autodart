"""
EasyDarts - Dartscheibe mit der Handykamera auswerten, Spielstand live im Browser.

Starten:
    py autodart.py

Fehlende Pakete werden beim ersten Start installiert. Ist der Ordner mit GitHub
verbunden, holt sich das Programm neue Versionen selbst und startet dann neu.

Danach oeffnet sich die Live-Seite am PC. Dort den QR-Code mit dem Handy scannen
oder auf der Startseite die Webcam einrichten.
Handy und PC muessen im selben WLAN sein. Alle Daten bleiben auf dem PC
(autodart_daten.json neben diesem Skript).

Online spielen: Auf der Startseite "Online Modus" waehlen und den QR-Code oder Link dem
Freund schicken. Er braucht nur einen Browser; seine Kamera wertet dieser PC mit aus.
"""
import asyncio
import csv
import datetime as dt
import functools
import hashlib
import hmac
import io
import ipaddress
import json
import math
import os
import platform
import re
import secrets
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ORDNER = Path(__file__).resolve().parent
NEUSTART, PAKETE_FEHLEN = 75, 76      # Rueckgabewerte des eigentlichen Programms


# ---------------------------------------------------------------- Aktualisierung
def git(*args, still=False, timeout=60):
    """Git-Befehl im Programmordner; None, wenn er nicht klappt."""
    env = dict(os.environ)
    if still:                          # im Hintergrund nie ein Anmeldefenster oeffnen
        env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    try:
        p = subprocess.run(["git", "-C", str(ORDNER), *args], env=env, timeout=timeout,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def neue_version_da():
    if not (ORDNER / ".git").exists() or git("fetch", "-q", "origin", "main", still=True) is None:
        return False
    return git("rev-list", "--count", "HEAD..origin/main") not in (None, "0")


def aktualisieren():
    """Neueste Version holen. False, wenn eine da ist, sie sich aber nicht einspielen laesst."""
    if not (ORDNER / ".git").exists():
        print("Hinweis: Ordner ist nicht mit GitHub verbunden, keine automatischen Updates.")
        return True
    if git("fetch", "-q", "origin", "main", timeout=120) is None:
        print("Hinweis: GitHub nicht erreichbar, starte mit der vorhandenen Version.")
        return True
    if git("rev-list", "--count", "HEAD..origin/main") in (None, "0"):
        return True
    vorher = git("rev-parse", "HEAD")
    if git("merge", "--ff-only", "origin/main") is None:
        print("Hinweis: Neue Version vorhanden, aber Dateien in diesem Ordner wurden geaendert.\n"
              "         Mit  git checkout -f -B main origin/main  wird die neue Version uebernommen.")
        return False
    print("Neue Version:", git("log", "-1", "--format=%s"))
    if "requirements.txt" in (git("diff", "--name-only", vorher, "HEAD") or ""):
        pakete()
    return True


def pakete():
    print("Installiere Pakete ...")
    return subprocess.call([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                            "opencv-python", "numpy", "aiohttp", "cryptography", "qrcode", "certifi"]
                           if not (ORDNER / "requirements.txt").exists() else
                           [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                            "-r", str(ORDNER / "requirements.txt")]) == 0


def waechter():
    """Startet das eigentliche Programm und startet es nach einem Update neu."""
    extra, installiert, updates = [], False, "--kein-update" not in sys.argv
    if updates and not aktualisieren():
        extra.append("--kein-update")
    while True:
        code = subprocess.call([sys.executable, str(Path(__file__).resolve()), "--kern",
                                *sys.argv[1:], *extra])
        if code == NEUSTART:
            extra = ["--weiter"] + ([] if aktualisieren() else ["--kein-update"])
        elif code == PAKETE_FEHLEN and not installiert:
            installiert = True
            if not pakete():
                return code
        elif code and "--weiter" in extra and "--kein-update" not in extra:
            # Neue Version stuerzt ab: auf die naechste warten statt aufzugeben
            print("Die neue Version ist abgestuerzt. Ich warte auf eine Korrektur (Strg+C beendet) ...")
            while not neue_version_da():
                time.sleep(30)
            aktualisieren()
        else:
            return code


if __name__ == "__main__" and "--kern" not in sys.argv:
    try:
        sys.exit(waechter())
    except KeyboardInterrupt:
        sys.exit(0)

try:
    import certifi
    import cv2
    import numpy as np
    import qrcode
    import qrcode.image.svg
    from aiohttp import web
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
except ImportError as e:
    print(f"Es fehlt ein Paket ({e.name}).")
    sys.exit(PAKETE_FEHLEN)

DATEN = ORDNER / "autodart_daten.json"
AUSRICHTUNG = ORDNER / "autodart_daten_ausrichtung.json"
HTTP_PORT, HTTPS_PORT = 8000, 8443

# ---------------------------------------------------------------- Scheibe
# Koordinaten in Millimetern, Mittelpunkt (0,0), x nach rechts, y nach unten.
BILDER = ORDNER / "autodart_daten_bilder"     # Vorher/Nachher je Wurf, bleibt auf dem PC
ZAHLEN = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5]
R_BULL, R_BULL25, R_T1, R_T2, R_D1, R_D2 = 6.35, 15.9, 99, 107, 162, 170
# Draht-Kreuzungen an der Aussenkante des Doppelrings: 5|20, 13|6, 17|3, 8|11
KALIB_WINKEL = [-9, 81, 171, 261]


def polar(grad, r):
    w = math.radians(grad)
    return r * math.sin(w), -r * math.cos(w)


def werten(x, y):
    """Position in mm -> Wurf."""
    r = math.hypot(x, y)
    z = ZAHLEN[int(((math.degrees(math.atan2(x, -y)) + 9) % 360) // 18)]
    if r <= R_BULL:
        f, m, name = 25, 2, "Bull"
    elif r <= R_BULL25:
        f, m, name = 25, 1, "25"
    elif r > R_D2:
        f, m, name = 0, 1, "0"
    elif R_T1 <= r <= R_T2:
        f, m, name = z, 3, f"T{z}"
    elif r >= R_D1:
        f, m, name = z, 2, f"D{z}"
    else:
        f, m, name = z, 1, str(z)
    return {"feld": f, "mult": m, "name": name, "punkte": f * m,
            "x": round(x, 1), "y": round(y, 1)}


# ---------------------------------------------------------------- Scheibe finden
def abbilden(H, pts):
    return cv2.perspectiveTransform(np.float64(pts).reshape(-1, 1, 2), np.float64(H)).reshape(-1, 2)


# Messpunkte in mm: Feldmitten aussen/innen und Ringfelder, je Sektor
_FELD = [[polar(i * 18 + dw, r) for r in (60, 78, 122, 142) for dw in (-4, 0, 4)] for i in range(20)]
_RING = [[polar(i * 18 + dw, r) for r in (103, 166) for dw in (-5, 0, 5)] for i in range(20)]


def guete(lab, H):
    """0..1: Wie gut passen Hell/Dunkel-Wechsel und rote/gruene Ringe zur Scheibe?"""
    def werte(pts, kanal):
        q = np.float32(abbilden(H, np.reshape(pts, (-1, 2))))
        w = cv2.remap(lab, q[:, :1], q[:, 1:], cv2.INTER_LINEAR, borderValue=(0, 128, 128))
        return np.median(w.reshape(20, -1, 3)[:, :, kanal].astype(np.float32), axis=1)
    hell, rot = werte(_FELD, 0), werte(_RING, 1)
    # Nachbarfelder vergleichen, damit ungleiches Licht nicht stoert
    zeichen = np.where(np.arange(20) % 2, 1, -1)
    dh = zeichen * (hell - (np.roll(hell, 1) + np.roll(hell, -1)) / 2)
    dr = -zeichen * (rot - (np.roll(rot, 1) + np.roll(rot, -1)) / 2)
    return float(((dh > 18).mean() + (dr > 8).mean()) / 2)


def verfeinern(grau, H, runden=(8, 6, 5, 4, 3, 3, 2, 2)):
    """Zieht die Abbildung auf die echten Ring- und Feldkanten.
    Rueckgabe: (Abbildung, Anteil der Kanten, die danach genau sitzen) oder None."""
    S, M = 2.0, 400                       # entzerrtes Bild: 2 Pixel je mm
    T = np.array([[S, 0, M], [0, S, M], [0, 0, 1.0]])
    ringe = [(a, r_) for r_ in (R_T1, R_T2, R_D1, R_D2) for a in np.arange(0, 360, 3) if (a + 9) % 18 > 3]
    draht = [(i * 18 + 9, r_) for i in range(20) for r_ in (*range(35, 96, 6), *range(112, 160, 6))]
    modell = np.array([polar(a, r_) for a, r_ in ringe + draht])
    w = np.radians([a for a, _ in ringe + draht])
    radial = np.column_stack([np.sin(w), -np.cos(w)])
    tangential = np.column_stack([np.cos(w), np.sin(w)])
    normal = np.where(np.arange(len(modell))[:, None] < len(ringe), radial, tangential)
    # Eine kleine Aenderung der Abbildung verschiebt jeden Punkt linear in 8 Werten (Einheit 100 mm)
    x, y = modell[:, 0] / 100, modell[:, 1] / 100
    nx, ny = normal[:, 0], normal[:, 1]
    J = np.column_stack([nx * x, nx * y, nx, ny * x, ny * y, ny,
                         -(nx * x + ny * y) * x, -(nx * x + ny * y) * y]) * 100
    E100 = np.diag([100.0, 100.0, 1.0])
    passung = 0.0
    for suche in runden:
        flach = cv2.warpPerspective(grau, H @ np.linalg.inv(T), (2 * M, 2 * M),
                                    flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        flach = cv2.GaussianBlur(flach, (0, 0), 1.6)
        t = np.arange(-suche - 1, suche + 1.01, 0.5)
        q = np.float32((modell[:, None] + normal[:, None] * t[None, :, None]) * S + M)
        prof = cv2.remap(flach, q[..., 0], q[..., 1], cv2.INTER_LINEAR).astype(np.float32)
        kante = np.abs(prof[:, 4:] - prof[:, :-4]).max(axis=2)
        mitte = t[2:-2]
        k = (kante * np.exp(-(mitte / (1.2 * suche)) ** 2)).argmax(axis=1)
        ist = kante[np.arange(len(kante)), k]
        gut = ist > 10
        if gut.sum() < 60:
            return None
        weg = mitte[k]
        passung = float((gut & (np.abs(weg) < 0.8)).mean())
        gew = gut.astype(float)
        z = np.zeros(8)
        for _ in range(6):             # Ausreisser (Darts, Zahlen, Spiegelungen) herunterstufen
            JW = J * gew[:, None]
            z = np.linalg.solve(JW.T @ J + np.eye(8) * 1e-2, JW.T @ weg)
            f = np.abs(J @ z - weg)
            gew = gut / (1 + (f / max(0.4, suche / 6)) ** 2)
        D = np.array([[1 + z[0], z[1], z[2]], [z[3], 1 + z[4], z[5]], [z[6], z[7], 1]])
        H = H @ E100 @ D @ np.linalg.inv(E100)
        H = H / H[2, 2]
        if not np.isfinite(H).all():
            return None
    return H, passung


def scheibe_finden(img, drehung=0, oben=(0, -1)):
    """Sucht die Scheibe im Bild. Rueckgabe: (Abbildung mm -> Pixel, Guete) oder None.

    Ringkanten sind Ellipsen, das Bull ist das wahre Zentrum. Beides zusammen legt die
    Perspektive bis auf die Drehung fest; die kommt aus dem Hell/Dunkel-Wechsel."""
    faktor = min(1.0, 960 / max(img.shape[:2]))
    klein = cv2.resize(img, None, fx=faktor, fy=faktor, interpolation=cv2.INTER_AREA)
    klein = cv2.GaussianBlur(klein, (3, 3), 0)
    lab, hsv = cv2.cvtColor(klein, cv2.COLOR_BGR2LAB), cv2.cvtColor(klein, cv2.COLOR_BGR2HSV)
    h, w = klein.shape[:2]
    ansaetze = []
    for smin in (60, 100, 140):
        f, sat, v = cv2.split(hsv)
        rot = ((f < 13) | (f > 163)) & (sat > smin) & (v > 45)
        gruen = (f > 35) & (f < 100) & (sat > smin * 0.75) & (v > 25)
        for maske in (rot | gruen, rot, gruen):
            maske = maske.astype(np.uint8)
            bulls = []
            n, _, st, mit = cv2.connectedComponentsWithStats(maske)
            for i in range(1, n):
                b, hh, a = st[i, 2], st[i, 3], st[i, 4]
                if 8 < a and max(b, hh) < 0.12 * max(w, h) and max(b, hh) < 3.5 * min(b, hh) and a > 0.4 * b * hh:
                    bulls.append((mit[i], a))
            for k in (3, 7, 13):
                zu = cv2.morphologyEx(maske, cv2.MORPH_CLOSE,
                                      cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
                for c in cv2.findContours(zu, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]:
                    if len(c) < 90:
                        continue
                    huelle = cv2.convexHull(c)
                    fl = cv2.contourArea(huelle)
                    if fl < 0.004 * w * h:
                        continue
                    for kurve in (c, huelle):
                        if len(kurve) < 8:
                            continue
                        (cx, cy), (d1, d2), wi = e = cv2.fitEllipseDirect(kurve)
                        if not (d1 > 30 and d2 > 30 and max(d1, d2) < 3.2 * min(d1, d2)):
                            continue
                        # deckt sich die Kontur mit der Ellipse?
                        a = math.radians(wi)
                        A = np.array([[math.cos(a) * d1 / 2, -math.sin(a) * d2 / 2, cx],
                                      [math.sin(a) * d1 / 2, math.cos(a) * d2 / 2, cy], [0, 0, 1]])
                        pts = np.column_stack([kurve.reshape(-1, 2), np.ones(len(kurve))])
                        rad = np.hypot(*(np.linalg.inv(A) @ pts.T)[:2])
                        fehler = np.median(np.abs(rad - 1))
                        if fehler < 0.06:
                            ansaetze.append((fehler, -fl, A, bulls))
    # fast gleiche Ellipsen nur einmal ansehen
    ansaetze.sort(key=lambda a: a[0] - 0.02 * math.sqrt(-a[1] / (w * h)))
    einmal = []
    for a in ansaetze:
        if all(np.abs(a[2][:2] - b[2][:2]).max() > 0.02 * math.sqrt(-a[1]) for b in einmal):
            einmal.append(a)
    beste = []
    for _, _, A, bulls in einmal[:24]:
        Ainv = np.linalg.inv(A)
        mitten = [(0.0, 0.0)]
        for m, _ in bulls:
            q = Ainv @ [m[0], m[1], 1]
            if math.hypot(q[0], q[1]) < 0.35:
                mitten.append((q[0], q[1]))
        mitten = sorted(mitten, key=lambda q: math.hypot(*q))[:6]
        for px, py in mitten:
            d, phi = math.hypot(px, py), math.atan2(py, px)
            c, si = math.cos(phi), math.sin(phi)
            R = np.array([[c, -si, 0], [si, c, 0], [0, 0, 1]])
            B = np.array([[1, 0, d], [0, math.sqrt(1 - d * d), 0], [d, 0, 1]])
            P = A @ R @ B @ R.T
            for radius in (R_D2, R_D1, R_T2, R_T1):
                dieser = (0, None)
                for grad in range(0, 36, 3):
                    g = math.radians(grad)
                    D = np.array([[math.cos(g), -math.sin(g), 0], [math.sin(g), math.cos(g), 0], [0, 0, radius]])
                    H = P @ D
                    H = H / H[2, 2]
                    u = guete(lab, H)
                    if u > dieser[0]:
                        dieser = (u, H)
                if dieser[0] > 0.55:
                    beste.append(dieser)
    # die besten Kandidaten einpassen und den nehmen, dessen Kanten am genauesten sitzen
    beste.sort(key=lambda b: -b[0])
    sieger = None
    for u, H in beste[:14]:
        f = verfeinern(klein, H)
        if f and guete(lab, f[0]) >= 0.75 and (sieger is None or f[1] > sieger[1]):
            sieger = f
            if f[1] > 0.85:
                break
    if sieger is None:
        return None
    f = verfeinern(cv2.GaussianBlur(img, (3, 3), 0),
                   np.diag([1 / faktor, 1 / faktor, 1]) @ sieger[0], (3, 2, 2))
    if f is None or f[1] < 0.5:
        return None
    H = f[0]
    g = guete(cv2.cvtColor(cv2.GaussianBlur(img, (3, 3), 0), cv2.COLOR_BGR2LAB), H)
    if g < 0.8:
        return None
    # Aus dem Muster allein sind zehn Drehungen moeglich: die 20 zeigt nach oben
    def richtung_20(k):
        a, b = abbilden(H, [(0, 0), polar(36 * k, R_D2)])
        return (b - a) @ oben / np.linalg.norm(b - a)
    k = max(range(10), key=richtung_20) + drehung
    g36 = math.radians(36 * k)
    D = np.array([[math.cos(g36), -math.sin(g36), 0], [math.sin(g36), math.cos(g36), 0], [0, 0, 1]])
    return H @ D, f[1]


def raster(H, w, h):
    """Linien und Zahlen der Scheibe in Bildkoordinaten (0..1) fuer die Kontrolle am Handy."""
    linien = [[polar(a, r) for a in range(0, 361, 6)] for r in (R_BULL25, R_T1, R_T2, R_D1, R_D2)]
    linien += [[polar(i * 18 + 9, R_BULL25), polar(i * 18 + 9, R_D2)] for i in range(20)]
    zahlen = abbilden(H, [polar(i * 18, 190) for i in range(20)]) / [w, h]
    return {"linien": [(abbilden(H, l) / [w, h]).round(4).tolist() for l in linien],
            "zahlen": [[z, *p] for z, p in zip(ZAHLEN, zahlen.round(4).tolist())]}


# ---------------------------------------------------------------- Erkennung
def groesster_kanal(img):
    return cv2.max(cv2.max(img[..., 0], img[..., 1]), img[..., 2])


class Erkennung:
    """Vergleicht ruhige Bilder miteinander: Was neu im Bild steckt, ist ein Dart."""
    SCHWELLE = 26          # Helligkeitsunterschied, ab dem ein Pixel als veraendert gilt (gutes Licht)
    RUHE = 0.25            # so lange (Sekunden) muss das Bild ruhig sein, bevor ausgewertet wird ...
    RUHE_GROSS = 0.8       # ... und so lange, wenn die Aenderung groesser ist als ein Dart, etwa eine Hand
    EIN_DART = 5000        # groesser (mm2) war bei echten Wuerfen kein einzelner Dart
    DART_MIN, DART_MAX = 110, 7000   # Flaeche in mm2 der Scheibenebene
    ZEIGEN = 0.9           # so lange (Sekunden) auf einen Dart zeigen, um ihn zum Korrigieren auszuwaehlen ...
    ZEIGEN_FELD = 1.3      # ... und so lange danach auf das richtige Feld
    ZEIGEN_ENDE = 12       # ohne Feld verfaellt die Auswahl nach so vielen Sekunden

    def __init__(self, datei=None):
        self.datei = datei     # hier wird die Ausrichtung gemerkt
        self.lock = threading.RLock()
        self.nachsehen = False
        self.gestoert = 0
        self.H = self.roi_klein = None
        self.groesse = None
        self.status, self.text = "kalibrieren", "Scheibe noch nicht ausgerichtet"
        self._leeren()

    def _leeren(self):
        self.ref = self.leer = self.vorher = self.klein = self.anker = None
        self.letzte, self.wartend = [], []
        self.kein_dart = 0
        self.probe = None
        self.darts = []            # was gerade steckt, zum Korrigieren mit dem Finger
        self.nah = self.roi_klein  # Suchbereich samt Umgebung der Darts, halbe Aufloesung
        self.hand = self.ref_klein = self.wahl = None     # wahl: der mit dem Finger ausgewaehlte Dart
        self.beruehrt = False
        self.schwelle, self.rauschen, self.licht = self.SCHWELLE, 0.0, 1.0
        self.ruhig, self.ruhig_seit, self.pause = 0, 0.0, 0.0
        self.ziehen = False
        self.steckt = False

    # -- Ausrichten
    def kalibrieren(self, punkte, w, h):
        with self.lock:
            img = np.float32([[p[0] * w, p[1] * h] for p in punkte])
            if (not cv2.isContourConvex(img.reshape(-1, 1, 2))
                    or cv2.contourArea(img) < 0.02 * w * h):
                raise ValueError("Die vier Punkte passen nicht zusammen. Bitte noch einmal "
                                 "in der angezeigten Reihenfolge setzen.")
            mm = np.float32([polar(a, R_D2) for a in KALIB_WINKEL])
            self.H = cv2.getPerspectiveTransform(mm, img)
            self.Hinv = np.linalg.inv(self.H)
            self.groesse = (w, h)
            rand = self.zu_bild([polar(a, R_D2) for a in range(0, 360, 6)])
            self.ringe = np.tile(np.float32(self.RINGE), (12, 1))
            self.px_mm = math.sqrt(cv2.contourArea(rand) / (math.pi * R_D2 ** 2))
            # Suchbereich: etwas groesser als die Scheibe, weil Flights herausragen
            m = rand.mean(axis=0)
            self.roi = np.zeros((h, w), np.uint8)
            cv2.fillConvexPoly(self.roi, np.int32(m + (rand - m) * 1.35), 255)
            self.roi_klein = cv2.resize(self.roi, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_NEAREST)
            self.proben = {}
            self.fuss = self._kamera_fusspunkt(w, h)
            self._leeren()
            self.status, self.text = "bereit", "Ausgerichtet - Scheibe wird eingelesen"
            if self.datei:
                self.datei.write_text(json.dumps([punkte, w, h]), "utf-8")

    def _nachfuehren(self, img):
        """Kamera verrutscht? Scheibe neu suchen, die 20 bleibt in ihrer bisherigen Richtung."""
        a, b = self.zu_bild([(0, 0), polar(0, R_D2)])
        f = scheibe_finden(img, oben=(b - a) / np.linalg.norm(b - a))
        if f is None:
            return False
        w, h = self.groesse
        neu = abbilden(f[0], [polar(a, R_D2) for a in KALIB_WINKEL])
        try:
            self.kalibrieren((neu / [w, h]).tolist(), w, h)
        except ValueError:
            return False
        return True

    def zu_bild(self, pts):
        return cv2.perspectiveTransform(np.float32(pts).reshape(-1, 1, 2), self.H).reshape(-1, 2)

    def zu_mm(self, pts):
        return cv2.perspectiveTransform(np.float32(pts).reshape(-1, 1, 2),
                                        np.float32(self.Hinv)).reshape(-1, 2)

    def _kamera_fusspunkt(self, w, h):
        """Punkt der Scheibenebene, dem die Kamera senkrecht gegenueber steht.
        Alles, was aus der Scheibe ragt, erscheint von dort weg verschoben -
        die Spitze ist also das Ende, das naeher am Fusspunkt liegt."""
        s = max(w, h)
        N = np.array([[1 / s, 0, -w / 2 / s], [0, 1 / s, -h / 2 / s], [0, 0, 1]])
        H = N @ self.H
        H = H / np.linalg.norm(H[:, 0])
        a1, b1 = H[0, 0] * H[0, 1] + H[1, 0] * H[1, 1], H[2, 0] * H[2, 1]
        a2 = H[0, 0] ** 2 + H[1, 0] ** 2 - H[0, 1] ** 2 - H[1, 1] ** 2
        b2 = H[2, 0] ** 2 - H[2, 1] ** 2
        u = -(a1 * b1 + a2 * b2) / (a1 ** 2 + a2 ** 2 + 1e-12)
        f = 1 / math.sqrt(u) if u > 0 else 0.8
        if not 0.5 < f < 3:
            f = 0.8
        B = np.diag([1 / f, 1 / f, 1]) @ H
        B *= 2 / (np.linalg.norm(B[:, 0]) + np.linalg.norm(B[:, 1]))
        if B[2, 2] < 0:
            B = -B
        R = np.column_stack([B[:, 0], B[:, 1], np.cross(B[:, 0], B[:, 1])])
        return (-R.T @ B[:, 2])[:2]

    # -- Bild beruhigen: Wackeln ausgleichen, Empfindlichkeit ans Licht anpassen
    def _anker_setzen(self, img):
        """Merkpunkte der Scheibe (Drahtkreuzungen), an denen spaetere Bilder ausgerichtet werden."""
        self.anker = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        self.merkpunkte = cv2.goodFeaturesToTrack(self.anker, 300, 0.02, max(5, 8 * self.px_mm), mask=self.roi)
        hell = float(np.percentile(self.anker[self.roi > 0][::7], 90))
        self.licht = min(1.0, max(0.25, hell / 190))

    def _ausrichten(self, img):
        """Schiebt das Bild deckungsgleich auf den Anker. Scheibe und Handy wackeln bei jedem
        Treffer ein wenig; schon ein Pixel Versatz saehe sonst an allen Draehten wie ein Dart aus."""
        if self.anker is None:
            self._anker_setzen(img)
            return img
        if self.merkpunkte is None or len(self.merkpunkte) < 12:
            return img
        q, ok, _ = cv2.calcOpticalFlowPyrLK(self.anker, cv2.cvtColor(img, cv2.COLOR_BGR2GRAY),
                                            self.merkpunkte, None, winSize=(21, 21), maxLevel=3)
        ok = ok.ravel() > 0
        if ok.sum() < 12:
            return img
        M, drin = cv2.estimateAffine2D(q[ok], self.merkpunkte[ok], method=cv2.RANSAC,
                                       ransacReprojThreshold=1.0, confidence=0.995)
        if M is None or drin.sum() < max(10, 0.35 * ok.sum()) or np.abs(M[:, :2] - np.eye(2)).max() > 0.08:
            return img
        h, w = self.anker.shape
        ecken = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        if np.abs(ecken @ M[:, :2].T + M[:, 2] - ecken).max() < 0.05:
            return img
        return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def _empfindlichkeit(self, a, b):
        """Im Dunkeln sind Darts kontrastaermer, aber das Bild rauscht mehr: Schwelle dazwischen legen."""
        o = self._stichprobe(self.roi)
        d = cv2.absdiff(a[o], b[o]).max(axis=1)
        self.rauschen = 0.8 * self.rauschen + 0.2 * float(np.median(d)) if self.rauschen else float(np.median(d))
        self.schwelle = float(np.clip(max(self.SCHWELLE * self.licht, 3.2 * self.rauschen), 9, 40))

    # -- Ringe
    RINGE = (99.0, 107.0, 162.0, 170.0)       # Triple innen/aussen, Doppel innen/aussen nach Norm

    def _ringe_messen(self, img):
        """Wo liegen Triple- und Doppelring wirklich? Boards und Kalibrierung weichen um ein bis zwei
        Millimeter ab, bei nur 8 mm breiten Ringen zaehlt das. Gemessen wird an den Farben Rot und
        Gruen der leeren Scheibe, je 30 Grad."""
        self.ringe = np.tile(np.float32(self.RINGE), (12, 1))
        farbe = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[..., 1].astype(np.float32)
        winkel = np.array([w for w in range(360) if 3 <= (w + 9) % 18 <= 15])     # ohne Draehte
        for spalte, (lo, hi) in ((0, (92, 114)), (2, (155, 177))):
            radien = np.arange(lo, hi, 0.25)
            q = self.zu_bild([polar(w, k) for w in winkel for k in radien]).reshape(len(winkel), len(radien), 2)
            a = np.abs(cv2.remap(farbe, q[..., 0], q[..., 1], cv2.INTER_LINEAR) - 128)
            gemessen = np.full((12, 2), np.nan)
            for k in range(12):
                p = a[np.abs((winkel - k * 30 + 180) % 360 - 180) <= 24].mean(axis=0)
                p = p - np.percentile(p, 10)
                j = np.nonzero(p > 0.5 * p.max())[0]
                rand = radien[j[0]], radien[j[-1]]
                if p.max() > 8 and 6 < rand[1] - rand[0] < 13:
                    gemessen[k] = rand
            soll = self.ringe[0, spalte:spalte + 2]
            gut = np.abs(gemessen - soll).max(axis=1) < 4.5
            if gut.sum() >= 8:                # sonst Normmasse behalten
                gemessen[~gut] = np.median(gemessen[gut], axis=0)
                self.ringe[:, spalte:spalte + 2] = gemessen

    def zu_wertung(self, pts):
        """Bildpunkte in mm, so gestreckt, dass die gemessenen Ringe auf den Normmassen liegen."""
        out = []
        for x, y in self.zu_mm(pts):
            radius = math.hypot(x, y)
            k = math.degrees(math.atan2(x, -y)) % 360 / 30
            i, teil = int(k) % 12, k % 1
            ist = self.ringe[i] * (1 - teil) + self.ringe[(i + 1) % 12] * teil
            neu = np.interp(radius, [0, 20, *ist, 260], [0, 20, *self.RINGE, 260])
            f = neu / radius if radius > 1e-6 else 1.0
            out.append((x * f, y * f))
        return np.float32(out)

    # -- Bildvergleich
    @staticmethod
    def _kanten(img):
        """Wie stark sich ein Pixel aendert, wenn das Bild um einen Pixel verrutscht."""
        return groesster_kanal(cv2.morphologyEx(img, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)))

    def _stichprobe(self, roi):
        """Jedes siebte Pixel des Suchbereichs, einmal ausgerechnet: spart im Browser viel Zeit."""
        if roi.shape not in self.proben:
            ys, xs = np.nonzero(roi)
            self.proben[roi.shape] = ys[::7], xs[::7]
        return self.proben[roi.shape]

    def _diff(self, a, b, roi=None, ueberall=False):
        """Groesster Farbunterschied je Pixel, Belichtungsschwankung herausgerechnet.
        ueberall: auch ausserhalb des Suchbereichs"""
        roi = self.roi if roi is None else roi
        o = self._stichprobe(roi)
        x, y = (k[o].astype(np.float32).ravel() for k in (a, b))
        gut = (x > 80 * self.licht) & (y > 50 * self.licht) & (x < 235) & (y < 235)
        faktor = np.clip(np.median(y[gut] / x[gut]), 0.6, 1.6) if gut.sum() > 200 else 1.0
        d = groesster_kanal(cv2.absdiff(cv2.convertScaleAbs(a, alpha=float(faktor)), b))
        d = cv2.subtract(d, cv2.convertScaleAbs(self._kanten(a), alpha=0.12))    # Restversatz an Kanten
        return d if ueberall else cv2.bitwise_and(d, roi)

    def _schatten_weg(self, d, vor, nach):
        """Schatten machen eine Stelle dunkler, lassen die Farbe aber gleich.
        Solche Pixel zaehlen nicht zum Dart."""
        ys, xs = np.nonzero(d > 0.3 * self.schwelle)
        if not len(ys):
            return d
        a = cv2.GaussianBlur(vor, (5, 5), 0)[ys, xs].astype(np.float32)
        b = cv2.GaussianBlur(nach, (5, 5), 0)[ys, xs].astype(np.float32)
        k = (a * b).sum(1) / ((a * a).sum(1) + 1)
        rest = np.abs(b - k[:, None] * a).max(1)
        weg = (k > 0.55) & (k < 1) & (rest < 0.27 * self.schwelle)
        d = d.copy()
        d[ys[weg], xs[weg]] = 0
        return d

    def _maske(self, d):
        m = (d > self.schwelle).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        return cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

    def _flaeche(self, m):
        return cv2.countNonZero(m) / self.px_mm ** 2

    def neu_einlesen(self):
        with self.lock:
            self._leeren()
            self.nachsehen = True

    def ziehen_abwarten(self, an=True):
        with self.lock:
            self.ziehen = an and self.steckt

    def _bewegt(self, img):
        """Bewegung gegenueber dem vorigen Bild? Grob und verkleinert, das ist schnell und
        Rauschen zaehlt nicht als Bewegung."""
        vorher, self.klein = self.klein, cv2.blur(cv2.resize(img, None, fx=0.5, fy=0.5,
                                                             interpolation=cv2.INTER_AREA), (3, 3))
        if vorher is None:
            return False
        m = (self._diff(vorher, self.klein, self.nah) > self.schwelle).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        return 4 * self._flaeche(m) > self.DART_MIN / 2

    def bild(self, jpg, jetzt=None):
        """Ein Kamerabild auswerten. Rueckgabe: None, ('wurf', dart), ('gezogen',) oder beim Korrigieren mit
        dem Finger ('gewaehlt', dart), ('ziel', dart, feld), ('gleich', dart, feld), ('korrigiert', dart, feld),
        ('abgebrochen',)."""
        jetzt = time.monotonic() if jetzt is None else jetzt
        with self.lock:
            img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
            if img is None or self.H is None:
                return None
            if (img.shape[1], img.shape[0]) != self.groesse:
                self.status, self.text = "kalibrieren", "Handy gedreht - bitte neu ausrichten"
                return None
            img = cv2.GaussianBlur(img, (3, 3), 0)
            img = self._ausrichten(img)
            vorher, self.vorher = self.vorher, img
            bewegt = self._bewegt(img)
            if vorher is None:
                self.ruhig_seit = jetzt
                return None
            if self.wartend:
                return ("wurf", self.wartend.pop(0))
            if self.darts and (bewegt or self.hand or self.wahl) and (e := self._zeigen(img, jetzt)):
                return e
            if bewegt:
                self.ruhig, self.pause = 0, 0.0
                self.ruhig_seit = jetzt
                self.letzte = []
                self.status, self.text = "bewegung", "Bewegung ..."
                return None
            self.ruhig += 1
            self.letzte = [*self.letzte, img][-3:]
            if self.ruhig < 2 or jetzt - self.ruhig_seit < self.RUHE or jetzt < self.pause:
                return None
            if self.hand and (self.wahl or jetzt - self.hand["da"] < 6):       # eine stille Hand ist kein Dart
                return None
            self.pause = jetzt + self.RUHE           # solange sich nichts tut, reicht das
            self._empfindlichkeit(vorher, img)
            # Mittel aus den ruhigen Bildern: weniger Rauschen
            summe = np.zeros(img.shape, np.float32)
            for b in self.letzte:
                cv2.accumulate(b, summe)
            return self._auswerten(cv2.convertScaleAbs(summe, alpha=1 / len(self.letzte)),
                                   jetzt - self.ruhig_seit)

    def _auswerten(self, img, ruhe=9.0):
        if self.ref is None:
            if self.nachsehen:
                self.nachsehen = False
                if self._nachfuehren(img):
                    self._anker_setzen(img)
            self.ref = self.leer = img
            self._ringe_messen(img)
            self.steckt = self.ziehen = False
        d_leer = self._diff(self.leer, img)
        m_leer = self._flaeche(self._maske(d_leer))
        if self.steckt and m_leer < self.DART_MIN:
            self.ref = self.leer = img
            self.steckt = self.ziehen = False
            self.darts, self.nah, self.wahl, self.beruehrt = [], self.roi_klein, None, False
            self.status, self.text = "bereit", "Bereit"
            return ("gezogen",)
        if self.beruehrt:                    # beim Anfassen etwas verbogene Darts sind keine neuen
            self.beruehrt = False
            if all(self._steckt(d, d_leer) for d in self.darts):
                self.ref = img
        if self.ziehen:
            self.status, self.text = "ziehen", "Darts ziehen"
            return None

        roh = d_leer if self.ref is self.leer else self._diff(self.ref, img)
        m = self._maske(self._schatten_weg(roh, self.ref, img))
        flaeche = self._flaeche(m)
        if flaeche < self.DART_MIN:
            self.status, self.text = "bereit", "Bereit"
            if flaeche < self.DART_MIN / 4:      # langsame Lichtaenderungen mitnehmen
                self.ref = img
                if not self.steckt:
                    self.leer = img
            return None
        if flaeche > self.EIN_DART and ruhe < self.RUHE_GROSS:
            return None
        if flaeche > self.DART_MAX:
            self.gestoert += 1
            self.status = "gestoert"
            if self.steckt:
                self.text = "Kamera verrutscht? Darts ziehen, dann „Scheibe ist leer“ drücken"
            else:
                self.text = "Bild stark verändert, suche die Scheibe neu ..."
                if self.gestoert % 6 == 3 and self._nachfuehren(img):
                    self.text = "Kamera hat sich bewegt, automatisch neu ausgerichtet"
            return None
        self.gestoert = 0
        if self.steckt:
            # Sieht die geaenderte Stelle wieder aus wie die leere Scheibe? Dann wurde gezogen.
            w = m > 0
            jetzt = d_leer[w].mean()
            davor = self._diff(self.leer, self.ref)[w].mean()
            if jetzt < 0.5 * davor:
                self.ziehen = True
                self.status, self.text = "ziehen", "Darts ziehen"
                return None
        self.heller = cv2.subtract(*(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY).astype(np.float32) for b in (img, self.ref)))
        neue = self._spitzen(roh, m)
        if not neue:
            self.status, self.text = "gestoert", "Änderung erkannt, aber kein Dart"
            self.kein_dart += 1
            if self.kein_dart == 1:
                self.probe = (self.ref, img, "kein Dart")
            if self.kein_dart > 12:      # bleibt so: hinnehmen, sonst stoert es jeden weiteren Dart
                self.kein_dart = 0
                self.ref = img
                if not self.steckt:
                    self.leer = img
            return None
        self.kein_dart = 0
        wuerfe = [werten(float(x), float(y)) for x, y in self.zu_wertung([p for p, _ in neue])]
        self.probe = (self.ref, img, wuerfe)
        self.darts += [self._merken(w, p, teil, img) for w, (p, teil) in zip(wuerfe, neue)]
        k = 2 * round(25 * self.px_mm) + 1
        for _, teil in neue:
            teil = cv2.resize(255 * teil, self.nah.shape[1::-1], interpolation=cv2.INTER_AREA)
            self.nah = cv2.max(self.nah, 255 * (cv2.dilate(teil, np.ones((k, k), np.uint8)) > 0).astype(np.uint8))
        self.ref = img
        self.steckt, self.wahl = True, None
        self.wartend = wuerfe[1:]
        self.status, self.text = "bereit", "Erkannt: " + ", ".join(w["name"] for w in wuerfe)
        return ("wurf", wuerfe[0])

    def _spitzen(self, roh, m):
        """Alle neuen Darts als (Spitze, Maske). Meist einer; bei schnellen Wuerfen auch zwei oder drei."""
        gefunden = []
        while len(gefunden) < 3:
            f = self._spitze(roh, m, weiterer=bool(gefunden))
            if f is None:
                break
            gefunden.append((f[0], cv2.subtract(m, f[1])))
            m = f[1]
        return gefunden

    # -- Korrigieren mit dem Finger: erst auf den steckenden Dart zeigen, dann auf das richtige Feld
    def _merken(self, wurf, spitze, maske, nach):
        """ende: das Ende am Flight; nach: Bild direkt nach diesem Wurf"""
        ys, xs = np.nonzero(maske)
        p = np.column_stack([xs, ys]).astype(np.float32)
        ende = p[np.linalg.norm(p - spitze, axis=1).argmax()] if len(p) else np.float32(spitze)
        return {"wurf": wurf, "spitze": np.float32(spitze), "ende": ende, "maske": maske,
                "stark": float(self._diff(self.leer, nach)[maske > 0].mean()) if len(p) else 0.0}

    def _steckt(self, dart, d_leer, verdeckt=None):
        """Steckt der Dart noch? None, wenn die Hand ihn zum groessten Teil verdeckt."""
        w = dart["maske"] > 0
        if verdeckt is not None:
            frei = w & ~verdeckt
            if frei.sum() < 0.15 * w.sum():
                return None
            w = frei
        return bool(w.any() and d_leer[w].mean() > 0.5 * dart["stark"])

    def _fingerspitze(self, img):
        """Eine Hand kommt vom Bildrand und ist groesser als jeder Dart. Rueckgabe: ihr aeusserstes Ende
        vor der Scheibe als Bildpunkt oder None. Gesucht wird schnell in einem Viertel der Aufloesung."""
        def klein(b):
            return cv2.resize(b, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
        if self.ref_klein is None or self.ref_klein[0] is not self.ref:
            self.ref_klein = self.ref, klein(self.ref)
        vor, jetzt, roi = self.ref_klein[1], klein(img), self.nah[::2, ::2]
        d = self._schatten_weg(self._diff(vor, jetzt, self.roi_klein[::2, ::2], ueberall=True), vor, jetzt)
        m = cv2.morphologyEx((d > 0.75 * self.schwelle).astype(np.uint8), cv2.MORPH_OPEN,
                             np.ones((3, 3), np.uint8))
        # Haut hebt sich von hellen Feldern wenig ab: Luecken im Finger ueberbruecken
        n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(m, np.ones((7, 7), np.uint8)))
        lab[m == 0] = 0
        if n > 1:
            st[1:, cv2.CC_STAT_AREA] = np.bincount(lab.ravel(), minlength=n)[1:]
        if n < 2:
            return None
        i = 1 + int(st[1:, cv2.CC_STAT_AREA].argmax())
        mm2 = (4 / self.px_mm) ** 2                       # so viel Scheibe zeigt ein Pixel
        if st[i, cv2.CC_STAT_AREA] * mm2 < self.EIN_DART:
            return None
        ys, xs = np.nonzero(lab == i)
        h, w = m.shape
        rand = (xs < 2) | (ys < 2) | (xs > w - 3) | (ys > h - 3)
        drin = roi[ys, xs] > 0
        if not rand.any() or drin.sum() * mm2 < self.DART_MIN or drin.sum() > 0.7 * cv2.countNonZero(roi):
            return None
        self.handmaske = lab == i
        p = np.column_stack([xs, ys]).astype(np.float32)
        weit = np.linalg.norm(p[drin] - p[rand].mean(axis=0), axis=1)
        return self._fingerkuppe(img, p[drin][weit > weit.max() - 2].mean(axis=0) * 4 + 1.5)

    def _fingerkuppe(self, img, p):
        """Das grob gefundene Ende in voller Aufloesung: dem Finger bis zu seinem Ende folgen"""
        k = int(50 * self.px_mm)
        x0, y0 = max(0, int(p[0]) - k), max(0, int(p[1]) - k)
        d = groesster_kanal(cv2.absdiff(*(z[y0:y0 + 2 * k, x0:x0 + 2 * k] for z in (self.ref, img))))
        m = cv2.morphologyEx((d > 0.75 * self.schwelle).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        ys, xs = np.nonzero(m)
        q = np.column_stack([xs, ys]).astype(np.float32) + np.float32([x0, y0])
        for _ in range(3):
            finger = q[np.linalg.norm(q - p, axis=1) < 40 * self.px_mm]
            if len(finger) < 60 * self.px_mm ** 2:
                break
            v = p - finger.mean(axis=0)
            v = v / (np.linalg.norm(v) + 1e-6)
            n = np.array([-v[1], v[0]])
            t, quer = (q - p) @ v, (q - p) @ n
            nah = (np.abs(quer) < 12 * self.px_mm) & (t > -10 * self.px_mm)
            breite = np.bincount((t[nah] + 10 * self.px_mm).astype(int))      # so breit ist der Finger je Pixel Laenge
            ende = luecke = 0
            for j, b in enumerate(breite):
                luecke = 0 if b >= 4 * self.px_mm else luecke + 1
                if luecke > 6 * self.px_mm:
                    break
                if not luecke:
                    ende = j
            ende -= 10 * self.px_mm
            kuppe = nah & (t <= ende) & (t > ende - 9 * self.px_mm)
            if not kuppe.any():
                break
            p = p + v * (ende - 3 * self.px_mm) + n * np.median(quer[kuppe])  # sie liegt etwas vor dem Rand auf
        return np.float32(p)

    def _zeigen(self, img, jetzt):
        """Verfolgt den Finger. Rueckgabe: Ereignis (siehe bild) oder None"""
        p, h, w = self._fingerspitze(img), self.hand, self.wahl
        if p is not None:
            self.beruehrt = True
        if w and jetzt > w["bis"]:
            self.wahl = None
            return ("abgebrochen",)
        if h and p is not None and np.linalg.norm(p - h["spitze"]) < 14 * self.px_mm:
            h["daneben"] = 0
        elif h and not h["daneben"]:
            h["daneben"] = 1                 # ein einzelnes Bild kann taeuschen
            return None
        else:
            self.hand = None if p is None else {"spitze": p, "seit": jetzt, "da": h["da"] if h else jetzt,
                                                "daneben": 0, "fertig": False}
        if p is None:
            if w and w["fest"]:
                return self._uebernehmen(img)
            if w:                            # Hand kurz weg: danach zaehlt jede Stelle als neues Zeigen
                w["frei"], w["spur"], w["feld"] = True, [], None
            return None
        ruhig = jetzt - self.hand["seit"] >= self.ZEIGEN and not self.hand["fertig"]
        if w:
            w["frei"] = w["frei"] or np.linalg.norm(p - w["ort"]) > 25 * self.px_mm
            if not w["frei"]:
                return None
            am_flight = self._gezeigt(p, 8, 0.6)
            if am_flight is None:
                return self._feld_zeigen(img, p, jetzt)
            w["spur"], w["feld"] = [], None
            if am_flight is w["dart"]:
                return None
            dart = am_flight                 # doch ein anderer Dart
        else:
            dart = self._gezeigt(p, 110)
        if not ruhig:
            return None
        self.hand["fertig"] = True
        if dart is None:
            return None
        self.wahl = {"dart": dart, "ort": p, "bis": jetzt + self.ZEIGEN_ENDE, "frei": False,
                     "spur": [], "feld": None, "fest": None, "seit": jetzt, "gemeldet": None}
        return ("gewaehlt", dart["wurf"])

    def _gezeigt(self, p, weite, ab=0.0):
        """Der naechste Dart im Umkreis von weite mm; ab: nur der hintere Teil zaehlt (0 Spitze, 1 Flight)"""
        def abstand(d):
            v = d["ende"] - d["spitze"]
            t = np.clip((p - d["spitze"]) @ v / (v @ v + 1e-6), ab, 1)
            return np.linalg.norm(d["spitze"] + t * v - p) / self.px_mm
        d = min(self.darts, key=abstand)
        return d if abstand(d) < weite else None

    def _feld_zeigen(self, img, p, jetzt):
        """Ein Dart ist ausgewaehlt, der Finger zeigt auf ein Feld. Es gilt, wenn er lange genug darauf bleibt."""
        w = self.wahl
        w["spur"] = [*w["spur"], p][-5:]
        feld = self._feld(np.median(w["spur"], axis=0))
        name = feld and feld["name"]
        if name != w["feld"]:
            w["feld"], w["seit"] = name, jetzt
            return None
        if name is None or jetzt - w["seit"] < 0.3:
            return None
        w["bis"] = jetzt + self.ZEIGEN_ENDE
        if jetzt - w["seit"] >= self.ZEIGEN_FELD:
            w["fest"], self.hand["fertig"] = feld, True
        if w["fest"]:
            hand = cv2.resize(self.handmaske.astype(np.uint8), img.shape[1::-1], interpolation=cv2.INTER_NEAREST)
            if e := self._uebernehmen(img, cv2.dilate(hand, np.ones((9, 9), np.uint8)) > 0):
                return e
            if w["gemeldet"] != "gleich":
                w["gemeldet"] = "gleich"
                return ("gleich", w["dart"]["wurf"], w["fest"])
            return None
        if name != w["gemeldet"]:
            w["gemeldet"] = name
            return ("ziel", w["dart"]["wurf"], feld)
        return None

    def _uebernehmen(self, img, hand=None):
        """Das gezeigte Feld eintragen, falls noch alle Darts stecken: Wer sie zieht, haelt die Hand auch vor
        die Scheibe. Verdeckt die Hand den Dart ganz, bleibt es offen, bis sie weg ist."""
        w, d_leer = self.wahl, self._diff(self.leer, img)
        da = [self._steckt(d, d_leer, hand) for d in self.darts]
        if any(x is False for x in da):
            self.wahl = None
            return ("abgebrochen",)
        if next(x for d, x in zip(self.darts, da) if d is w["dart"]) is None:
            return None
        self.wahl = None
        return ("korrigiert", w["dart"]["wurf"], w["fest"])

    def _feld(self, p):
        """Feld unter dem Finger. Triple, Doppel und Bull sind schmaler als ein Finger, deshalb gelten sie
        hier ringsum 3 mm breiter. Knapp ausserhalb der Scheibe ist ein Fehlwurf, noch weiter weg nichts."""
        x, y = map(float, self.zu_wertung([p])[0])
        r = math.hypot(x, y)
        if r > 205:
            return None
        for innen, aussen in ((0, R_BULL), (R_T1, R_T2), (R_D1, R_D2)):
            if innen - 3 <= r <= aussen + 3:
                f = (innen + aussen) / 2 / max(r, 1e-6)
                return werten(x * f, y * f)
        return werten(x, y)

    def _dartlinie(self, roh, m, weiterer):
        """Laengste durchgehende Linie im Bildunterschied, die zur Kameraperspektive passt: der Dart
        von der Spitze bis zum Flight, auch wenn ihn andere Darts teilweise verdecken.
        Rueckgabe: vorderes Ende, Richtung zum Flight, Laenge in Pixeln."""
        n, lab, st, mitten = cv2.connectedComponentsWithStats(m)
        if n < 2:
            return None
        gross = 1 + int(st[1:, cv2.CC_STAT_AREA].argmax())
        if st[gross, cv2.CC_STAT_AREA] < (self.DART_MIN if weiterer else 40) * self.px_mm ** 2:
            return None
        c = mitten[gross]
        cm = self.zu_mm([c])[0]
        weg = cm - self.fuss
        a, b = self.zu_bild([cm - weg * 0.02, cm + weg * 0.02])
        grund = math.atan2(b[1] - a[1], b[0] - a[0])
        # Schattenverdaechtiges (in roh, aber nicht in m) zaehlt weniger: graue Barrels sehen
        # auf hellen Feldern wie Schatten aus
        karte = np.minimum(roh, 60).astype(np.float32)
        karte[m == 0] *= 0.6
        karte = cv2.blur(karte, (3, 3))
        t = np.arange(-int(190 * self.px_mm), int(110 * self.px_mm), 1.0)
        boden = 0.3 * self.schwelle

        def suche(winkel, versatz):
            w = np.repeat(winkel, len(versatz))
            o = np.tile(versatz, len(winkel))
            dx, dy = np.cos(w)[:, None], np.sin(w)[:, None]
            x = c[0] + dx * t - dy * o[:, None]
            y = c[1] + dy * t + dx * o[:, None]
            wert = cv2.remap(karte, np.float32(x), np.float32(y), cv2.INTER_LINEAR)
            # Verdeckte Stellen kosten wenig, damit die Linie sie ueberbrueckt
            wert = np.where(wert > boden, np.minimum(wert, 45), -0.15 * self.schwelle)
            summe = np.cumsum(wert, axis=1)
            vorher = np.minimum.accumulate(np.c_[np.zeros(len(w), np.float32), summe[:, :-1]], axis=1)
            teil = summe - vorher
            i = int(teil.max(axis=1).argmax())
            e = int(teil[i].argmax())
            davor = np.r_[0.0, summe[i, :-1]][:e + 1]
            return w[i], o[i], int(len(davor) - 1 - davor[::-1].argmin()), e

        w, o, _, _ = suche(grund + np.radians(np.arange(-36, 37, 2)), np.arange(-40, 41, 1.5) * self.px_mm)
        w, o, i, e = suche(w + np.radians(np.arange(-2, 2.1, 0.5)), o + np.arange(-2, 2.1, 0.5))
        v = np.array([math.cos(w), math.sin(w)])
        start = c + np.array([-v[1], v[0]]) * o + v * t[i]
        if weiterer:                              # nur ein Rest des ersten Darts?
            q = np.float32(start + v * np.arange(0, t[e] - t[i] + 1)[:, None])
            belegt = cv2.remap(cv2.dilate(m, np.ones((3, 3), np.uint8)), q[:, :1], q[:, 1:], cv2.INTER_NEAREST)
            if belegt.mean() < 0.6:
                return None
        return start, v, float(t[e] - t[i])

    def _spitze(self, roh, m, weiterer=False):
        """Spitze des deutlichsten Darts und die Maske ohne ihn."""
        if np.linalg.norm(self.fuss) > 150:       # seitliche Kamera: Richtung der Darts ist bekannt
            f = self._dartlinie(roh, m, weiterer)
            if f is None:
                return None
            start, v, lang = f
            if lang < (70 if weiterer else 18) * self.px_mm:
                return None
            ys, xs = np.nonzero(m)
            ab = np.column_stack([xs, ys]) - start
            laengs = ab @ v
            nah = ((np.abs(ab @ [-v[1], v[0]]) < 26 * self.px_mm)
                   & (laengs > -40 * self.px_mm) & (laengs < lang + 45 * self.px_mm))
            rest = m.copy()
            rest[ys[nah], xs[nah]] = 0
            start, v = self._mittig(np.column_stack([xs, ys]).astype(np.float32), start, v)
            return self._spitze_auf_dunkel(*self._spitze_verfolgen(roh, start, v)), rest
        n, lab, st, _ = cv2.connectedComponentsWithStats(m)
        mind = max(6, 6 * self.px_mm ** 2)
        teile = sorted((i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= mind),
                       key=lambda i: -st[i, cv2.CC_STAT_AREA])
        if not teile:
            return None

        def punkte(ids):
            ys, xs = np.nonzero(np.isin(lab, ids))
            return np.column_stack([xs, ys]).astype(np.float32)

        def achse(p):
            vx, vy, x0, y0 = cv2.fitLine(p, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
            return np.array([vx, vy]), np.array([x0, y0])

        def richtung(a, b):
            """+1: a liegt zum Kamera-Fusspunkt hin, -1: b, um 0: quer dazu."""
            am, bm = self.zu_mm([a, b])
            return ((np.linalg.norm(bm - self.fuss) - np.linalg.norm(am - self.fuss))
                    / (np.linalg.norm(bm - am) + 1e-6))

        def eignung(i):
            q = punkte([i])
            v, p0 = achse(q)
            t = (q - p0) @ v
            lang, breit = np.ptp(t), np.ptp((q - p0) @ [-v[1], v[0]])
            schlank = max(0.05, 1 - breit / (lang + 1e-6))
            return lang * schlank * (0.1 + abs(richtung(p0 + v * t.min(), p0 + v * t.max())))

        # Ein Dart zerfaellt auf dunklen Feldern oft in Stuecke. Vom schlanken Stueck aus,
        # das zur Kameraperspektive passt (nicht vom Flight), alles auf der Achse einsammeln
        dabei = [max(teile[:5], key=eignung)]
        for _ in range(2):
            v, p0 = achse(punkte(dabei))
            t = (punkte(dabei) - p0) @ v
            for i in teile:
                if i in dabei:
                    continue
                q = punkte([i]) - p0
                luecke = max(t.min() - (q @ v).max(), (q @ v).min() - t.max(), 0)
                if (np.abs(q @ [-v[1], v[0]]).mean() < 6 * self.px_mm
                        and luecke < 45 * self.px_mm):
                    dabei.append(i)
        p = punkte(dabei)
        v, p0 = achse(p)
        t, quer = (p - p0) @ v, (p - p0) @ [-v[1], v[0]]
        lang = t.max() - t.min()
        if lang < 18 * self.px_mm:
            return None
        if weiterer and (lang < 45 * self.px_mm or len(p) < self.DART_MIN * self.px_mm ** 2
                         or abs(richtung(p0 + v * t.min(), p0 + v * t.max())) < 0.6
                         or np.ptp(quer) > 0.6 * lang):
            return None                         # nur ein Rest des ersten Darts
        rest = m.copy()
        ys, xs = np.nonzero(m)
        ab = np.column_stack([xs, ys]) - p0
        laengs = ab @ v
        nah = ((np.abs(ab @ [-v[1], v[0]]) < 24 * self.px_mm)
               & (laengs > t.min() - 40 * self.px_mm) & (laengs < t.max() + 45 * self.px_mm))
        rest[ys[nah], xs[nah]] = 0

        # Welches Ende steckt? Kamerageometrie plus: der Flight ist breiter als die Spitze.
        a, b = p0 + v * t.min(), p0 + v * t.max()
        geo = richtung(a, b)
        ba = np.ptp(quer[t < t.min() + 0.3 * lang])
        bb = np.ptp(quer[t > t.max() - 0.3 * lang])
        if geo + (bb - ba) / (ba + bb + 1e-6) < 0:
            v, t, quer = -v, -t, -quer          # Spitze liegt danach bei t.min()

        # Achse nur aus der vorderen Haelfte: Flight zieht sie sonst zur Seite
        vorn = p[t < t.min() + 0.5 * lang]
        ende = t.min()
        if len(vorn) > 20:
            v2, p2 = achse(vorn)
            if abs(v2 @ v) > 0.9:
                v, p0 = (v2 if v2 @ v > 0 else -v2), p2
                ende = ((vorn - p0) @ v).min()
        # Verdeckt ein anderer Dart die Mitte, liegt die Spitze als eigenes Stueck weiter vorn
        ys, xs = np.nonzero(roh > 0.6 * self.schwelle)
        ab = np.column_stack([xs, ys]) - p0
        laengs, seite = ab @ v, np.abs(ab @ [-v[1], v[0]])
        for _ in range(3):
            vor = laengs[(seite < 4.5 * self.px_mm) & (laengs < ende - 1) & (laengs > ende - 30 * self.px_mm)]
            if len(vor) < 7 * self.px_mm ** 2:
                break
            ende = float(np.percentile(vor, 3))
        return self._spitze_auf_dunkel(*self._spitze_verfolgen(roh, p0 + v * ende, v)), rest

    def _mittig(self, p, start, v):
        """Die laengste Linie laeuft gern schraeg durch das breite Barrel. Achse auf dessen Mitte ziehen."""
        s0, v0 = start, v
        for breit in (7, 5):
            ab = p - start
            vorn = p[(np.abs(ab @ [-v[1], v[0]]) < breit * self.px_mm)
                     & (np.abs(ab @ v - 10 * self.px_mm) < 25 * self.px_mm)]
            if len(vorn) < 20 * self.px_mm ** 2:
                return s0, v0
            vx, vy, x0, y0 = cv2.fitLine(vorn, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
            v2 = np.array([vx, vy]) * (1 if np.array([vx, vy]) @ v > 0 else -1)
            if v2 @ v0 < 0.94:
                return s0, v0
            v = v2
            start = np.array([x0, y0]) + v * np.percentile((vorn - [x0, y0]) @ v, 2)
        schief = max(abs((start + v * t - s0) @ [-v0[1], v0[0]]) for t in (0, 25 * self.px_mm))
        return (start, v) if schief > 2 * self.px_mm else (s0, v0)

    def _spitze_verfolgen(self, roh, start, v):
        """Folgt der duennen Stahlspitze vom Barrel bis zum Einstich. Sie ist ein schmaler Strich,
        in dem sich mehr aendert als links und rechts daneben, und darf leicht neben der Achse des
        Barrels liegen. v zeigt vom Einstich zum Flight."""
        halb = max(5, round(4.5 * self.px_mm))          # Suchbreite links und rechts der Achse
        n = np.array([-v[1], v[0]])
        weit, zurueck = int(42 * self.px_mm), int(20 * self.px_mm)
        s = np.arange(-zurueck, weit)
        o = np.arange(-halb - 4, halb + 5)
        q = start - v * s[:, None, None] + n * o[None, :, None]
        prof = cv2.remap(roh, np.float32(q[..., 0]), np.float32(q[..., 1]), cv2.INTER_LINEAR).astype(np.float32)
        prof = cv2.blur(prof, (1, 3))
        mitte = cv2.blur(prof, (3, 1))[:, 4:-4]
        strich = mitte - np.maximum(prof[:, :-8], prof[:, 8:])   # Kontrast zu beiden Seiten
        schwelle = max(3.0, 0.25 * self.schwelle)
        # Beste gerade Linie: seitlicher Versatz und Neigung frei, Ende dort, wo die Summe am groessten ist
        guete = np.clip(strich - schwelle, -schwelle, 2 * schwelle)
        i = np.arange(len(s))
        beste = (0.0, 0, 0, 0)
        for neigung in np.linspace(-0.14, 0.14, 15):
            for versatz in range(-halb, halb + 1):
                j = np.rint(versatz + neigung * s).astype(int) + halb
                drin = (j >= 0) & (j < guete.shape[1])
                summe = np.cumsum(np.where(drin, guete[i, np.clip(j, 0, guete.shape[1] - 1)], -schwelle))
                # Anfang frei: groesste Teilsumme, die am Einstich endet
                teil = summe - np.minimum.accumulate(np.r_[0.0, summe[:-1]])
                k = int(teil.argmax())
                wert = float(teil[k]) - 0.4 * schwelle * abs(versatz)
                if wert > beste[0]:
                    beste = (wert, k, versatz, neigung)
        wert, k, versatz, neigung = beste
        if wert < 6 * self.px_mm * schwelle:
            return start + v * 1.5, v
        j = np.clip(np.rint(versatz + neigung * s).astype(int) + halb, 0, guete.shape[1] - 1)
        # Ende dort, wo der Strich auf die Haelfte abfaellt (Weichzeichnen verlaengert ihn)
        kern = np.median(strich[i, j][max(0, k - int(8 * self.px_mm)):max(1, k - 1)])
        while k > 2 and strich[k, j[k]] < 0.65 * kern:
            k -= 1
        v2 = v - n * neigung
        return start - v * s[k] + n * (versatz + neigung * s[k]), v2 / np.linalg.norm(v2)

    def _spitze_auf_dunkel(self, ende, v, runden=2):
        """Auf Schwarz und Rot hebt sich die Stahlspitze nur schwach ab, dort aber immer heller als die
        Scheibe; direkt hinter dem Einstich liegt ein dunkler Schatten. Laeuft die Spitze vom hellen
        ins dunkle Feld, endet die normale Suche am Draht. Hier geht es bis zum Einstich weiter."""
        n = np.array([-v[1], v[0]])
        halb, rand = max(4, round(5.5 * self.px_mm)), max(3, round(2 * self.px_mm))
        zurueck = round(4 * self.px_mm)
        s = np.arange(-zurueck, int(20 * self.px_mm))          # waechst zum Einstich hin
        o = np.arange(-halb - rand, halb + rand + 1)
        q = ende - v * s[:, None, None] + n * o[None, :, None]
        prof = cv2.remap(self.heller, np.float32(q[..., 0]), np.float32(q[..., 1]), cv2.INTER_LINEAR)
        prof = cv2.blur(prof, (1, 3))
        rauschen = 1.48 * float(np.median(np.abs(prof)))
        strich = (cv2.blur(prof, (3, 1))[:, rand:-rand]
                  - np.maximum(np.maximum(prof[:, :-2 * rand], prof[:, 2 * rand:]), 0))
        schwelle = float(np.clip(1.5 * rauschen, 4, 9))
        guete = np.clip(strich - schwelle, -schwelle, 2 * schwelle)
        i, beste = np.arange(len(s)), (0.0, 0, 0, None)
        for neigung in np.linspace(-0.25, 0.25, 11):
            for versatz in range(-halb, halb + 1):
                j = np.rint(versatz + neigung * s).astype(int) + halb
                drin = (j >= 0) & (j < guete.shape[1])
                summe = np.cumsum(np.where(drin, guete[i, np.clip(j, 0, guete.shape[1] - 1)], -schwelle))
                davor = np.minimum.accumulate(np.r_[0.0, summe[:-1]])
                teil = summe - davor
                k = int(teil.argmax())
                wert = float(teil[k]) - 0.5 * schwelle * abs(versatz)
                if wert > beste[0]:
                    a = k - int(np.r_[0.0, summe[:-1]][:k + 1][::-1].argmin())
                    beste = (wert, a, k, j)
        wert, a, k, j = beste
        if j is None:
            return ende
        # Kurze helle Stuecke zaehlen nur, wenn dahinter der dunkle Schatten des Einstichs folgt
        mitte = cv2.blur(prof, (3, 1))[:, rand:-rand]
        dahinter = slice(k + 1, k + 1 + round(4 * self.px_mm))
        schatten = mitte[i, np.clip(j, 0, mitte.shape[1] - 1)][dahinter].min(initial=0) < -2 * schwelle
        noetig = (1.2 if schatten else 2.5) * self.px_mm
        if wert < noetig * schwelle or k - a + 1 < noetig or s[a] > 6 * self.px_mm:
            return ende
        hell = strich[i, np.clip(j, 0, strich.shape[1] - 1)]
        kern = np.median(hell[a:k + 1])
        while k > a and hell[k] < 0.5 * kern:     # Weichzeichnen verlaengert den Strich
            k -= 1
        neu = ende - v * s[k] + n * (j[k] - halb)
        if runden and s[k] > 3 * self.px_mm:      # Achse nachziehen und weiter: das Barrel lag etwas schief
            v = v - n * (j[k] - j[a]) / max(1, k - a)
            return self._spitze_auf_dunkel(neu, v / np.linalg.norm(v), runden - 1)
        return neu


# ---------------------------------------------------------------- Spiel
@functools.lru_cache(maxsize=None)
def finish(rest, darts, doppel):
    """Kuerzester Weg auf null, None wenn nicht moeglich."""
    alle = [(f"T{z}", 3 * z) for z in range(20, 0, -1)] + [("Bull", 50), ("25", 25)] \
        + [(str(z), z) for z in range(20, 0, -1)]
    dopp = [(f"D{z}", 2 * z) for z in (20, 16, 18, 12, 8, 10, 4, 14, 6, 2, 19, 17, 15, 13, 11, 9, 7, 5, 3, 1)] \
        + [("Bull", 50)]
    for n, p in (dopp if doppel else alle + dopp):
        if p == rest:
            return (n,)
    if darts > 1:
        wege = []
        for n, p in alle:
            if p < rest:
                w = finish(rest - p, darts - 1, doppel)
                if w:
                    if len(w) == 1:
                        return (n,) + w
                    wege.append((n,) + w)
        if wege:
            return min(wege, key=len)
    return None


TRAINING = {"uhr": "Rund um die Uhr", "bob": "Doppel-Training", "punkte": "Highscore"}
HIGHSCORE_AUFNAHMEN = 10
STUFEN = [(1250, "Diamant"), (1150, "Platin"), (1050, "Gold"), (950, "Silber"), (0, "Bronze")]


def stufe(punkte):
    return next(name for ab, name in STUFEN if punkte >= ab)


class Spiel:
    def __init__(self):
        self.legs = []
        self._merker = {}              # Rangliste und Rekorde vor dem laufenden Spiel
        if DATEN.exists():
            try:
                self.legs = json.loads(DATEN.read_text("utf-8"))["legs"]
            except (ValueError, KeyError, TypeError):
                DATEN.replace(DATEN.with_suffix(".defekt.json"))
        if not self.legs:
            self.neu(["Spieler 1", "Spieler 2"], 501, True)

    def speichern(self):
        tmp = DATEN.with_suffix(".tmp")
        tmp.write_text(json.dumps({"legs": self.legs}, ensure_ascii=False), "utf-8")
        tmp.replace(DATEN)

    @property
    def leg(self):
        return self.legs[-1]

    def neu(self, spieler, start, doppel, orte=None, ziel_legs=0, ranked=False, training=None, beginnt=0):
        """orte: je Spieler 0 (Scheibe hier) oder 1 (Scheibe des Freundes).
        ziel_legs: so viele Legs gewinnen das Match, 0 spielt ohne Ende. training: Schluessel aus TRAINING."""
        nr = max((l["spiel"] for l in self.legs), default=0) + 1
        self.legs.append({"spiel": nr, "zeit": dt.datetime.now().isoformat(timespec="seconds"),
                          "spieler": spieler, "start": start, "doppel_aus": doppel,
                          "beginnt": beginnt, "orte": orte or [0] * len(spieler),
                          "ziel_legs": ziel_legs, "ranked": ranked, "training": training, "aufnahmen": []})

    def zu_ende(self):
        """Ist nicht nur das Leg, sondern das ganze Match oder Trainingsspiel vorbei?"""
        l = self.leg
        if l.get("training"):
            return self.rechnen(l)[2] is not None
        return self._match([x for x in self.legs if x["spiel"] == l["spiel"]])[1] is not None

    def naechstes_leg(self):
        """Nach dem letzten Leg beginnt dasselbe Spiel von vorn (Revanche)."""
        l = self.leg
        if self.zu_ende():
            erstes = next(x for x in self.legs if x["spiel"] == l["spiel"])
            self.neu(l["spieler"], l["start"], l["doppel_aus"], l.get("orte"), l.get("ziel_legs", 0),
                     l.get("ranked", False), l.get("training"), (erstes["beginnt"] + 1) % len(l["spieler"]))
            return
        self.legs.append({**l, "zeit": dt.datetime.now().isoformat(timespec="seconds"),
                          "beginnt": (l["beginnt"] + 1) % len(l["spieler"]), "aufnahmen": []})

    @staticmethod
    def rechnen(leg):
        """Spielt das Leg aus der Wurfliste nach - so stimmen auch Korrekturen immer."""
        if leg.get("training"):
            return Spiel._training_rechnen(leg)
        n = len(leg["spieler"])
        rest = [leg["start"]] * n
        zeilen, sieger = [], None
        for a in leg["aufnahmen"]:
            r, bust = rest[a["spieler"]], False
            for d in a["darts"]:
                r -= d["punkte"]
                if r < 0 or (leg["doppel_aus"] and (r == 1 or (r == 0 and d["mult"] != 2))):
                    bust = True
                    break
                if r == 0:
                    sieger = a["spieler"]
                    break
            punkte = 0 if bust else rest[a["spieler"]] - r
            if not bust:
                rest[a["spieler"]] = r
            zeilen.append({"spieler": a["spieler"], "darts": a["darts"], "punkte": punkte,
                           "rest": rest[a["spieler"]], "bust": bust, "zu": a["zu"],
                           "fertig": a["zu"] or bust or sieger is not None or len(a["darts"]) >= 3})
        return rest, zeilen, sieger

    @staticmethod
    def _training_rechnen(leg):
        """Wie rechnen(), aber der "Rest" ist der Stand des Trainings: getroffene Zahlen oder Punkte."""
        art, zeilen, ende = leg["training"], [], None
        wert = 27 if art == "bob" else 0
        for runde, a in enumerate(leg["aufnahmen"]):
            vorher, voll = wert, a["zu"] or len(a["darts"]) >= 3
            if art == "uhr":                       # 1 bis 20, dann Bull; Ring egal
                for d in a["darts"]:
                    if wert <= 20 and d["punkte"] == (wert + 1 if wert < 20 else 25) * d["mult"]:
                        wert += 1
                voll = voll or wert > 20
                ende = 0 if wert > 20 else None
            elif art == "bob":                     # Bob's 27: jede Runde ein Doppel, daneben kostet
                feld = runde + 1 if runde < 20 else 25
                treffer = sum(d["mult"] == 2 and d["punkte"] == 2 * feld for d in a["darts"])
                wert += 2 * feld * (treffer or (-1 if voll else 0))
                ende = 0 if voll and (runde >= 20 or wert <= 0) else None
            else:
                wert += sum(d["punkte"] for d in a["darts"])
                ende = 0 if voll and runde + 1 >= HIGHSCORE_AUFNAHMEN else None
            zeilen.append({"spieler": 0, "darts": a["darts"], "punkte": wert - vorher, "rest": wert,
                           "bust": False, "zu": a["zu"], "fertig": voll})
            if ende is not None:
                break
        return [wert], zeilen, ende

    @staticmethod
    def _match(legs):
        """Gewonnene Legs je Spieler und der Sieger des Matches (oder None)."""
        siege = [0] * len(legs[-1]["spieler"])
        for x in legs:
            s = Spiel.rechnen(x)[2]
            if s is not None:
                siege[s] += 1
        ziel = legs[-1].get("ziel_legs", 0)
        return siege, next((i for i, s in enumerate(siege) if ziel and s >= ziel), None)

    def rangliste(self, vor=None):
        """Wertung (Elo) aus allen beendeten Ranked-Matches, vor: nur Spiele mit kleinerer Nummer."""
        spiele, stand = {}, {}
        for l in self.legs:
            if l.get("ranked") and (vor is None or l["spiel"] < vor):
                spiele.setdefault(l["spiel"], []).append(l)
        for legs in spiele.values():
            sieger = self._match(legs)[1]
            if sieger is None:                     # abgebrochen: zaehlt nicht
                continue
            zwei = [stand.setdefault(n.casefold(), {"punkte": 1000, "siege": 0, "spiele": 0})
                    for n in legs[0]["spieler"]]
            plus = self._elo(zwei[sieger]["punkte"], zwei[1 - sieger]["punkte"])
            for i, z in enumerate(zwei):
                z["name"] = legs[0]["spieler"][i]
                z["punkte"] += plus if i == sieger else -plus
                z["siege"] += i == sieger
                z["spiele"] += 1
        return stand

    @staticmethod
    def _elo(sieger, verlierer):
        return round(32 / (1 + 10 ** ((sieger - verlierer) / 400)))

    def _gemerkt(self, was, rechnen):
        """Fruehere Spiele aendern sich nicht mehr: einmal je Leg rechnen reicht."""
        if self._merker.get("legs") != len(self.legs):
            self._merker = {"legs": len(self.legs)}
        if was not in self._merker:
            self._merker[was] = rechnen()
        return self._merker[was]

    def _ergebnis(self, leg):
        """Zahl, mit der ein beendetes Training verglichen wird, sonst None."""
        rest, zeilen, ende = self.rechnen(leg)
        if ende is None:
            return None
        return self._ausbeute(0, zeilen, ende)[1] if leg["training"] == "uhr" else rest[0]

    def rekord(self, art, name, legs):
        werte = [self._ergebnis(l) for l in legs
                 if l.get("training") == art and l["spieler"][0].casefold() == name.casefold()]
        werte = [w for w in werte if w is not None]
        return (min if art == "uhr" else max)(werte) if werte else None

    def menue(self):
        """Was die Startseite ausser dem Spielstand braucht."""
        namen, letzte = {}, None
        for l in reversed(self.legs):
            hier = [n for n, o in zip(l["spieler"], l.get("orte") or [0] * len(l["spieler"])) if o == 0]
            for n in hier:
                namen.setdefault(n.casefold(), n)
            if not l.get("training") and not letzte:
                letzte = {"spieler": hier, "start": l["start"], "doppel_aus": l["doppel_aus"],
                          "ziel_legs": l.get("ziel_legs", 0)}
        liste = sorted(self.rangliste().values(), key=lambda z: -z["punkte"])
        return {"rangliste": [{**z, "stufe": stufe(z["punkte"])} for z in liste], "namen": list(namen.values())[:20],
                "letzte": letzte, "rekorde": {n: {a: self.rekord(a, n, self.legs) for a in TRAINING}
                                              for n in list(namen.values())[:20]}}

    def _training_stand(self, l, rest, zeilen, ende, offen):
        art, wert, name = l["training"], rest[0], l["spieler"][0]
        punkte, darts = self._ausbeute(0, zeilen, ende)
        uebrig = 0 if ende is not None or (offen and offen["fertig"]) else 3 - len(offen["darts"]) if offen else 3
        runde = max(1, len(zeilen) + (0 if offen or ende is not None else 1))
        rekord = self._gemerkt("rekord", lambda: self.rekord(art, name, self.legs[:-1]))
        ergebnis = self._ergebnis(l)
        t = {"art": art, "titel": TRAINING[art], "rekord": rekord, "ergebnis": ergebnis,
             "neuer_rekord": ergebnis is not None and rekord is not None
             and (ergebnis < rekord if art == "uhr" else ergebnis > rekord)}
        if art == "uhr":
            weg = [str(z) if z <= 20 else "Bull" for z in range(wert + 1, 22)][:uebrig]
            t.update(gross="Ziel", spalte="Darts", wert=darts)
            return t, weg, "Fertig" if wert > 20 else str(wert + 1) if wert < 20 else "Bull"
        if art == "bob":
            weg = [f"D{runde}" if runde <= 20 else "Bull"] * min(uebrig, 1)
            t.update(gross="Punkte", spalte="Runde", wert=f"{runde}/21")
        else:
            weg, davor = [], self._durchgang_davor()
            if davor:
                alt = self.rekord(art, name, self.legs[:-2])
                t["letztes"] = self._ergebnis(davor)
                t["letztes_rekord"] = alt is not None and t["letztes"] > alt
            t.update(gross="Punkte", spalte="Aufnahme", wert=f"{runde}/{HIGHSCORE_AUFNAHMEN}")
        return t, weg, wert

    def fertig(self):
        z = self.rechnen(self.leg)[1]
        return bool(z) and not z[-1]["zu"] and z[-1]["fertig"]

    def _offen(self):
        l = self.leg
        if not l["aufnahmen"] or l["aufnahmen"][-1]["zu"]:
            p = ((l["aufnahmen"][-1]["spieler"] + 1) % len(l["spieler"])
                 if l["aufnahmen"] else l["beginnt"])
            l["aufnahmen"].append({"spieler": p, "darts": [], "zu": False})
        return l["aufnahmen"][-1]

    def wurf(self, d, kamera=False):
        if self.rechnen(self.leg)[2] is not None:
            if kamera or self.leg.get("training") != "punkte":
                return
            self.weiter()
        if self.fertig():
            if kamera:
                return
            self.weiter()
        # kamera: daran bleibt der steckende Dart erkennbar, auch wenn sein Feld korrigiert wird
        self._offen()["darts"].append({**d, "kamera": [d["x"], d["y"]]} if kamera else d)

    def weiter(self):
        if self.rechnen(self.leg)[2] is None:
            self._offen()["zu"] = True
        if self.leg.get("training") == "punkte" and self.zu_ende():
            self.naechstes_leg()       # Highscore beginnt nach zehn Aufnahmen von selbst wieder

    def gezogen(self):
        a = self.leg["aufnahmen"]
        if a and not a[-1]["zu"] and a[-1]["darts"]:
            self.weiter()

    def _durchgang_davor(self):
        """Der vorige Durchgang, solange im neuen noch kein Dart geworfen ist (nur Highscore)."""
        l = self.leg
        if l.get("training") != "punkte" or any(a["darts"] for a in l["aufnahmen"]) or len(self.legs) < 2:
            return None
        v = self.legs[-2]
        gleich = v.get("training") == "punkte" and v["spieler"] == l["spieler"]
        return v if gleich and self._ergebnis(v) is not None else None

    def zurueck(self):
        if self._durchgang_davor():    # letzter Dart war falsch: den vorigen Durchgang wieder oeffnen
            self.legs.pop()
        a = self.leg["aufnahmen"]
        if a and not a[-1]["darts"]:
            a.pop()
        if a:
            a[-1]["zu"] = False
            if a[-1]["darts"]:
                a[-1]["darts"].pop()

    def korrektur(self, i, d):
        a = self.leg["aufnahmen"]
        if a and not a[-1]["zu"] and 0 <= i < len(a[-1]["darts"]):
            alt = a[-1]["darts"][i]
            a[-1]["darts"][i] = {**d, "kamera": alt["kamera"]} if "kamera" in alt else d

    def nummer(self, d):
        """Der wievielte Dart der offenen Aufnahme (ab 0) ist dieser Kamerawurf? None, wenn er dort nicht
        mehr steht, zum Beispiel weil er zurueckgenommen wurde."""
        a = self.leg["aufnahmen"]
        darts = a[-1]["darts"] if a and not a[-1]["zu"] else []
        return next((i for i, e in enumerate(darts) if e.get("kamera") == [d["x"], d["y"]]), None)

    @staticmethod
    def _ausbeute(i, zeilen, sieger):
        """Punkte und Darts eines Spielers in einem Leg. Eine beendete Aufnahme zaehlt drei Darts,
        auch wenn die Kamera einen Fehlwurf nicht gesehen hat; nur der Siegwurf beendet sie frueher."""
        punkte = darts = 0
        for k, z in enumerate(zeilen, 1):
            if z["spieler"] == i:
                punkte += z["punkte"]
                darts += len(z["darts"]) if not z["zu"] or (sieger == i and k == len(zeilen)) else 3
        return punkte, darts

    def stand(self):
        l = self.leg
        rest, zeilen, sieger = self.rechnen(l)
        n = len(l["spieler"])
        offen = zeilen[-1] if zeilen and not zeilen[-1]["zu"] else None
        dran = (offen["spieler"] if offen else
                (zeilen[-1]["spieler"] + 1) % n if zeilen else l["beginnt"])
        im_leg, im_spiel = [(0, 0)] * n, [(0, 0)] * n
        dieses = [x for x in self.legs if x["spiel"] == l["spiel"]]
        siege, match_sieger = self._match(dieses)
        for x in dieses:
            _, xz, s = self.rechnen(x)
            im_leg = [self._ausbeute(i, xz, s) for i in range(n)]          # am Ende: das aktuelle Leg
            im_spiel = [(a + c, b + d) for (a, b), (c, d) in zip(im_spiel, im_leg)]

        def average(punkte, darts):
            return round(punkte / darts * 3, 1) if darts else None
        spieler = [{"name": name, "rest": rest[i], "legs": siege[i],
                    "average": average(*im_spiel[i]), "average_leg": average(*im_leg[i]),
                    "elo": None, "finish": finish(rest[i], 3, l["doppel_aus"])
                    if sieger is None and i != dran and not l.get("training") else None}
                   for i, name in enumerate(l["spieler"])]
        if l.get("ranked"):
            alt = self._gemerkt("rang", lambda: self.rangliste(l["spiel"]))
            elo = [alt.get(p["name"].casefold(), {"punkte": 1000})["punkte"] for p in spieler]
            for i, p in enumerate(spieler):
                plus = 0
                if match_sieger is not None:
                    plus = self._elo(elo[match_sieger], elo[1 - match_sieger]) * (1 if i == match_sieger else -1)
                p["elo"] = {"punkte": elo[i] + plus, "plus": plus, "stufe": stufe(elo[i] + plus)}
        uebrig = 3 - len(offen["darts"]) if offen else 3
        weg = training = None
        if l.get("training"):
            training, weg, spieler[0]["rest"] = self._training_stand(l, rest, zeilen, sieger, offen)
        elif sieger is None and uebrig and not (offen and offen["fertig"]):
            weg = finish(rest[dran], uebrig, l["doppel_aus"])
        spieler[dran]["finish"] = weg
        return {"spieler": spieler, "dran": dran, "sieger": sieger, "offen": offen, "finish": weg,
                "spiel": l["spiel"], "leg_nr": len(dieses), "start": l["start"], "doppel_aus": l["doppel_aus"],
                "ziel_legs": l.get("ziel_legs", 0), "ranked": bool(l.get("ranked")), "training": training,
                "match_sieger": match_sieger, "ende": match_sieger is not None or bool(training and sieger == 0),
                # ohne Leg-Ziel ist das Spiel mit dem gewonnenen Leg vorbei, bis jemand das naechste beginnt
                "weiterspielen": any(a["darts"] for x in dieses for a in x["aufnahmen"])
                and (sieger is None or bool(l.get("ziel_legs")) and match_sieger is None)}

    def als_csv(self):
        out = io.StringIO()
        w = csv.writer(out, delimiter=";", lineterminator="\r\n")
        w.writerow(["Spiel", "Leg-Beginn", "Startpunkte", "Aufnahme", "Spieler",
                    "Dart 1", "Dart 2", "Dart 3", "Punkte", "Rest", "Überworfen"])
        for l in self.legs:
            for i, z in enumerate(self.rechnen(l)[1], 1):
                darts = [d["name"] for d in z["darts"]] + [""] * 3
                name = l["spieler"][z["spieler"]]
                if name[:1] in "=+-@":
                    name = "'" + name
                w.writerow([l["spiel"], l["zeit"], TRAINING.get(l.get("training"), l["start"]), i, name, *darts[:3],
                            z["punkte"], z["rest"], "ja" if z["bust"] else ""])
        return out.getvalue()


# ---------------------------------------------------------------- Webserver
spiel = Spiel()


class Platz:
    """Eine Scheibe mit ihrer Kamera: 0 steht hier, 1 beim Freund."""
    def __init__(self, datei=None):
        self.auge = Erkennung(datei)
        self.jpg, self.zeit = None, 0.0
        self.sagen()

    def sagen(self, text="", darts=(), dauer=0.0, feld=""):
        """Kurze Meldung beim Korrigieren mit dem Finger. Hervorgehoben werden darts (Nummern) und feld (Name)"""
        self.meldung, self.pruefen, self.feld, self.bis = text, list(darts), feld, time.monotonic() + dauer

    def bild_da(self, jpg):
        self.jpg, self.zeit = jpg, time.monotonic()

    def kamera(self):
        an = self.jpg is not None and time.monotonic() - self.zeit < 4
        neu = an and time.monotonic() < self.bis
        return {"an": an, "status": self.auge.status if an else "aus",
                "meldung": self.meldung if neu else "", "pruefen": self.pruefen if neu else [],
                "feld": self.feld if neu else "",
                "text": self.auge.text if an else "Kamera nicht verbunden"}


HIER, FREUND = 0, 1
ORT = web.AppKey("ort", int)
plaetze = [Platz(AUSRICHTUNG), Platz()]
zuhoerer = set()
stand_nr = 0
LAN_IP = "127.0.0.1"
VERSION = ""


def eigene_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))       # sendet nichts, waehlt nur die Netzwerkkarte
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def online_spiel():
    return online.status == "an" and FREUND in spiel.leg.get("orte", [])


def ort_von(spieler):
    """An welcher Scheibe wirft dieser Spieler? Ohne Verbindung immer hier."""
    return spiel.leg["orte"][spieler] if online_spiel() else HIER


def ort_dran():
    return ort_von(spiel.stand()["dran"])


def stand(ort=HIER):
    s = {"version": VERSION, "kamera": plaetze[ort].kamera(), "gegner_kamera": plaetze[1 - ort].kamera()["an"]}
    if ort == HIER:
        s["kamera"]["adresse"] = f"https://{LAN_IP}:{HTTPS_PORT}/#kamera"
        s["online"] = online.stand()
    else:
        s["freund"] = online.freund
        s["wartet"] = not online_spiel()
        if s["wartet"]:                # laufende Spiele hier gehen den Freund nichts an
            return s
    orte = spiel.leg["orte"] if online_spiel() else [HIER] * len(spiel.leg["spieler"])
    return {**spiel.stand(), **s, "orte": orte}


def melden():
    global stand_nr
    stand_nr += 1
    s = json.dumps(stand(), ensure_ascii=False)
    for q in zuhoerer:
        if q.full():
            q.get_nowait()
        q.put_nowait(s)


def mitten_drin():
    """Stecken Darts, bewegt sich gerade etwas oder laeuft eine Online-Runde? Dann kein Neustart."""
    auge = plaetze[HIER].auge
    return online.laeuft() or (plaetze[HIER].kamera()["an"]
                               and (auge.steckt or auge.ziehen or auge.status == "bewegung"))


async def auf_updates_achten(ende):
    while not await asyncio.to_thread(neue_version_da):
        await asyncio.sleep(30)
    print("Neue Version gefunden, starte neu, sobald keine Darts stecken und keine Online-Runde laeuft ...")
    while mitten_drin():
        await asyncio.sleep(1)
    ende.set()


async def takt(app):
    async def lauf():
        alt = None
        while True:
            await asyncio.sleep(1)
            online.aufraeumen()
            neu = [p.kamera() for p in plaetze], online.stand()
            if neu != alt:
                alt = neu
                melden()
    t = asyncio.create_task(lauf())
    yield
    t.cancel()


async def events(req):
    r = web.StreamResponse(headers={"Content-Type": "text/event-stream",
                                    "Cache-Control": "no-cache"})
    await r.prepare(req)
    q = asyncio.Queue(maxsize=5)
    zuhoerer.add(q)
    try:
        await r.write(f"data: {json.dumps(stand(), ensure_ascii=False)}\n\n".encode())
        while True:
            try:
                s = await asyncio.wait_for(q.get(), 10)
                await r.write(f"data: {s}\n\n".encode())
            except asyncio.TimeoutError:
                await r.write(b": ping\n\n")
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        zuhoerer.discard(q)
    return r


def merken(eintrag):
    """Zeile im Erkennungsprotokoll; damit laesst sich spaeter nachvollziehen, was schiefging."""
    try:
        BILDER.mkdir(exist_ok=True)
        with open(BILDER / "protokoll.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"zeit": dt.datetime.now().isoformat(timespec="milliseconds"), **eintrag},
                               ensure_ascii=False) + "\n")
    except OSError:
        pass


def probe_speichern(probe, H):
    vor, nach, ergebnis = probe
    name = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    try:
        BILDER.mkdir(exist_ok=True)
        for teil, img in (("vor", vor), ("nach", nach)):
            (BILDER / f"{name}_{teil}.jpg").write_bytes(cv2.imencode(".jpg", img, [1, 92])[1].tobytes())
        for alt in sorted(BILDER.glob("*.jpg"))[:-400]:      # die letzten 200 Wuerfe reichen
            alt.unlink()
    except OSError:
        return
    merken({"bild": name, "ergebnis": ergebnis, "H": H.tolist()})


def wurf_zaehlt(ort):
    """Darf an dieser Scheibe gerade geworfen werden?"""
    if ort_dran() == ort:
        return True
    dran = spiel.stand()["dran"]
    if spiel.fertig() and ort_von((dran + 1) % len(spiel.leg["spieler"])) == ort:
        spiel.weiter()                 # der andere muss nicht erst seine Darts gezogen haben
        return True
    return False


def mit_finger(ort, art, dart=None, feld=None):
    """Korrigieren mit dem Finger: Ereignisse der Erkennung (siehe Erkennung.bild) auf den Spielstand anwenden"""
    platz = plaetze[ort]
    if art == "abgebrochen" or ort_dran() != ort:
        platz.sagen()
        return
    i = spiel.nummer(dart)
    if i is None:
        platz.sagen("Dieser Dart steht nicht mehr im Spielstand.", dauer=5)
        return
    alt = spiel.leg["aufnahmen"][-1]["darts"][i]["name"]
    if art == "gewaehlt":
        platz.sagen(f"Dart {i + 1} ({alt}) gewählt. Zeig jetzt auf das richtige Feld.", [i], Erkennung.ZEIGEN_ENDE)
    elif art == "ziel":
        platz.sagen(f"Dart {i + 1}: {feld['name']}? Finger ruhig halten.", [i], Erkennung.ZEIGEN_ENDE, feld["name"])
    elif art == "gleich":              # die Hand verdeckt den Dart
        platz.sagen(f"Dart {i + 1} wird {feld['name']}. Hand wegnehmen.", [i], Erkennung.ZEIGEN_ENDE, feld["name"])
    else:
        spiel.korrektur(i, feld)
        if ort == HIER:
            merken({"korrektur": i, "richtig": feld, "wurf": dart, "finger": True})
        platz.sagen(f"Dart {i + 1} bleibt {alt}." if alt == feld["name"]
                    else f"Dart {i + 1} korrigiert: {feld['name']} statt {alt}.", [i], 6, feld["name"])
        platz.auge.ziehen_abwarten(spiel.fertig())


async def api_bild(req):
    ort = req.app[ORT]
    platz = plaetze[ort]
    auge = platz.auge
    jpg = await req.read()
    platz.bild_da(jpg)
    vor = (auge.status, auge.text)
    erg = await asyncio.to_thread(auge.bild, jpg)
    probe, auge.probe = auge.probe, None
    mitspielen = ort == HIER or online_spiel()
    if erg and mitspielen:
        if erg[0] == "wurf":
            if wurf_zaehlt(ort):
                spiel.wurf(erg[1], kamera=True)
                if spiel.fertig():
                    auge.ziehen_abwarten()
        elif erg[0] != "gezogen":
            mit_finger(ort, *erg)
        else:
            platz.sagen()
            if ort_dran() == ort:
                spiel.gezogen()
        spiel.speichern()
    if erg or vor != (auge.status, auge.text):
        melden()
    if probe and ort == HIER:          # erst anzeigen, dann speichern. Bilder vom Freund werden nicht gespeichert
        await asyncio.to_thread(probe_speichern, probe, auge.H)
    antwort = {"status": auge.status, "text": platz.kamera()["meldung"] or auge.text, "name": "", "rest": "", "darts": []}
    if mitspielen:
        s = spiel.stand()
        p = s["spieler"][s["dran"]]
        antwort.update(name=p["name"], rest=p["rest"],
                       darts=[d["name"] for d in s["offen"]["darts"]] if s["offen"] else [])
        if ort_dran() != ort and auge.status == "bereit" and s["sieger"] is None and not spiel.fertig():
            antwort["text"] = f"{p['name']} ist dran. Würfe an dieser Scheibe zählen gerade nicht."
    return web.json_response(antwort)


def suchen(jpg, drehung, punkte):
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return {"gefunden": False}
    h, w = img.shape[:2]
    if punkte:                         # von Hand gesetzt: nur noch auf die Kanten ziehen
        mm = np.float32([polar(a, R_D2) for a in KALIB_WINKEL])
        H = cv2.getPerspectiveTransform(mm, np.float32(punkte) * np.float32([w, h]))
        f = verfeinern(cv2.GaussianBlur(img, (3, 3), 0), H, (4, 3, 2, 2))
        if f is None or f[1] < 0.5:
            return {"gefunden": False}
    else:
        f = scheibe_finden(img, drehung)
        if f is None:
            return {"gefunden": False}
    H = f[0]
    rand = abbilden(H, [polar(a, R_D2) for a in range(0, 360, 10)]) / [w, h]
    return {"gefunden": True, "raster": raster(H, w, h),
            "punkte": (abbilden(H, [polar(a, R_D2) for a in KALIB_WINKEL]) / [w, h]).tolist(),
            "ganz": bool((rand > 0.01).all() and (rand < 0.99).all()),
            "groesse": float(np.ptp(rand * [w, h], axis=0).max() / min(w, h))}


async def api_erkennen(req):
    """Sucht die Scheibe im geschickten Bild, ohne etwas zu veraendern."""
    jpg = await req.read()
    plaetze[req.app[ORT]].bild_da(jpg)
    try:
        drehung = int(req.query.get("drehung", 0))
        p = [float(x) for x in req.query["punkte"].split(",")] if "punkte" in req.query else None
        punkte = [p[i:i + 2] for i in range(0, 8, 2)] if p else None
        return web.json_response(await asyncio.to_thread(suchen, jpg, drehung, punkte))
    except (ValueError, cv2.error, np.linalg.LinAlgError):
        return web.json_response({"gefunden": False})


async def api_kalibrieren(req):
    b = await req.json()
    auge = plaetze[req.app[ORT]].auge
    try:
        pts = [[float(x), float(y)] for x, y in b["punkte"]]
        if len(pts) != 4:
            raise ValueError("Es werden genau vier Punkte gebraucht.")
        w, h = int(b["w"]), int(b["h"])
        if not (0 < w <= 4096 and 0 < h <= 4096):
            raise ValueError("Ungültige Bildgröße.")
        auge.kalibrieren(pts, w, h)
    except (KeyError, TypeError, ValueError, cv2.error) as e:
        return web.json_response({"fehler": str(e)}, status=400)
    melden()
    return web.json_response({"raster": raster(auge.H, *auge.groesse)})


async def api_leer(req):
    plaetze[req.app[ORT]].auge.neu_einlesen()
    return web.json_response({"ok": True})


async def api_spiel(req):
    b = await req.json()
    namen = [str(n).strip()[:24] for n in b.get("spieler", []) if str(n).strip()][:8]
    ranked, training = bool(b.get("ranked")), b.get("training")
    start, doppel, ziel = b.get("start"), bool(b.get("doppel_aus", True)), b.get("ziel_legs", 0)
    if ranked:                         # fuer alle gleich, sonst waere die Wertung nicht vergleichbar
        start, doppel = 501, True
    if training is not None:
        start, ranked, ziel = 0, False, 0
        if training not in TRAINING or len(namen) != 1 or b.get("online"):
            return web.json_response({"fehler": "Beim Training spielt genau eine Person."}, status=400)
    elif not namen or start not in (170, 301, 501, 701):
        return web.json_response({"fehler": "Mindestens ein Name und eine gültige Punktzahl."}, status=400)
    if ziel not in range(0, 8) or (ranked and not ziel):
        return web.json_response({"fehler": "Ungültige Zahl an Legs."}, status=400)
    orte = [HIER] * len(namen)
    if b.get("online"):
        if online.status != "an" or not online.freund:
            return web.json_response({"fehler": "Es ist noch niemand verbunden."}, status=400)
        namen.append(online.freund)
        orte.append(FREUND)
    if ranked and (len(namen) != 2 or namen[0].casefold() == namen[1].casefold()):
        return web.json_response({"fehler": "Ranked braucht zwei verschiedene Namen."}, status=400)
    spiel.neu(namen, start, doppel, orte, ziel, ranked, training)
    for p in plaetze:
        p.auge.ziehen_abwarten()
    spiel.speichern()
    melden()
    return web.json_response({"ok": True})


async def api_menue(req):
    return web.json_response(spiel.menue(), headers={"Cache-Control": "no-store"})


def gast_darf(typ):
    """Der Freund darf nur seine eigenen Wuerfe aendern."""
    if not online_spiel():
        return False
    if typ == "leg":
        return True
    if typ == "zurueck":
        mit_darts = [a for a in spiel.leg["aufnahmen"][-2:] if a["darts"]]
        return bool(mit_darts) and ort_von(mit_darts[-1]["spieler"]) == FREUND
    return ort_dran() == FREUND


async def api_aktion(req):
    b = await req.json()
    typ = b.get("typ")
    if req.app[ORT] == FREUND and not gast_darf(typ):
        return web.json_response({"fehler": "Du bist gerade nicht dran."}, status=403)
    ort = ort_dran()
    if typ in ("wurf", "korrektur"):
        x, y = float(b["x"]), float(b["y"])
        if not (math.isfinite(x) and math.isfinite(y)):
            return web.json_response({"fehler": "Ungültige Position"}, status=400)
        d = werten(x, y)
        if typ == "wurf":
            spiel.wurf(d)
            notiz = {"nachgetragen": d}
        else:
            spiel.korrektur(int(b["i"]), d)
            notiz = {"korrektur": int(b["i"]), "richtig": d}
        if ort == HIER:
            merken(notiz)
        plaetze[ort_dran()].auge.ziehen_abwarten(spiel.fertig())
    elif typ == "weiter":
        spiel.weiter()
        plaetze[ort].auge.ziehen_abwarten()
    elif typ == "zurueck":
        spiel.zurueck()
        plaetze[ort_dran()].auge.ziehen_abwarten(spiel.fertig())
    elif typ == "leg":
        if spiel.stand()["sieger"] is not None:     # sonst zaehlt ein Doppelklick von beiden zweimal
            spiel.naechstes_leg()
            for p in plaetze:
                p.auge.ziehen_abwarten()
    else:
        return web.json_response({"fehler": "Unbekannte Aktion"}, status=400)
    spiel.speichern()
    melden()
    return web.json_response({"ok": True})


async def bild_jpg(req):
    jpg = plaetze[req.app[ORT]].jpg
    if jpg is None:
        return web.Response(status=404)
    return web.Response(body=jpg, content_type="image/jpeg",
                        headers={"Cache-Control": "no-store"})


async def qr_svg(req):
    ziel = f"https://{LAN_IP}:{HTTPS_PORT}/#kamera"
    if req.app[ORT] == FREUND:
        ziel = online.link + "#kamera"
    elif "online" in req.query:
        if not online.link:
            return web.Response(status=404)
        ziel = online.link
    img = qrcode.make(ziel, border=2,
                      image_factory=qrcode.image.svg.SvgPathImage)
    return web.Response(body=img.to_string(), content_type="image/svg+xml", headers={"Cache-Control": "no-store"})


async def export_csv(req):
    return web.Response(body=("\ufeff" + spiel.als_csv()).encode(), content_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="easydarts.csv"'})


# ---------------------------------------------------------------- Online spielen
# Ein kostenloser Tunnel von Cloudflare (ohne Konto) macht einen eigenen kleinen Webserver fuer den
# Freund im Internet erreichbar. Nur dessen Seiten sind dort zu sehen, und nur mit dem geheimen Link.
# Feste Version mit Pruefsumme, damit nie etwas anderes ausgefuehrt wird.
CLOUDFLARED = "https://github.com/cloudflare/cloudflared/releases/download/2026.12.2/cloudflared-"
CLOUDFLARED_SUMME = {
    "windows-amd64.exe": "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264",
    "linux-amd64": "758796d8fdea3c095a6899865e50a7a80b99d12d63a6e0e881ac14dcb1da51c2"}
FREISCHALTUNG = 30 * 60                # so lange darf Cloudflare brauchen, bis der Link gefunden wird
ONLINE_PAUSE = 30 * 60                 # so lange ohne Freund, dann wird die Verbindung beendet


def herunterladen(url):
    """Laedt eine Datei. Windows gibt Python manchmal abgelaufene Zertifikate, deshalb eine eigene Liste."""
    try:
        with urllib.request.urlopen(url, timeout=60, context=ssl.create_default_context(cafile=certifi.where())) as r:
            return r.read()
    except OSError as fehler:          # z.B. Virenscanner mit eigenem Zertifikat: curl prueft wie der Browser
        try:
            return subprocess.run(["curl", "-fsSL", "--max-time", "300", url], stdin=subprocess.DEVNULL,
                                  capture_output=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            raise fehler


def link_bekannt(adresse):
    """Kennt das Internet den neuen Namen schon? Direkt gefragt, denn wer zu frueh ueber den eigenen
    Router fragt, bekommt danach noch eine Weile "gibt es nicht"."""
    try:
        antwort = herunterladen("https://dns.google/resolve?type=A&name=" + adresse.removeprefix("https://"))
        return bool(json.loads(antwort).get("Answer"))
    except (OSError, ValueError):
        return True                    # nicht pruefbar: Link lieber zeigen als ewig warten


def cloudflared():
    """Pfad zum Tunnelprogramm; wird beim ersten Mal geladen (etwa 55 MB)."""
    art = {"Windows": "windows-amd64.exe", "Linux": "linux-amd64"}.get(platform.system())
    if art is None or (art == "linux-amd64" and platform.machine() != "x86_64"):
        raise ValueError("Online spielen geht bisher nur, wenn EasyDarts unter Windows läuft.")
    ordner = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "AutoDart"
    ziel, summe = ordner / f"cloudflared-{art}", CLOUDFLARED_SUMME[art]
    if ziel.exists() and hashlib.sha256(ziel.read_bytes()).hexdigest() == summe:
        return str(ziel)
    daten = herunterladen(CLOUDFLARED + art)
    if hashlib.sha256(daten).hexdigest() != summe:
        raise ValueError("Das Tunnelprogramm wurde beschädigt geladen. Bitte noch einmal versuchen.")
    ordner.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_suffix(".tmp")
    tmp.write_bytes(daten)
    tmp.chmod(0o755)
    tmp.replace(ziel)
    return str(ziel)


def tunnel_befehl(port):
    return [cloudflared(), "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"]


class Online:
    def __init__(self):
        self.aufgabe = None
        self._zuruecksetzen()

    def _zuruecksetzen(self, status="aus", text=""):
        self.status, self.text = status, text
        self.link = self.freund = self.code = ""
        self.kontakt = 0.0             # letztes Lebenszeichen vom Freund

    def laeuft(self):
        return self.status not in ("aus", "fehler")

    def da(self):
        return bool(self.freund) and time.monotonic() - self.kontakt < 30

    def stand(self):
        return {"status": self.status, "text": self.text, "link": self.link,
                "freund": self.freund, "da": self.da()}

    def start(self):
        if self.aufgabe is None or self.aufgabe.done():
            self._zuruecksetzen("laden", "Verbindung wird vorbereitet. Beim ersten Mal dauert das etwas länger ...")
            self.code = secrets.token_urlsafe(16)
            self.kontakt = time.monotonic()
            plaetze[FREUND] = Platz()
            self.aufgabe = asyncio.create_task(self._lauf())
            melden()

    async def stop(self):
        self._zuruecksetzen()          # Link sofort ungueltig, Aufraeumen dauert einen Moment
        melden()
        if self.aufgabe:
            self.aufgabe.cancel()
            await asyncio.gather(self.aufgabe, return_exceptions=True)
            self.aufgabe = None
        plaetze[FREUND] = Platz()

    def aufraeumen(self):
        """Vergessene Verbindung schliessen, damit der Link nicht ewig offen steht."""
        if self.status == "an" and time.monotonic() - self.kontakt > ONLINE_PAUSE:
            self.kontakt = time.monotonic()
            self.beenden = asyncio.create_task(self._schluss())

    async def _schluss(self):
        await self.stop()
        melden()

    async def _lauf(self):
        runner = proc = None
        fehler = "Die Verbindung wurde unterbrochen."
        try:
            runner = web.AppRunner(gast_app_bauen(), access_log=None, shutdown_timeout=1)
            await runner.setup()
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            befehl = await asyncio.to_thread(tunnel_befehl, runner.addresses[0][1])
            proc = await asyncio.create_subprocess_exec(
                *befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            adresse = await asyncio.wait_for(self._adresse(proc.stderr), 60)
            ausgabe = asyncio.create_task(self._leerlesen(proc.stderr))
            if not await self._freigeschaltet(adresse, ausgabe):
                raise ValueError("Cloudflare hat den Link nicht freigeschaltet. Bitte später noch einmal versuchen.")
            if not ausgabe.done():
                self.link = f"{adresse}/f/{self.code}/"
                self.kontakt = time.monotonic()
                self.status, self.text = "an", "Schick deinem Freund den QR-Code oder den Link."
                melden()
            await ausgabe
        except asyncio.TimeoutError:
            fehler = "Der Tunnel antwortet nicht. Bitte später noch einmal versuchen."
        except OSError as e:
            fehler = f"Die Verbindung ließ sich nicht aufbauen. ({e})"
        except ValueError as e:
            fehler = str(e)
        finally:
            if proc and proc.returncode is None:
                proc.terminate()
                await proc.wait()
            if runner:
                await runner.cleanup()
        self._zuruecksetzen("fehler", fehler)
        melden()

    @staticmethod
    async def _leerlesen(ausgabe):
        """Endet erst, wenn sich das Tunnelprogramm beendet."""
        while await ausgabe.readline():
            pass

    async def _freigeschaltet(self, adresse, ausgabe):
        """Wartet, bis der Link gefunden wird. Cloudflare braucht dafuer Sekunden, manchmal viele Minuten."""
        beginn = time.monotonic()
        self.status = "verbinden"
        while not ausgabe.done():
            if await asyncio.to_thread(link_bekannt, adresse):
                return True
            dauer = time.monotonic() - beginn
            if dauer > FREISCHALTUNG:
                return False
            self.text = ("Cloudflare schaltet deinen Link gerade frei. Das kann über 20 Minuten dauern. "
                         "Der QR-Code erscheint hier von selbst, lass EasyDarts so lange offen."
                         + (f" Bisher {dauer / 60:.0f} Min." if dauer >= 60 else ""))
            melden()
            await asyncio.wait({ausgabe}, timeout=10)
        return True

    @staticmethod
    async def _adresse(ausgabe):
        adresse = None
        while True:
            zeile = (await ausgabe.readline()).decode("utf-8", "replace")
            if not zeile:
                raise ValueError("Der Tunnel ließ sich nicht starten. Bitte später noch einmal versuchen.")
            m = re.search(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", zeile)
            adresse = m.group() if m else adresse
            if adresse and "Registered tunnel connection" in zeile:
                return adresse


online = Online()


async def api_online(req):
    if (await req.json()).get("an"):
        online.start()
    else:
        await online.stop()
        melden()
    return web.json_response({"ok": True})


async def api_beitreten(req):
    name = str((await req.json()).get("name", "")).strip()[:24]
    if not name:
        return web.json_response({"fehler": "Bitte einen Namen eingeben."}, status=400)
    online.freund = name
    melden()
    return web.json_response({"ok": True})


async def gast_stand(req):
    """Antwortet, sobald sich etwas aendert, spaetestens nach 15 Sekunden."""
    if req.query.get("nr") == str(stand_nr):
        q = asyncio.Queue(maxsize=5)
        zuhoerer.add(q)
        try:
            await asyncio.wait_for(q.get(), 15)
        except asyncio.TimeoutError:
            pass
        finally:
            zuhoerer.discard(q)
    return web.json_response({**stand(FREUND), "nr": stand_nr})


@web.middleware
async def nur_mit_code(req, handler):
    code = req.match_info.get("code", "")
    if not online.code or not hmac.compare_digest(code.encode(), online.code.encode()):
        raise web.HTTPNotFound()
    if req.method == "POST" or req.path.endswith("/stand"):    # nicht bei Linkvorschauen in Chats
        online.kontakt = time.monotonic()
    r = await handler(req)
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["X-Robots-Tag"] = "noindex"
    return r


def gast_app_bauen():
    """Eigener Webserver fuer den Freund: Spielstand, seine Kamera, seine Wuerfe - sonst nichts."""
    app = web.Application(client_max_size=4 * 1024 * 1024, middlewares=[nur_mit_code])
    app[ORT] = FREUND
    f = "/f/{code}"
    app.add_routes([
        web.get(f + "/", seite(LIVE.replace("const GAST=false", "const GAST=true"))),
        web.get(f + "/kamera", seite(KAMERA)), web.get(f + "/stand", gast_stand),
        web.get(f + "/bild.jpg", bild_jpg), web.get(f + "/qr.svg", qr_svg),
        web.post(f + "/api/beitreten", api_beitreten), web.post(f + "/api/aktion", api_aktion),
        web.post(f + "/api/bild", api_bild), web.post(f + "/api/erkennen", api_erkennen),
        web.post(f + "/api/kalibrieren", api_kalibrieren), web.post(f + "/api/leer", api_leer)])
    return app


def zertifikat():
    """Selbst ausgestelltes Zertifikat: Handys geben die Kamera nur ueber https frei."""
    crt, key = ORDNER / "autodart_cert.pem", ORDNER / "autodart_key.pem"
    ip = ipaddress.ip_address(LAN_IP)
    if crt.exists() and key.exists():
        try:
            c = x509.load_pem_x509_certificate(crt.read_bytes())
            san = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            jetzt = dt.datetime.now(dt.timezone.utc)
            if ip in san.get_values_for_type(x509.IPAddress) and c.not_valid_after_utc > jetzt:
                return crt, key
        except (ValueError, x509.ExtensionNotFound):
            pass
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AutoDart lokal")])
    jetzt = dt.datetime.now(dt.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
         .serial_number(x509.random_serial_number())
         .not_valid_before(jetzt - dt.timedelta(days=1)).not_valid_after(jetzt + dt.timedelta(days=365))
         .add_extension(x509.SubjectAlternativeName(
             [x509.DNSName("localhost"), x509.IPAddress(ip)]), False)
         .sign(k, hashes.SHA256()))
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM,
                                    serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    crt.write_bytes(c.public_bytes(serialization.Encoding.PEM))
    return crt, key


# ---------------------------------------------------------------- Seiten
STIL = """
:root{--grund:#0b0d16;--flaeche:#1a1d2b;--linie:#343a52;--hell:#f3f5fb;--matt:#a7aec4;
--tinte:#10142b;--cyan:#7fe0ee;--pink:#d63ad0;--platte:linear-gradient(180deg,#fff,#d3daea)}
*{box-sizing:border-box}
body{margin:0;background:var(--grund);color:var(--hell);font:16px/1.45 "Segoe UI",system-ui,sans-serif}
button,input,select{font:inherit;color:inherit;background:var(--flaeche);border:1px solid var(--linie);
border-radius:6px;padding:10px 14px;min-height:44px}
button{cursor:pointer}button:hover{border-color:var(--hell)}
button.haupt{background:var(--hell);color:var(--tinte);border-color:var(--hell);font-weight:600}
button:disabled{opacity:.4;cursor:default}
:focus-visible{outline:3px solid var(--hell);outline-offset:2px}
.zahl{font-variant-numeric:tabular-nums}
"""

LIVE = """<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>EasyDarts</title><style>""" + STIL + """
#match{max-width:1320px;margin:auto;padding:16px;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,460px);gap:24px}
header{max-width:1320px;margin:auto;padding:14px 16px 0;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
h1{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}h2{font-size:16px;margin:24px 0 8px}
#kstat{color:var(--matt);margin-right:auto}#kstat.an{color:var(--hell)}
#tafel{grid-column:1/-1;overflow:clip;--sp:minmax(0,1fr) clamp(96px,14vw,190px) clamp(54px,8vw,110px) clamp(104px,17vw,230px)}
.tk,.tz{display:grid;grid-template-columns:var(--sp);align-items:center}
.tk,.tf{font-size:clamp(15px,1.9vw,24px);padding:10px 0}
.tk{border-radius:8px 8px 0 0;text-align:center;background:linear-gradient(115deg,#0000 52%,#7a2fb8b0 58%,#2b5fd0b0 68%,#0000 74%,#c13bc060 84%,#0000 92%),linear-gradient(180deg,#2a2d40,#171926)}
.tk>:first-child{text-align:left;padding-left:26px}
.tz{position:relative;background:linear-gradient(180deg,#1d2030,#12141f);text-align:center;font-size:clamp(24px,3.6vw,50px);line-height:1.1}
.tz>*{min-width:0}
.tn{align-self:stretch;display:flex;flex-direction:column;justify-content:center;background:var(--platte);color:var(--tinte);text-align:left;padding:10px 12px 10px 26px;min-height:clamp(76px,9.5vw,128px)}
.tz+.tz .tn{border-top:1px solid #8d96b3}.tz+.tz>:not(.tn):not(.tw){border-top:1px solid #343a52}
.tz>:not(.tn):not(.tw){align-self:stretch;display:grid;place-content:center}
.tn b{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tz small{display:block;font-size:clamp(13px,1.3vw,16px);line-height:1.35;color:var(--matt)}.tn small{color:#48506e}
.tr small{font-weight:400}.tr{color:var(--cyan);font-size:clamp(46px,7.6vw,104px);font-weight:700;line-height:1}
.tz.dran .tn::before{content:"";position:absolute;left:0;top:50%;margin-top:-13px;border:13px solid transparent;border-left-color:var(--pink);border-right:0}
.tf{display:flex;gap:16px;align-items:center;justify-content:space-between;padding:10px 14px 10px 26px;border-radius:0 0 8px 8px;background:linear-gradient(180deg,#2a2d40,#171926)}
.marke{font-weight:700;white-space:nowrap}.marke i{font-style:normal;background:var(--hell);color:var(--tinte);padding:0 6px;margin-left:4px}
#tafel.viele .tn{min-height:62px;padding-block:5px}#tafel.viele .tz{font-size:clamp(20px,2.4vw,32px)}#tafel.viele .tr{font-size:clamp(32px,4vw,54px)}
@media(max-width:700px){#tafel{--sp:minmax(0,1fr) 78px 50px 92px}.tn,.tk>:first-child,.tf{padding-left:18px}}
@keyframes wurf{0%{transform:scale(2.4);opacity:0;color:var(--cyan)}45%{transform:scale(.9);opacity:1;color:var(--cyan)}65%{transform:scale(1.08)}100%{transform:none}}
#aufnahme .neu{display:block;animation:wurf .35s ease-out both}
@media(prefers-reduced-motion:reduce){#aufnahme .neu,.tw,#zielfeld{animation:none!important}#tafel{transition:none!important}}
#aufnahme{display:grid;grid-template-columns:repeat(3,1fr) 1.1fr;gap:10px;margin-bottom:14px}
#aufnahme>*{font-size:clamp(26px,4vw,46px);min-height:84px;padding:6px;text-align:center;display:grid;place-items:center;border-radius:6px;font-weight:600}
#aufnahme>:last-child{background:var(--platte);color:var(--tinte)}
#aufnahme button.wahl{border-color:var(--pink);border-width:3px}
.knoepfe{display:flex;gap:10px;flex-wrap:wrap}
#board{width:100%;display:block;cursor:crosshair;touch-action:manipulation}
#cam{width:100%;border-radius:10px;display:block;background:#000}
table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:9px 8px;border-bottom:1px solid var(--linie)}
th{color:var(--matt);font-weight:400}td.r,th.r{text-align:right}
#board.weg{display:none}#kamerabox h2:first-child{margin-top:24px}#empfang{max-width:480px;margin:24px auto 0;padding:0 16px}#empfang label{display:block;margin-bottom:14px}#empfang input{width:100%;margin-top:4px}
#oqr{width:min(260px,100%);background:#fff;border-radius:8px;display:block;margin:0 auto 12px}a{color:var(--hell)}
/* Kameraseite im selben Fenster: gross zum Einrichten, danach unsichtbar. Ganz ausblenden wuerde das Kamerabild anhalten */
#hier{position:fixed;inset:0;z-index:8;display:flex;flex-direction:column;background:var(--grund)}
#hier>div{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:10px 12px}#hier h2{margin:0 auto 0 0}#hier iframe{flex:1;width:100%;border:0}
#hier.still{inset:auto auto 0 0;width:320px;height:240px;opacity:0;pointer-events:none;z-index:-1}
#kknoepfe{margin-top:12px}#hierkamera{margin-bottom:6px}
#koppeln{display:flex;gap:16px;align-items:center;background:var(--flaeche);border-radius:10px;padding:14px}
#koppeln img{width:132px;background:#fff;border-radius:6px;flex:none}#koppeln p{margin:0 0 6px;overflow-wrap:anywhere}
[hidden]{display:none!important}
@media(max-width:900px){#match{grid-template-columns:minmax(0,1fr)}}
/* Checkout: Glasscheibe, die hinter dem Namensfeld hervorfaehrt */
.tn{position:relative;z-index:1}
.tw{position:absolute;right:calc(100% + 8px);top:9px;bottom:9px;display:flex;align-items:center;gap:.55em;padding:0 .75em;border-radius:18px;white-space:nowrap;font-size:clamp(19px,2.2vw,30px);font-weight:700;color:#c3c9da;
border:1px solid #ffffff2e;background:linear-gradient(140deg,#ffffff2b,#ffffff0d 45%,#ffffff1a);box-shadow:inset 0 1.5px 1px #ffffff59,inset 0 -1px 1px #ffffff1f,inset 0 -12px 20px #ffffff0a}
.tz.dran .tw{color:#fff;border-color:#ffffff73;background:linear-gradient(140deg,#ffffff4d,#ffffff1a 45%,#ffffff30);box-shadow:inset 0 1.5px 1px #ffffffa6,inset 0 -1px 1px #ffffff40,inset 0 -12px 20px #ffffff14}
.tz.dran .tw.x01 span:last-child{color:var(--cyan)}.tw.neu{animation:heraus .6s cubic-bezier(.2,.9,.25,1) both}
@keyframes heraus{from{transform:translateX(calc(100% + 16px))}}
#tafel{transition:padding-left .45s cubic-bezier(.2,.9,.25,1)}#tafel.weg{padding-left:clamp(178px,20.5vw,272px)}#tafel.viele .tw{font-size:clamp(17px,1.8vw,24px);top:5px;bottom:5px;border-radius:14px}
@media(max-width:700px){#tafel.weg{padding-left:0}.tw{position:static;grid-column:1/-1;justify-content:flex-start;margin:8px;padding:8px 16px;min-height:0!important}.tz .tn{z-index:1}@keyframes heraus{from{transform:translateX(100%)}}}
.glas{position:relative;overflow:hidden;border:1px solid #ffffff4d;background:linear-gradient(140deg,#ffffff52,#ffffff14 38%,#ffffff0a 62%,#ffffff33);box-shadow:inset 0 1.5px 1px #ffffffb3,inset 0 -1px 1px #ffffff40,inset 0 -14px 24px #ffffff14}
#zielfeld{fill:#7fe0eeb3;stroke:var(--cyan);stroke-width:2.5;pointer-events:none;animation:blinken 1.6s ease-in-out infinite alternate}@keyframes blinken{to{opacity:.35}}
/* Startseite */
.knopf{display:inline-flex;align-items:center;text-decoration:none;color:var(--hell);background:var(--flaeche);border:1px solid var(--linie);border-radius:6px;padding:10px 14px;min-height:44px}.knopf:hover{border-color:var(--hell)}
#start{position:relative;max-width:1320px;margin:auto;padding:10px 16px 40px}
#deko{position:fixed;z-index:-1;width:min(900px,120vw);right:max(-260px,-22vw);top:50%;transform:translateY(-50%) rotate(-9deg);overflow:visible;pointer-events:none}#deko .brettbild{opacity:.55}
#fest{position:fixed;inset:0;width:100%;height:100%;z-index:-1;pointer-events:none}
#logo{font-size:clamp(46px,8vw,104px);line-height:1;margin:clamp(8px,4vh,48px) 0 clamp(18px,4vh,40px);letter-spacing:-.02em}#logo i{padding:0 .14em .04em;margin-left:.06em}
#modi{display:grid;max-width:1080px;border-radius:8px;overflow:hidden}
.modus{position:relative;display:grid;grid-template-columns:minmax(0,1fr) clamp(118px,27vw,300px);color:inherit;text-decoration:none}
.modus+.modus{border-top:1px solid #8d96b3}
.modus>span{padding:14px 18px 14px 30px;min-height:clamp(84px,12vh,118px);display:flex;flex-direction:column;justify-content:center;background:var(--platte);color:var(--tinte)}
.modus b{font-size:clamp(23px,3.3vw,40px);font-weight:600;line-height:1.15}.modus small{font-size:clamp(14px,1.4vw,17px);color:#48506e}
.modus>span:last-child{background:#141726b8;-webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px);color:var(--cyan);font-size:clamp(15px,1.7vw,21px);padding:12px 16px;text-align:center;align-items:center}
.modus::before{content:"";position:absolute;left:0;top:50%;margin-top:-13px;border:13px solid transparent;border-left-color:var(--pink);border-right:0;transform:translateX(-14px);transition:transform .16s}
.modus:hover::before,.modus:focus-visible::before{transform:none}.modus:focus-visible{outline-offset:-4px;outline-color:var(--pink)}.modus:hover>span:first-child{background:#fff}
#fortsetzen{display:flex;width:fit-content;max-width:100%;margin-bottom:14px;border-radius:22px;padding:8px 18px;gap:10px;background-color:#3b2b86;font-size:16px}#fortsetzen span{color:#e4e8f6}
#startkamera{max-width:560px;margin-top:22px}.leise{margin:22px 8px 0 0;background:#0b0d16b3;color:var(--matt);font-size:15px}
#einrichten{max-width:1080px;margin-top:14px}#einrichten .tk{display:flex;gap:18px;align-items:center;padding:8px 14px;text-align:left}#einrichten .tk .knopf{padding:8px 14px;font-size:16px}#einrichten h2{margin:0;font-size:clamp(22px,3vw,34px);font-weight:600;padding:0}#einrichten h2:focus{outline:0}
.brett{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,400px);gap:32px;padding:26px;background:#141726;border-radius:0 0 8px 8px}
.brett h3{margin:0 0 12px;font-size:18px}fieldset{border:0;padding:0;margin:0 0 22px;min-width:0}legend,.brett label.f{padding:0;margin-bottom:8px;color:var(--matt)}
.namen{display:flex;gap:8px;margin-bottom:8px}.namen input{flex:1;min-width:0;font-size:19px}
.reihe{display:flex;flex-wrap:wrap;gap:8px}.reihe label,.spiele label{position:relative;cursor:pointer}.reihe input,.spiele input{position:absolute;inset:0;opacity:0;min-height:0;cursor:pointer}
.reihe span{display:grid;place-items:center;min-width:64px;min-height:46px;padding:6px 14px;border:1px solid var(--linie);border-radius:6px;background:var(--flaeche)}
.spiele label{display:block;margin-bottom:8px}.spiele span{display:block;border:1px solid var(--linie);border-radius:6px;background:var(--flaeche);padding:12px 16px}.spiele b{display:block;font-size:20px}.spiele small{font-size:15px;color:var(--matt)}
input:checked+span{background:var(--platte);color:var(--tinte);border-color:#fff}input:checked+span small{color:#48506e}input:focus-visible+span{outline:3px solid var(--cyan);outline-offset:2px}.reihe label:hover span,.spiele label:hover span{border-color:var(--hell)}
.haken{display:flex;gap:10px;align-items:center;min-height:44px;cursor:pointer}.haken input{min-height:0;width:22px;height:22px;accent-color:var(--cyan)}
#fehler{color:#ff9d9d;margin:0 0 12px}#los{font-size:20px;padding:12px 28px}#olink{width:100%;margin:4px 0 12px}
@media(max-width:800px){.brett{grid-template-columns:minmax(0,1fr);padding:18px}#deko .brettbild{opacity:.3}}
</style></head><body>
<header><h1>EasyDarts</h1><span id="kstat" role="status"></span>
<a class="knopf" id="zumenue" href="#">Menü</a></header>
<section id="empfang" hidden><h2>Einladung zum Darts</h2>
<form id="beitritt"><p>Wirf an deiner eigenen Scheibe. Beide sehen denselben Spielstand.</p>
<label>Dein Name<input id="gastname" maxlength="24" autocomplete="nickname" required></label><button class="haupt">Mitspielen</button></form>
<p id="warten" role="status" hidden></p></section>
<main id="start" hidden><svg id="deko" viewBox="-205 -205 410 410" aria-hidden="true"></svg><canvas id="fest" aria-hidden="true"></canvas>
<div id="menue"><p id="logo" class="marke" aria-hidden="true">easy<i>darts</i></p>
<a id="fortsetzen" class="knopf glas" href="#spiel" hidden><b>Weiterspielen</b><span aria-hidden="true">|</span><span id="fmodus"></span></a>
<nav id="modi" aria-label="Spielmodus wählen">
<a class="modus" href="#online" id="monline"><span><b>Online Modus</b><small>Gegen einen Freund, jeder an seiner eigenen Scheibe</small></span><span id="ostand"></span></a>
<a class="modus" href="#offline"><span><b>Offline Modus</b><small>Alle werfen auf diese Scheibe</small></span><span>1 bis 8 Spieler</span></a>
<a class="modus" href="#training"><span><b>Trainingsgames</b><small>Allein üben und den eigenen Rekord schlagen</small></span><span>3 Spiele</span></a>
<a class="modus" href="#ranked"><span><b>Ranked Mode</b><small>501 Doppel aus, jedes Match zählt für die Rangliste</small></span><span id="rstand"></span></a></nav>
<div id="startkamera"></div><button class="leise" id="pause"></button><button class="leise" id="ton" aria-pressed="false">Jubel mit Ton</button></div>
<div id="einrichten" hidden><div class="tk"><a class="knopf" href="#">Zurück</a><h2 id="etitel" tabindex="-1"></h2></div>
<div class="brett"><form id="form"><fieldset id="fspiele" class="spiele"><legend>Trainingsspiel</legend><div></div></fieldset>
<fieldset><legend id="nlegende">Spieler</legend><div id="namen"></div><button type="button" id="plus">Spieler hinzufügen</button>
<label class="haken" id="fzeile" hidden><input type="checkbox" id="mitfreund"> <span id="ofreund"></span></label></fieldset>
<fieldset id="fpunkte"><legend>Punkte</legend><div class="reihe"></div></fieldset>
<fieldset id="flegs"><legend>Legs zum Sieg</legend><div class="reihe"></div></fieldset>
<label class="haken" id="fdopp" style="margin-bottom:18px"><input type="checkbox" id="dopp" checked> Mit Doppel beenden</label>
<p id="fehler" role="alert" hidden></p><button class="haupt" id="los">Spiel starten</button><datalist id="bekannt"></datalist></form>
<aside><div id="einladen"><h3>Dein Freund</h3><p id="otext" role="status"></p>
<div id="einladung"><img id="oqr" alt="QR-Code zum Mitspielen"><p>Dein Freund scannt den Code oder öffnet den Link. Er braucht nur ein Handy und seine eigene Scheibe.</p>
<label>Link<input id="olink" readonly></label></div>
<div class="knoepfe"><button id="okopie">Link kopieren</button><button class="haupt" id="onochmal"></button><button id="oende">Verbindung beenden</button></div></div>
<div id="tabelle"><h3 id="ttitel"></h3><table class="zahl"><thead><tr id="tkopf"></tr></thead><tbody id="tzeilen"></tbody></table><p id="tleer"></p></div></aside></div></div></main>
<main id="match" hidden><section id="tafel" class="zahl" aria-label="Spielstand">
<div class="tk"><span id="runde"></span><span id="s1"></span><span id="s2"></span><span id="s3"></span></div>
<div id="spieler"></div>
<div class="tf"><span id="hinweis" aria-live="polite"></span><span class="marke" aria-hidden="true">easy<i>darts</i></span></div>
</section><section id="spielfeld">
<div id="aufnahme" class="zahl"></div>
<div class="knoepfe"><button class="haupt" id="weiter">Nächster Spieler</button>
<button id="leg" class="haupt" hidden>Nächstes Leg</button>
<button id="null">Fehlwurf</button><button id="zurueck">Letzten Dart zurücknehmen</button><a class="knopf" id="fertigmenue" href="#" hidden>Zum Menü</a></div>
</section><section>
<svg id="board" viewBox="-205 -205 410 410" role="img" aria-label="Dartscheibe, antippen um einen Wurf einzutragen"></svg>
<div id="matchkamera"><div id="kamerabox"><h2>Kamera</h2>
<div id="koppeln"><img src="qr.svg" alt="QR-Code für die Kameraseite"><div><p id="scan">Mit dem Handy scannen (gleiches WLAN).</p>
<button id="hierkamera" class="haupt" hidden>Kamera dieses Geräts einrichten</button>
<p id="warnung" style="color:var(--matt)">Die Zertifikatswarnung ist normal: „Erweitert“ und dann trotzdem öffnen.</p></div></div>
<img id="cam" alt="Livebild der Kamera" hidden>
<div id="kknoepfe" class="knoepfe" hidden><button id="keinst">Kamera einstellen</button><button id="kaus">Kamera ausschalten</button></div></div></div>
</section></main>
<script>
const $=i=>document.getElementById(i),Z=[20,1,18,4,13,6,10,15,2,17,3,19,7,16,8,11,14,9,12,5];
const GAST=false;
/* Handy, das den QR-Code gescannt hat: erst Kamera einrichten, dann ist es Kamera und Fernbedienung zugleich */
const SCAN=location.hash=='#kamera',FERN=(()=>{try{if(SCAN)sessionStorage.easydartsFern=1;return SCAN||!!sessionStorage.easydartsFern}catch(e){return SCAN}})();
if(SCAN)history.replaceState(null,'',location.pathname+location.search);
const PC=matchMedia('(hover:hover) and (pointer:fine)').matches;
let S=null,wahl=null;
const RUHIG=matchMedia('(prefers-reduced-motion:reduce)');
const api=(p,b)=>fetch('api/'+p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});
const el=(t,txt,c)=>{const e=document.createElement(t);if(txt!=null)e.textContent=txt;if(c)e.className=c;return e};
const pol=(g,r)=>{const w=g*Math.PI/180;return[(r*Math.sin(w)).toFixed(2),(-r*Math.cos(w)).toFixed(2)]};
const seg=(i,a,b,f)=>{const g=i*18-9,h=g+18;return `<path d="M${pol(g,a)}A${a} ${a} 0 0 1 ${pol(h,a)}L${pol(h,b)}A${b} ${b} 0 0 0 ${pol(g,b)}Z" fill="${f}" stroke="#8d8f88" stroke-width=".7"/>`};
let b='<circle r="203" fill="#07080e"/>';
Z.forEach((z,i)=>{const d=i%2==0,g=d?'#15171d':'#ecdfc0',f=d?'#cf3a32':'#23834f';
b+=seg(i,15.9,99,g)+seg(i,99,107,f)+seg(i,107,162,g)+seg(i,162,170,f);
const[x,y]=pol(i*18,186);b+=`<text x="${x}" y="${y}" fill="#f3f5fb" font-size="20" font-weight="600" text-anchor="middle" dominant-baseline="central">${z}</text>`});
b+='<circle r="15.9" fill="#23834f" stroke="#8d8f88" stroke-width=".7"/><circle r="6.35" fill="#cf3a32" stroke="#8d8f88" stroke-width=".7"/>';
$('deko').innerHTML=`<g class="brettbild">${b}</g><g id="dekopfeile"></g>`;$('board').innerHTML=b+'<g id="zielfeld"></g><g id="treffer"></g>';
const darf=()=>!GAST||S&&!S.wartet&&S.orte[S.dran]==1;
$('board').onclick=e=>{if(!darf())return;const p=new DOMPoint(e.clientX,e.clientY).matrixTransform($('board').getScreenCTM().inverse());
 if(wahl!=null){api('aktion',{typ:'korrektur',i:wahl,x:p.x,y:p.y});wahl=null}else api('aktion',{typ:'wurf',x:p.x,y:p.y})};
$('null').onclick=()=>{api('aktion',wahl!=null?{typ:'korrektur',i:wahl,x:0,y:200}:{typ:'wurf',x:0,y:200});wahl=null};
for(const t of['weiter','zurueck','leg'])$(t).onclick=()=>{wahl=null;api('aktion',{typ:t})};
const verbunden=()=>!GAST&&S.online.status=='an'&&S.online.freund;
/* Startseite: Die Adresse (#online, #spiel ...) sagt, was zu sehen ist. So geht auch die Zurueck-Taste */
const SPIELE={uhr:['Rund um die Uhr','Triff 1 bis 20 der Reihe nach, dann das Bull. Je weniger Darts, desto besser.'],
 bob:['Doppel-Training',"Bob's 27: jede Runde drei Darts auf das nächste Doppel. Treffer geben Punkte, drei Fehlwürfe kosten welche."],
 punkte:['Highscore','Zehn Aufnahmen, so viele Punkte wie möglich.']};
const TITEL={online:'Online Modus',offline:'Offline Modus',training:'Trainingsgames',ranked:'Ranked Mode'};
let ansicht='',M=null;
const wahlfeld=(id,name,werte,an)=>$(id).querySelector('div').replaceChildren(...werte.map(([w,...t])=>{const l=el('label'),i=el('input'),x=el('span');
 i.type='radio';i.name=name;i.value=w;i.checked=w==an;if(t[1])x.append(el('b',t[0]),el('small',t[1]));else x.textContent=t[0];l.append(i,x);return l}));
const gewaehlt=n=>$('form').elements[n]&&$('form').elements[n].value;
const mitFreund=()=>ansicht=='online'||ansicht=='ranked'&&!!verbunden()&&$('mitfreund').checked;
const plaetzeFrei=()=>({online:7,offline:8,training:1,ranked:mitFreund()?1:2})[ansicht];
function namenZeigen(werte,neu){const max=plaetzeFrei(),min=ansicht=='ranked'?max:1;werte=werte.slice(0,max);while(werte.length<min)werte.push('');
 $('namen').replaceChildren(...werte.map((w,i)=>{const d=el('div',null,'namen'),e=el('input');e.value=w;e.maxLength=24;e.required=true;e.setAttribute('list','bekannt');e.autocomplete='off';e.setAttribute('aria-label',`Name Spieler ${i+1}`);d.append(e);
  if(werte.length>min){const x=el('button','Entfernen');x.type='button';x.onclick=()=>namenZeigen(namen().filter((_,k)=>k!=i));d.append(x)}return d}));
 $('plus').hidden=werte.length>=max;if(neu)$('namen').lastChild.firstChild.focus()}
const namen=()=>[...$('namen').querySelectorAll('input')].map(e=>e.value.trim());
$('plus').onclick=()=>namenZeigen([...namen(),''],true);
$('mitfreund').onchange=()=>namenZeigen(namen());
async function ansichtZeigen(){const neu=GAST?'spiel':location.hash.slice(1);ansicht=neu=='spiel'||TITEL[neu]?neu:'';
 const m=ansicht=='spiel';if(!GAST){$('match').hidden=!m;$('start').hidden=m;$('zumenue').hidden=!m}
 $('menue').hidden=ansicht!='';$('einrichten').hidden=!TITEL[ansicht];$(m?'matchkamera':'startkamera').append($('kamerabox'));scrollTo(0,0);if(!GAST)kulisse(ansicht=='');
 if(m||GAST)return;
 try{M=await(await fetch('api/menue')).json()}catch(e){return}
 const erster=M.rangliste[0];$('rstand').textContent=erster?`Platz 1: ${erster.name}, ${erster.punkte}`:'Noch kein Match';
 if(TITEL[ansicht]&&S)formular()}
function formular(){const a=ansicht,l=M.letzte||{spieler:[],start:501,doppel_aus:true,ziel_legs:0};
 $('etitel').textContent=TITEL[a];$('etitel').focus({preventScroll:true});$('fehler').hidden=true;
 $('bekannt').replaceChildren(...M.namen.map(n=>{const o=el('option');o.value=n;return o}));
 $('fspiele').hidden=a!='training';$('fpunkte').hidden=$('fdopp').hidden=a=='training'||a=='ranked';$('flegs').hidden=a=='training';
 $('nlegende').textContent=a=='training'?'Dein Name':a=='online'?'Spieler an dieser Scheibe':'Spieler';$('mitfreund').checked=true;
 wahlfeld('fspiele','training',Object.entries(SPIELE).map(([k,v])=>[k,...v]),'uhr');wahlfeld('fpunkte','start',[170,301,501,701].map(p=>[p,p]),l.start||501);
 const legs=(a=='ranked'?[]:[[0,'Ohne Ende']]).concat([1,2,3,5].map(n=>[n,n]));wahlfeld('flegs','legs',legs,a!='ranked'?l.ziel_legs:l.ziel_legs||3);$('dopp').checked=l.doppel_aus;
 $('fspiele').onchange=$('namen').onchange=tabelle;onlineZeigen();
 namenZeigen(a=='offline'?[...l.spieler]:l.spieler.slice(0,a=='ranked'?2:1));tabelle()}
/* Rechts neben dem Formular: Rangliste oder eigene Rekorde */
function tabelle(){const r=ansicht=='ranked',t=ansicht=='training';$('tabelle').hidden=!r&&!t;if(!r&&!t)return;
 const zeile=(z,k='td')=>z.map((x,i)=>el(k,x,i?'r':'')),tr=z=>{const e=el('tr');e.append(...zeile(z));return e};
 if(r){$('ttitel').textContent='Rangliste';$('tkopf').replaceChildren(...zeile(['Spieler','Stufe','Siege','Wertung'],'th'));
  $('tzeilen').replaceChildren(...M.rangliste.map((z,i)=>tr([`${i+1}. ${z.name}`,z.stufe,`${z.siege} von ${z.spiele}`,z.punkte])))}
 else{const n=(namen()[0]||'').toLowerCase(),k=Object.keys(M.rekorde).find(x=>x.toLowerCase()==n),w=k?M.rekorde[k]:{};
  $('ttitel').textContent=k?`Rekorde von ${k}`:'Rekorde';$('tkopf').replaceChildren(...zeile(['Spiel','Rekord'],'th'));
  $('tzeilen').replaceChildren(...Object.keys(SPIELE).map(a=>tr([SPIELE[a][0],w[a]==null?'–':w[a]+(a=='uhr'?' Darts':'')])))}
 $('tabelle').querySelector('table').hidden=r&&!M.rangliste.length;$('tleer').hidden=!r;
 $('tleer').textContent=M.rangliste.length?'Alle starten mit 1000. Gewertet wird, wer das ganze Match gewinnt.':'Noch kein Match gespielt. Alle starten mit 1000 Punkten. Wer gewinnt, holt sich Punkte vom Gegner, gegen Stärkere mehr.'}
$('form').onsubmit=async e=>{e.preventDefault();const a=ansicht,b={spieler:namen(),online:mitFreund()};
 if(a=='training')b.training=gewaehlt('training');
 else Object.assign(b,{start:+gewaehlt('start'),doppel_aus:$('dopp').checked,ziel_legs:+gewaehlt('legs'),ranked:a=='ranked'});
 let f='';try{const r=await api('spiel',b);if(!r.ok)f=(await r.json()).fehler}catch(e){f='EasyDarts antwortet nicht. Läuft das Programm noch?'}
 $('fehler').hidden=!f;$('fehler').textContent=f;if(!f)location.hash='spiel'};
window.addEventListener('hashchange',ansichtZeigen);
/* Kulisse der Startseite: ein 9-Darter in Dauerschleife. Alles haengt nur von der Zeit t im Ablauf ab */
const NEUN=[['T20',-10],['T20',0],['T20',10],['T20',10],['T20',-10],['T20',0],['T20',0],['T19',0],['D12',0]],AUFN=3.5,FLUG=.45,JUBEL=2*AUFN+2.1,ENDE=JUBEL+6.2;
const PFEIL='<g><path d="M0 0L-.9 11h1.8Z" fill="#dfe4ee"/><path d="M-2.6 11h5.2l.6 5-.4 17-1.5 3h-2.6l-1.5-3-.4-17Z" fill="#aab2c6"/><path d="M-3 16h6M-3.1 20h6.2M-3.1 24h6.2M-3 28h6" stroke="#5b647d"/><path d="M-1.2 36h2.4v11h-2.4Z" fill="#20253c"/><path d="M0 44L-11 55-11 70 0 65 11 70 11 55Z" fill="#d63ad0"/><path d="M0 44L-3.5 56-3.5 72 0 67 3.5 72 3.5 56Z" fill="#8a2fb0"/></g>';
const zufall=i=>{const x=Math.sin(i*127.1+11.7)*43758.5453;return x-Math.floor(x)},stufig=(x,a,b)=>{x=klemmen((x-a)/(b-a));return x*x*(3-2*x)},klemmen=x=>Math.min(1,Math.max(0,x));
const NZ=NEUN.map(([n,dx],i)=>{const f=pol(Z.indexOf(+n.slice(1))*18,n[0]=='T'?103:166).map(Number);return{x:f[0]+dx,y:f[1]+(dx?.8:0),dreh:-dx*1.3+(zufall(i)-.5)*6,
 t:Math.floor(i/3)*AUFN+.5+i%3*.8,weg:i>5?ENDE-.6:Math.floor(i/3)*AUFN+3.3}});
$('dekopfeile').innerHTML=NZ.map(()=>`<g>${PFEIL}</g><circle fill="none" stroke="#7fe0ee"/>`).join('');
function kulisseZeichnen(t){const g=$('dekopfeile').children
 NZ.forEach((d,i)=>{const p=(t-d.t)/FLUG,e=g[2*i],k=g[2*i+1],nach=t-d.t-FLUG,da=p>0&&t<d.weg+.35;e.style.display=da?'':'none';k.style.display=nach>0&&nach<.5?'':'none';
  if(da){/* von vorn unten auf die Scheibe zu: anfangs nah und gross, dann immer kleiner */
   const q=klemmen(p),s=1/(.17+.83*q),a=(s-1)/(1/.17-1),raus=klemmen((t-d.weg)/.35),wackeln=nach>0?9*Math.exp(-9*nach)*Math.sin(55*nach):0;
   e.setAttribute('transform',`translate(${d.x+a*(130-d.x)} ${d.y+a*(330-d.y)-46*Math.sin(Math.PI*q)*(1-q)+raus*70}) rotate(${d.dreh+wackeln-a*16}) scale(${s})`);e.style.opacity=(1-raus)*klemmen(p*5)}
  if(nach>0&&nach<.5){k.setAttribute('cx',d.x);k.setAttribute('cy',d.y);k.setAttribute('r',4+nach*56);k.setAttribute('stroke-width',4*(1-2*nach));k.style.opacity=1-2*nach}});
 jubeln(t-JUBEL)}
/* Jubel: Scheinwerfer, Konfetti und Publikum mit erhobenen Armen */
function jubeln(t){const c=$('fest'),w=innerWidth,h=innerHeight,f=Math.min(2,devicePixelRatio||1);if(c.width!=Math.round(w*f)||c.height!=Math.round(h*f)){c.width=Math.round(w*f);c.height=Math.round(h*f)}
 const k=c.getContext('2d');k.setTransform(f,0,0,f,0,0);k.clearRect(0,0,w,h);if(t<=0)return;const an=stufig(t,0,.35)*(1-stufig(t,5,6));if(!an)return;
 ['#d63ad0','#2b7bff','#7fe0ee','#a04bff'].forEach((farbe,i)=>{const x=w*(.15+.25*i),r=Math.sin(t*1.7+i*1.9)*.45,g=k.createLinearGradient(x,h,x+Math.sin(r)*h,0);g.addColorStop(0,farbe);g.addColorStop(1,farbe+'00');
  k.globalAlpha=.24*an;k.fillStyle=g;k.beginPath();k.moveTo(x-8,h);k.lineTo(x+Math.sin(r-.09)*h*1.3,-20);k.lineTo(x+Math.sin(r+.09)*h*1.3,-20);k.lineTo(x+8,h);k.fill()});
 for(let i=0;i<200;i++){const los=zufall(i)*1.3,a=t-los;if(a<0)continue;const seite=i%2?1:-1,vx=-seite*(.12+.5*zufall(i+300))*w,vy=-(.75+.75*zufall(i+600))*h,brems=(1-Math.exp(-1.5*a))/1.5,
   x=(seite>0?w:0)+vx*brems+Math.sin(a*3+i)*14,y=h*.95+vy*brems+.085*h*a*a;if(y>h+20)continue;
  k.save();k.translate(x,y);k.rotate(a*(2+5*zufall(i+900))*seite);k.scale(1,Math.cos(a*7+i));k.globalAlpha=an*.95;k.fillStyle=['#7fe0ee','#d63ad0','#ffffff','#ffd34d','#5b8cff'][i%5];k.fillRect(-5,-3,10,6);k.restore()}
 k.globalAlpha=1;const n=Math.ceil(w/46)+1,hoch=(1-an)*170;for(const reihe of[1,0])for(let i=0;i<n;i++){const z=i+reihe*70,x=i*46+reihe*23+zufall(z)*14-10,huepf=Math.abs(Math.sin(t*(4.6+zufall(z+40)*1.6)+z))*16,y=h-46-reihe*34-zufall(z+80)*16-huepf+hoch,arm=Math.sin(t*6+z)*7;
  k.fillStyle=k.strokeStyle=reihe?'#262c50':'#171b33';k.lineWidth=8;k.lineCap='round';k.beginPath();k.arc(x,y,11,0,7);k.fill();k.beginPath();k.roundRect(x-16,y+14,32,120,12);k.fill();
  k.beginPath();k.moveTo(x-13,y+20);k.lineTo(x-23+arm*.4,y-4);k.lineTo(x-19+arm,y-30);k.moveTo(x+13,y+20);k.lineTo(x+23+arm*.4,y-4);k.lineTo(x+19+arm,y-30);k.stroke()}}
let kAn=false,kZeit=0,kLetzte=0,kRuft=0,kPause=RUHIG.matches,ton=null;
if(FERN)kPause=true;     // schont den Akku, neben der Kamera hat das Handy genug zu tun
try{if(localStorage.kulissePause)kPause=localStorage.kulissePause=='1'}catch(e){}
function kulisse(an){kAn=an;$('fest').style.display=$('dekopfeile').style.display=an?'':'none';$('pause').textContent=kPause?'Animation abspielen':'Animation anhalten';$('ton').hidden=kPause;
 cancelAnimationFrame(kRuft);kLetzte=0;if(!an||kPause)stille();if(!an)return;if(kPause){kulisseZeichnen(JUBEL-.05);return}kRuft=requestAnimationFrame(kSchritt)}
function kSchritt(jetzt){const d=kLetzte?Math.min(.1,(jetzt-kLetzte)/1000):0,vor=kZeit;kLetzte=jetzt;kZeit=(kZeit+d)%ENDE;if(vor<JUBEL&&kZeit>=JUBEL)jubelTon();kulisseZeichnen(kZeit);kRuft=requestAnimationFrame(kSchritt)}
$('pause').onclick=()=>{kPause=!kPause;try{localStorage.kulissePause=kPause?1:0}catch(e){}kulisse(kAn)};
/* Browser erlauben Ton erst nach einem Klick, und staendig wiederholt soll er nur auf Wunsch kommen */
$('ton').onclick=()=>{if(ton){stille();ton.close();ton=null}else{ton=new(window.AudioContext||webkitAudioContext)();if(kZeit>=JUBEL&&kZeit<JUBEL+3)jubelTon()}
 $('ton').setAttribute('aria-pressed',!!ton);$('ton').textContent=ton?'Ton ausschalten':'Jubel mit Ton'};
let klang=null;
function stille(){if(klang){try{klang.stop()}catch(e){}klang=null}}
function jubelTon(){if(!ton||document.hidden)return;stille();klang=ton.createBufferSource();klang.buffer=jubelPuffer(ton);klang.connect(ton.destination);klang.start()}
/* Rauschen, das wie eine Menge klingt: raunende Stimmen und viele einzelne Klatscher */
let puffer=null;
function jubelPuffer(ctx){if(puffer)return puffer;const sr=ctx.sampleRate,n=Math.floor(sr*5.5),b=puffer=ctx.createBuffer(2,n,sr);
 for(let k=0;k<2;k++){const o=b.getChannelData(k);let a=0,c=0,auf=1;const huelle=x=>klemmen(x/.35)*klemmen((5.5-x)/2.2);
  for(let i=0;i<n;i++){const x=i/sr;if(i%2000==0)auf=.75+.25*Math.random();const r=Math.random()*2-1;a+=.16*(r-a);c+=.035*(a-c);o[i]=(a-c)*.55*huelle(x)*(.8+.2*Math.sin(x*9+k))*auf}
  for(let q=0;q<1100;q++){const s=Math.floor(Math.random()*(n-900)),l=(.05+.1*Math.random())*huelle(s/sr);let v=0;for(let i=0;i<700;i++){v+=.45*(Math.random()*2-1-v);o[s+i]+=v*l*Math.exp(-i/130)}}
  let m=0;for(const x of o)m=Math.max(m,Math.abs(x));for(let i=0;i<n;i++)o[i]*=.5/m}
 return b}
/* Online spielen */
$('monline').onclick=()=>{if(['aus','fehler'].includes(S.online.status))api('online',{an:true})};
$('onochmal').onclick=()=>api('online',{an:true});
$('oende').onclick=()=>api('online',{an:false});
$('okopie').onclick=async()=>{$('olink').select();try{await navigator.clipboard.writeText($('olink').value)}catch(e){document.execCommand('copy')}
 $('okopie').textContent='Kopiert';setTimeout(()=>$('okopie').textContent='Link kopieren',2000)};
function onlineZeigen(){const o=S.online,an=o.status=='an',aus=['aus','fehler'].includes(o.status),f=verbunden();
 $('ostand').textContent=aus?'Freund einladen':!an?'Link wird vorbereitet':!f?'Warte auf Freund':o.da?`${f} ist da`:`${f} ist weg`;
 $('einladen').hidden=ansicht!='online';
 $('otext').textContent=f?(o.da?`${f} ist verbunden${S.gegner_kamera?', die Kamera läuft':', die Kamera ist noch aus'}.`:`${f} ist gerade nicht erreichbar. Über denselben Link geht es weiter.`):o.text||(aus?'Erstelle einen Link und schick ihn deinem Freund.':'');
 $('einladung').hidden=$('okopie').hidden=!an;$('onochmal').hidden=!aus;$('onochmal').textContent=o.status=='fehler'?'Noch einmal versuchen':'Link erstellen';$('oende').hidden=aus;
 const wartet=ansicht=='online'&&!f;$('los').disabled=wartet;$('los').textContent=wartet?'Warte auf deinen Freund':'Spiel starten';
 const zeile=ansicht!='ranked'||!f;if($('fzeile').hidden!=zeile){$('fzeile').hidden=zeile;if(ansicht=='ranked')namenZeigen(namen())}$('ofreund').textContent=`Online gegen ${f}`;
 $('fortsetzen').hidden=!S.weiterspielen;$('fmodus').textContent=S.training?S.training.titel:S.ranked?'Ranked Mode':S.orte.includes(1)?'Online Modus':'Offline Modus';
 if($('olink').value!=o.link){$('olink').value=o.link;if(o.link)$('oqr').src='qr.svg?online&'+Date.now()}}
$('beitritt').onsubmit=async e=>{e.preventDefault();const n=$('gastname').value.trim();if(!n)return;
 try{localStorage.autodartName=n}catch(e){}
 await api('beitreten',{name:n})};
function empfang(){const da=!!S.freund,w=S.wartet;$('empfang').hidden=da&&!w;$('beitritt').hidden=da;$('warten').hidden=!da;
 $('warten').textContent=`Du bist dabei, ${S.freund}. Richte schon deine Kamera ein. Gleich startet das Spiel.`;
 $('spielfeld').hidden=$('tafel').hidden=!da||w;$('match').hidden=!da;$('board').classList.toggle('weg',w);return da&&!w}
if(GAST){for(const i of['zumenue','warnung'])$(i).hidden=true;
 $('scan').textContent='Mit dem Handy scannen, das auf deine Scheibe schaut.';
 try{$('gastname').value=localStorage.autodartName||''}catch(e){}}
/* Kamera dieses Geraets: einmal einrichten, danach laeuft die Kameraseite unsichtbar im selben Fenster weiter.
   Der Browser gibt sie nur ueber localhost oder https frei */
$('hierkamera').hidden=!isSecureContext;if(PC)$('hierkamera').textContent='Webcam einrichten';
let kam=null,kamModus='',frei=null;
const kamMerk=()=>{try{return JSON.parse(localStorage.easydartsKamera||'null')}catch(e){return null}};
const kamHalten=()=>new Promise(r=>frei=r);           // zwei Fenster sollen sich nicht um die Kamera streiten
/* art: weiter = nach dem Neuladen unsichtbar fortsetzen, pruefen = mit der letzten Ausrichtung starten, neu = von vorn */
function kamOeffnen(art){if(kam)return kamZeigen();
 kam=el('div',null,art=='weiter'?'still':'');kam.id='hier';kamModus='';kam.setAttribute('role','dialog');kam.setAttribute('aria-label','Kamera einrichten');
 const k=el('div'),zu=el('button','Abbrechen'),f=el('iframe');zu.id='hierzu';zu.onclick=()=>kamModus=='lauf'?kamWeg():kamAus();
 k.append(el('h2','Kamera einrichten'),zu);f.name=art;f.allow='camera; screen-wake-lock';f.title='Kamera einrichten';f.src='kamera';
 kam.append(k,f);document.body.append(kam);kam.inert=art=='weiter';if(!kam.inert)zu.focus();if(S)kameraZeigen()}
function kamZeigen(){kam.className='';kam.inert=false;$('hierzu').textContent=kamModus=='lauf'?'Fertig':'Abbrechen';$('hierzu').focus();kameraZeigen()}
function kamWeg(){if(!kam)return;if(FERN)scrollTo(0,0);kam.className='still';kam.inert=true;kameraZeigen()}
function kamAus(){if(kam)kam.remove();kam=null;if(frei)frei();frei=null;
 try{const m=kamMerk();if(m)localStorage.easydartsKamera=JSON.stringify({...m,an:false});delete sessionStorage.easydartsKamera}catch(e){}kameraZeigen()}
/* Meldet die Kameraseite. Ausgerichtet: verschwindet von selbst. Braucht sie Hilfe, kommt sie wieder nach vorn */
function kameraModus(m){const vorher=kamModus;if(!kam||m==vorher)return;kamModus=m;
 if(m=='lauf'){$('hierzu').textContent='Fertig';try{sessionStorage.easydartsKamera=1}catch(e){}const k=kam;
  if(!kam.className)setTimeout(()=>{if(k==kam&&kamModus=='lauf')kamWeg()},1500)}
 else if((m=='suche'||m=='fehler')&&kam.className)kamZeigen();else $('hierzu').textContent='Abbrechen'}
if(FERN){document.querySelector('#koppeln img').hidden=$('scan').hidden=$('warnung').hidden=true;$('hierkamera').textContent='Kamera einrichten'}
function kamEinrichten(){kamOeffnen(kamMerk()?'pruefen':'neu');if(!frei&&navigator.locks)navigator.locks.request('easydarts-kamera',{ifAvailable:true},s=>s&&kamHalten())}
$('hierkamera').onclick=kamEinrichten;
$('keinst').onclick=()=>kamZeigen();$('kaus').onclick=kamAus;
async function kamFortsetzen(){const will=()=>{const m=kamMerk();return m&&m.an};
 if(!isSecureContext||!navigator.locks||!will())return;
 try{if((await navigator.permissions.query({name:'camera'})).state!='granted')return}catch(e){return}
 navigator.locks.request('easydarts-kamera',()=>{if(kam)return kamHalten();
  let hier=false;try{hier=!!sessionStorage.easydartsKamera}catch(e){}
  if(!will()||S.kamera.an&&!hier)return;             // inzwischen ausgeschaltet, oder eine andere Kamera laeuft schon
  kamOeffnen('weiter');return kamHalten()})}
/* Die Kamera laeuft unsichtbar mit, deshalb haelt die Anzeige den Bildschirm wach */
let wach=null;
async function wachHalten(an){if(document.hidden||!navigator.wakeLock||an==!!wach)return;
 if(!an){wach.release();wach=null;return}
 wach={release(){}};try{const w=wach=await navigator.wakeLock.request('screen');w.onrelease=()=>{if(wach==w)wach=null}}catch(e){}}
document.addEventListener('visibilitychange',()=>{if(S)wachHalten(S.kamera.an)});
function kameraZeigen(){if(!S)return;const k=S.kamera;wachHalten(k.an);$('kstat').textContent=k.text;$('kstat').className=k.an?'an':'';
 $('koppeln').hidden=k.an||!!kam;$('cam').hidden=!k.an||FERN&&!!kam;$('kknoepfe').hidden=!kam}
const komma=x=>x==null?'–':x.toFixed(1).replace('.',',');
/* Zahlen laufen zum neuen Wert, auch wenn die Anzeige zwischendurch neu aufgebaut wird */
let laeufe={},laeuft=false,partie='',geworfen=[];
const jetztWert=l=>{const a=Math.min(1,(performance.now()-l.t)/l.dauer);return Math.round(l.von+(l.ziel-l.von)*(1-(1-a)**3))};
function zahl(k,ziel,e,springt,dauer){let l=laeufe[k];
 if(!l||RUHIG.matches||springt(ziel,l.ziel))l=laeufe[k]={von:ziel,ziel,t:0,dauer};
 else if(l.ziel!=ziel)l=laeufe[k]={von:jetztWert(l),ziel,t:performance.now(),dauer};
 l.e=e;e.textContent=jetztWert(l);if(!laeuft){laeuft=true;requestAnimationFrame(schritt)}}
function schritt(){let weiter=false;for(const l of Object.values(laeufe)){l.e.textContent=jetztWert(l);if(performance.now()-l.t<l.dauer)weiter=true}
 laeuft=weiter;if(weiter)requestAnimationFrame(schritt)}
function wurfFeld(i,name){const g=geworfen[i];if(!g||g.name!=name)geworfen[i]={name,t:performance.now()};
 const e=el('span',name||'–'),alt=performance.now()-geworfen[i].t;if(name&&alt<600){e.className='neu';e.style.animationDelay=-alt+'ms'}return e}
/* Checkout neben dem Namen; das naechste Feld leuchtet auf der Scheibe */
let wege={},zielAlt='';
function zielfeld(n,ganz){if(!n)return'';if(n=='Bull')return `<circle r="${ganz?15.9:6.35}"/>`;if(n=='25')return'<circle r="15.9"/>';
 const i=Z.indexOf(+n.replace(/[TD]/,'')),s=(a,b)=>seg(i,a,b,'').replace(/ fill=.*?\\/>/,'/>');
 return n[0]=='T'?s(99,107):n[0]=='D'?s(162,170):ganz?s(15.9,170):s(15.9,99)+s(107,162)}
function wegZeigen(i,p,t){const w=(p.finish||[]).join(' ');if(!wege[i]||wege[i].w!=w)wege[i]={w,t:performance.now()};if(!w)return'';
 const e=el('div',null,t?'tw':'tw x01'),alt=performance.now()-wege[i].t;e.append(...p.finish.map(n=>el('span',n)));
 if(alt<600){e.classList.add('neu');e.style.animationDelay=-alt+'ms'}return e}
function zeigen(){kameraZeigen();if(GAST){if(!empfang())return}else onlineZeigen();
 const s=S,o=s.offen,d=o?o.darts:[];if(wahl!=null&&wahl>=d.length)wahl=null;
 const p=JSON.stringify([s.spiel,s.leg_nr,s.spieler.map(x=>x.name)]);if(p!=partie){partie=p;laeufe={};wege={};geworfen=d.map(x=>({name:x.name,t:-1e4}))}
 const t=s.training;
 $('runde').textContent=t?t.titel:`${s.ranked?'Ranked, ':''}Leg ${s.leg_nr}${s.ziel_legs?` – First to ${s.ziel_legs}`:''} – ${s.start}${s.doppel_aus?', Doppel aus':''}`;
 $('s1').textContent=t?t.spalte:'Average';$('s2').textContent=t?'Rekord':'Legs';$('s3').textContent=t?t.gross:'Rest';
 $('tafel').classList.toggle('weg',s.spieler.some(p=>p.finish&&p.finish.length));$('tafel').classList.toggle('viele',s.spieler.length>4);
 $('spieler').replaceChildren(...s.spieler.map((p,i)=>{const e=el('div',null,'tz'+(i==s.dran&&s.sieger==null?' dran':'')),n=el('div',null,'tn'),a=el('div',t?t.wert:komma(p.average));
  const wo=!s.orte.includes(1)?'':s.orte[i]==(GAST?1:0)?'an dieser Scheibe':GAST||s.online.da?'online'+(s.gegner_kamera?'':', Kamera aus'):'online, nicht erreichbar';
  const rang=p.elo?`${p.elo.stufe} ${p.elo.punkte}${p.elo.plus?` (${p.elo.plus>0?'+':'−'}${Math.abs(p.elo.plus)})`:''}`:'',klein=[rang,wo].filter(Boolean).join(' · ');
  n.append(el('b',p.name));if(klein)n.append(el('small',klein));
  if(s.leg_nr>1&&!t)a.append(el('small',`Leg ${komma(p.average_leg)}`));
  /* Waehrend der Aufnahme bleibt der alte Rest stehen. Erst wenn sie endet, wird heruntergezaehlt */
  const steht=!t&&o&&!o.zu&&o.spieler==i&&s.sieger==null?o.punkte:0,z=el('span'),g=el('div',null,'tr');g.append(z);if(steht)g.append(el('small',`danach ${p.rest}`));
  if(typeof p.rest=='string')z.textContent=p.rest;else zahl('rest'+i,p.rest+steht,z,(neu,alt)=>!t&&neu>alt,1200);
  e.append(n,a,el('div',t?t.rekord??'–':p.legs),g,wegZeigen(i,p,t));return e}));
 const gezeigt=s.kamera.feld,feld=gezeigt?gezeigt.replace(/^0$/,''):(s.finish||[])[0],ganz=!gezeigt&&t&&t.art=='uhr';if(zielAlt!=feld+ganz){zielAlt=feld+ganz;$('zielfeld').innerHTML=zielfeld(feld,ganz)}
 const summe=el('div');
 $('aufnahme').replaceChildren(...[0,1,2].map(i=>{const k=el('button',null,wahl==i||s.kamera.pruefen.includes(i)?'wahl':'');k.append(wurfFeld(i,d[i]?d[i].name:''));k.disabled=!d[i]||!darf();
  k.setAttribute('aria-label',d[i]?`Dart ${i+1}: ${d[i].name}, korrigieren`:`Dart ${i+1} offen`);
  k.onclick=()=>{wahl=wahl==i?null:i;zeigen()};return k}),summe);
 if(o&&o.bust){summe.textContent='Bust';delete laeufe.summe}else zahl('summe',o?o.punkte:0,summe,neu=>!neu,500);
 $('hinweis').textContent=wahl!=null?`Dart ${wahl+1} korrigieren: richtiges Feld auf der Scheibe antippen.`
  :s.kamera.meldung?s.kamera.meldung
  :t&&s.ende?`Geschafft: ${t.ergebnis} ${t.art=='uhr'?'Darts':'Punkte'}${t.neuer_rekord?'. Neuer Rekord!':''}`
  :s.sieger!=null?`${s.spieler[s.sieger].name} gewinnt das ${s.ende?'Match':'Leg'}!`
  :o&&o.bust?'Überworfen. Darts ziehen.':o&&o.fertig?'Aufnahme fertig. Darts ziehen.'
  :t&&t.letztes!=null?`Letzter Durchgang: ${t.letztes} Punkte${t.letztes_rekord?'. Neuer Rekord!':'.'} Weiter geht’s`
  :t&&t.art=='punkte'?'Wirf so viele Punkte wie möglich':`${s.spieler[s.dran].name} ist dran`;
 $('weiter').hidden=s.sieger!=null;$('leg').hidden=s.sieger==null;$('leg').textContent=!s.ende?'Nächstes Leg':t?'Noch einmal':'Revanche';$('fertigmenue').hidden=!s.ende||GAST;$('weiter').textContent=t?'Nächste Aufnahme':'Nächster Spieler';$('null').disabled=!darf()||s.sieger!=null&&wahl==null;$('weiter').disabled=!darf();
 $('treffer').innerHTML=d.map((t,i)=>{let x=t.x,y=t.y,r=Math.hypot(x,y);if(r>198){x*=198/r;y*=198/r}
  return `<g transform="translate(${x} ${y})"><circle r="6.5" fill="#fff" stroke="#111" stroke-width="1.5"/><text font-size="9" font-weight="700" text-anchor="middle" dominant-baseline="central" fill="#111">${i+1}</text></g>`}).join('');}
const neuerStand=n=>{if(S&&S.version!=n.version)return location.reload();
 const erstes=!S,neuesSpiel=S&&S.spiel!=n.spiel;S=n;if(erstes){ansichtZeigen();if(SCAN)kamEinrichten();else kamFortsetzen()}else if(neuesSpiel&&!GAST&&!ansicht)location.hash='spiel';zeigen()};
const getrennt=t=>{$('kstat').textContent=t;$('kstat').className=''};
if(!GAST){const q=new EventSource('events');q.onmessage=e=>neuerStand(JSON.parse(e.data));
 q.onerror=()=>getrennt('Verbindung zum Programm getrennt')}
/* Der Tunnel kann keinen Dauerstrom (EventSource), deshalb fragt der Freund nach */
else(async()=>{let nr=-1;for(;;){try{const a=await fetch('stand?nr='+nr,{cache:'no-store'});if(!a.ok)throw 0;const j=await a.json();nr=j.nr;neuerStand(j)}
 catch(e){nr=-1;getrennt('Keine Verbindung. Ist die Runde beendet?');await new Promise(r=>setTimeout(r,3000))}}})();
setInterval(()=>{if(S&&S.kamera.an&&!document.hidden&&!$('cam').hidden)$('cam').src='bild.jpg?'+Date.now()},GAST?2000:500);
</script></body></html>"""

KAMERA = """<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>EasyDarts Kamera</title><style>""" + STIL + """
body{padding:12px;min-height:100dvh;display:flex;flex-direction:column;gap:12px;align-items:center;text-align:center}
#buehne{position:relative;line-height:0}canvas#c{max-width:100%;max-height:62dvh;border-radius:8px;background:#000;touch-action:none}
#lupe{position:absolute;top:8px;width:120px;height:120px;border-radius:50%;border:3px solid var(--hell);pointer-events:none}
#text{font-size:18px;min-height:52px;margin:0;max-width:34em}#stand{font-size:30px;margin:0;white-space:pre-line;line-height:1.15}
/* Frontkamera: Der Bildschirm zeigt zum Spieler und wird aus der Entfernung gelesen */
.vorne #text{font-size:clamp(20px,5.5vw,34px)}.vorne.lauf canvas#c{max-height:30dvh}.vorne.lauf #stand{font-size:clamp(44px,13vw,110px);font-weight:700;color:var(--cyan)}
#zoomzeile{display:flex;gap:12px;align-items:center;width:min(100%,420px)}#zoomzeile input{flex:1;padding:0;accent-color:var(--hell)}#zoomzeile output{width:3.2em;text-align:right}
#wahl{display:flex;gap:12px;align-items:center;max-width:100%}#wahl select{min-width:0}
.k{display:flex;gap:10px;flex-wrap:wrap;justify-content:center}video{position:absolute;width:1px;height:1px;opacity:0}[hidden]{display:none!important}
</style></head><body>
<video id="v" playsinline muted autoplay></video>
<p id="text" role="status">Handy fest aufstellen, seitlich versetzt zur Scheibe (etwa 30 bis 45 Grad), sodass die ganze Scheibe im Bild ist. Sie wird dann automatisch erkannt.</p>
<div id="buehne" hidden><canvas id="c"></canvas><canvas id="lupe" width="240" height="240" hidden></canvas></div>
<label id="zoomzeile" hidden>Zoom<input id="zoom" type="range" min="1" max="5" step="0.05" value="1"><output id="zw">1,0×</output></label>
<label id="wahl" hidden>Kamera<select id="geraet"></select></label>
<p id="stand" class="zahl"></p>
<div class="k"><button class="haupt" id="an">Kamera starten</button><button id="wechsel">Mit Frontkamera starten</button><button class="haupt" id="passt" hidden>Raster passt</button><button class="haupt" id="ok" hidden>Punkt setzen</button>
<button id="dreh" hidden>Zahlen weiterdrehen</button><button id="hand" hidden>Von Hand setzen</button><button id="kal" hidden>Neu ausrichten</button><button id="leer" hidden>Scheibe ist leer</button></div>
<script>
const $=i=>document.getElementById(i),v=$('v'),c=$('c'),g=c.getContext('2d'),NAMEN=['20 und 5','6 und 13','3 und 17','11 und 8'],
ORT=['oben','rechts','unten','links'];
/* Am PC gibt es keine Front- und Rueckkamera, dafuer oft mehrere Webcams */
const PC=matchMedia('(hover:hover) and (pointer:fine)').matches;
let geraete=[],geraet='';try{geraet=localStorage.easydartsWebcam||''}catch(e){}
const wechselText=()=>PC?(vorne?'Ohne Selbstauslöser':'Mit Selbstauslöser ausrichten'):vorne?'Zur Rückkamera':'Zur Frontkamera';
if(PC){$('an').textContent='Webcam starten';$('wechsel').textContent='Mit Selbstauslöser starten';$('text').textContent=$('text').textContent.replace('Handy','Webcam')}
let modus='aus',pts=[],akt=null,raster=null,rasterBis=0,standbild=null,roh=document.createElement('canvas');
let zoom=1,dig=1,hw=1,cx=.5,cy=.5,spur=null,kann=null,fund=null,stand=0,drehung=0;
let vorne=false,auto=0,ruhig=0,zuletzt=null,ansage=false;
const api=(p,b,t)=>fetch('api/'+p,{method:'POST',headers:{'Content-Type':t||'application/json'},body:t?b:JSON.stringify(b)});
/* Im Hintergrund bremst der Browser die Uhr der Seite auf einen Takt je Sekunde, die eines Workers nicht */
const wecker=new Map(),uhr=new Worker(URL.createObjectURL(new Blob(['onmessage=e=>setTimeout(()=>postMessage(e.data[0]),e.data[1])'])));let weckNr=0;
uhr.onmessage=e=>{wecker.get(e.data)();wecker.delete(e.data)};
const warte=ms=>new Promise(r=>{wecker.set(++weckNr,r);uhr.postMessage([weckNr,ms])}),klemm=(x,a,b)=>Math.min(b,Math.max(a,x));
const jpeg=()=>new Promise(r=>{ausschnitt(roh.getContext('2d'),roh.width,roh.height);roh.toBlob(r,'image/jpeg',.85)});
const zeige=(...ids)=>{['passt','ok','dreh','hand','kal','leer','zoomzeile','wechsel'].forEach(i=>$(i).hidden=!ids.includes(i));
 $('wahl').hidden=!PC||geraete.length<2||!ids.includes('wechsel');
 document.body.className=(vorne?'vorne ':'')+modus;melden(modus)};
/* Im Fenster der Anzeige: Bescheid geben, und die Ausrichtung fuer das naechste Mal merken */
const IMFENSTER=parent!==window,melden=m=>{if(IMFENSTER)try{parent.kameraModus(m)}catch(e){}};
const unsichtbar=()=>{try{return IMFENSTER&&frameElement.parentNode.className=='still'}catch(e){return false}};
let merk=null;
function merkLaden(){if(IMFENSTER)try{merk=JSON.parse(localStorage.easydartsKamera||'null')}catch(e){}return merk}
function merken(punkte,hand){if(IMFENSTER)try{localStorage.easydartsKamera=JSON.stringify({an:true,punkte,hand,w:roh.width,h:roh.height,zoom,cx,cy,drehung,vorne,geraet})}catch(e){}}
async function zaehlen(t,s){for(;s;s--){$('text').textContent=`${t} ${s} s`;await warte(1000)}}
const oeffnen=()=>navigator.mediaDevices.getUserMedia({audio:false,video:{...(PC?geraet?{deviceId:{exact:geraet}}:{}:{facingMode:{ideal:vorne?'user':'environment'}}),width:{ideal:1920},height:{ideal:1080}}})
 .catch(e=>{if(!geraet||e.name!='OverconstrainedError'&&e.name!='NotFoundError')throw e;geraet='';return oeffnen()});     // gemerkte Webcam ist abgesteckt
async function starten(front,alt){
 if(!navigator.mediaDevices){$('text').textContent='Die Kamera geht nur über die https-Adresse aus dem QR-Code.';return}
 const erstes=modus=='aus',vorher=vorne;let fehler='';
 modus='wechsel';vorne=front;stand++;$('an').disabled=$('wechsel').disabled=true;
 if(v.srcObject)v.srcObject.getTracks().forEach(t=>t.stop());     // viele Handys oeffnen nur eine Kamera zugleich
 try{v.srcObject=await oeffnen()}
 catch(e){fehler=e.name=='NotAllowedError'?'Kamerazugriff wurde abgelehnt. Bitte in den Browser-Einstellungen erlauben und die Seite neu laden.':e.name=='NotReadableError'?'Die Kamera wird gerade von einem anderen Programm oder Tab benutzt. Dort schließen und noch einmal versuchen.':'Kamera ließ sich nicht starten: '+e.message;
  vorne=vorher;if(!erstes)try{v.srcObject=await oeffnen()}catch(e){location.reload();return}}
 $('an').disabled=$('wechsel').disabled=false;
 if(fehler){$('text').textContent=fehler;if(erstes){modus='aus';melden('fehler');return}await warte(2500)}
 try{await v.play()}catch(e){}
 spur=v.srcObject.getVideoTracks()[0];
 spur.onended=()=>{$('text').textContent='Die Kamera wurde getrennt. Bitte wieder anschließen und neu starten.';modus='getrennt';zeige('wechsel');$('wechsel').textContent='Neu starten';$('wechsel').onclick=()=>location.reload();melden('fehler')};
 const ist=spur.getSettings().facingMode;if(ist&&!PC)vorne=ist=='user';     // manche Geraete haben nur eine Kamera
 const k=spur.getCapabilities?spur.getCapabilities():{};
 kann=k.zoom&&k.zoom.max>1?k.zoom:null;cx=cy=.5;drehung=0;
 if(PC)await webcams();
 $('wechsel').textContent=wechselText();$('passt').textContent=vorne?'Ausrichten':'Raster passt';
 $('an').hidden=true;$('buehne').hidden=false;wach();
 if(alt){cx=alt.cx;cy=alt.cy;drehung=alt.drehung}
 setzeZoom(alt?alt.zoom:1);
 if(alt){await warte(800);modus='pruefen';pruefBis=0;zeige('kal');$('text').textContent='Letzte Ausrichtung wird geprüft ...'}else suchen();
 if(erstes){malen();schleife()}}
$('an').onclick=()=>starten(false);
/* Nach dem Neuladen: Kennt das Programm die Ausrichtung noch, geht es sofort weiter. Sonst wird die Scheibe gesucht
   und muss da sein, wo sie zuletzt war. Ist sie woanders, richtet der Spieler neu aus */
let pruefBis=0;
async function pruefen(){
 if(name=='weiter'){const s=(await(await api('bild',await jpeg(),'image/jpeg')).json()).status;
  if(modus!='pruefen')return;if(s&&!['kalibrieren','aus'].includes(s)){modus='lauf';zeige('leer','kal','wechsel');return}}
 const j=await erkenne();if(modus!='pruefen')return;
 if(!pruefBis)pruefBis=Date.now()+(unsichtbar()?10000:3000);
 const gleich=roh.width==merk.w&&roh.height==merk.h,passt=j.gefunden&&j.ganz&&gleich&&j.punkte.every((q,i)=>Math.hypot(q[0]-merk.punkte[i][0],q[1]-merk.punkte[i][1])<.04);
 if(!passt&&Date.now()<pruefBis)return;
 if(passt||merk.hand&&!j.gefunden&&gleich){modus='fest';zeige();if(await fixieren(passt?j.punkte:merk.punkte,merk.hand))return}
 suchen()}
async function webcams(){try{geraete=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind=='videoinput')}catch(e){}
 geraet=spur.getSettings().deviceId||'';$('geraet').replaceChildren(...geraete.map((d,i)=>new Option(d.label||`Kamera ${i+1}`,d.deviceId,false,d.deviceId==geraet)))}
$('geraet').onchange=e=>{geraet=e.target.value;try{localStorage.easydartsWebcam=geraet}catch(e){}starten(vorne)};
$('wechsel').onclick=()=>starten(!vorne);
async function wach(){try{await navigator.wakeLock.request('screen')}catch(e){}}
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&modus!='aus')wach()});
/* Zoom: erst die Reserve des Kamerabilds nutzen, dann den Zoom der Kamera, zuletzt vergroessern */
let zoomt=false;
function veraltet(){stand++;fund=null;ruhig=0;passtFrei()}
/* Vor der Frontkamera verdeckt man beim Druecken die Scheibe, deshalb geht der Knopf dort immer */
function passtFrei(){$('passt').disabled=!vorne&&!(fund&&fund.ganz)}
function setzeZoom(z){zoom=klemm(z,1,+$('zoom').max);
 const reserve=Math.max(1,Math.max(v.videoWidth,v.videoHeight)/1280),d=Math.min(zoom,reserve);
 hw=kann?klemm(zoom/d,1,kann.max):1;dig=zoom/hw;mitte(cx,cy);
 $('zoom').value=zoom;$('zw').textContent=zoom.toFixed(1).replace('.',',')+'×';veraltet();hwZoom()}
async function hwZoom(){if(!kann||zoomt)return;zoomt=true;let z,sp;
 do{z=hw;sp=spur;try{await sp.applyConstraints({advanced:[{zoom:Math.max(z,kann.min)}]})}catch(e){if(sp==spur){kann=null;setzeZoom(zoom);break}}}while(kann&&(z!=hw||sp!=spur));
 zoomt=false;veraltet()}
function mitte(x,y){const h=.5/dig;cx=klemm(x,h,1-h);cy=klemm(y,h,1-h)}
$('zoom').oninput=e=>setzeZoom(+e.target.value);
function ausschnitt(k,w,h){const b=v.videoWidth/dig,t=v.videoHeight/dig;k.imageSmoothingQuality='high';k.drawImage(v,cx*v.videoWidth-b/2,cy*v.videoHeight-t/2,b,t,0,0,w,h)}
function masse(){const f=Math.min(1,1280/Math.max(v.videoWidth,v.videoHeight)),w=Math.round(v.videoWidth*f),h=Math.round(v.videoHeight*f);
 if(w&&(roh.width!=w||roh.height!=h)){roh.width=c.width=w;roh.height=c.height=h;veraltet()}}
/* Automatisch ausrichten */
function suchen(){modus='suche';auto=ruhig=0;fund=raster=akt=null;$('passt').textContent=vorne?'Ausrichten':'Raster passt';start=null;$('lupe').hidden=true;stand++;$('stand').textContent='';zeige('passt','hand','zoomzeile','wechsel');passtFrei();$('text').textContent='Suche die Scheibe ...'}
$('kal').onclick=suchen;
$('dreh').onclick=()=>{drehung=(drehung+1)%10;stand++;$('text').textContent='Zahlen werden gedreht ...'};
$('leer').onclick=async()=>{if(vorne){ansage=true;$('leer').disabled=true;await zaehlen('Geh aus dem Bild. Die leere Scheibe wird eingelesen in',5);ansage=false;$('leer').disabled=false}
 if(modus=='lauf')api('leer',{})};
async function erkenne(extra=''){return(await api('erkennen?drehung='+drehung+extra,await jpeg(),'image/jpeg')).json()}
async function sucheEinmal(){const n=stand,j=await erkenne();if(n!=stand||modus!='suche')return;
 fund=j.gefunden?j:null;passtFrei();$('dreh').hidden=!fund&&!vorne;
 if(vorne)return sucheVorne();
 $('text').textContent=!fund?'Suche die Scheibe ... Näher heranzoomen oder für mehr Licht sorgen hilft.'
  :!fund.ganz?'Scheibe erkannt, aber nicht ganz im Bild.'
  :fund.groesse<.55?'Scheibe erkannt. Zoome noch näher heran, dann wird es genauer.'
  :'Scheibe erkannt. Kamera fest hinstellen und prüfen: Raster auf den Drähten, Zahlen richtig?'}
/* Frontkamera: nach dem Druecken aus dem Bild gehen, dann richtet sich die Kamera allein aus */
const AUSDEMBILD='Geh aus dem Bild. Die Kamera richtet sich aus in';
async function sucheVorne(){
 if(!auto){$('text').textContent=!fund?'Suche die Scheibe ... Die Kamera muss zur Scheibe zeigen.':!fund.ganz?'Scheibe erkannt, aber nicht ganz im Bild.'
  :'Scheibe erkannt. Stimmen die Zahlen? Dann „Ausrichten“ drücken und aus dem Bild gehen.';return}
 if(Date.now()<auto)return;
 const p=fund&&fund.ganz?fund.punkte:null;
 ruhig=p&&zuletzt&&p.every((q,i)=>Math.hypot(q[0]-zuletzt[i][0],q[1]-zuletzt[i][1])<.006)?ruhig+1:0;zuletzt=p;
 $('text').textContent=p?'Scheibe erkannt, Ausrichtung wird fixiert ...':'Warte auf freie Sicht auf die ganze Scheibe ...';
 if(ruhig<2)return;
 modus='fest';zeige();if(!await fixieren(p))suchen()}
setInterval(()=>{const s=Math.ceil((auto-Date.now())/1000);if(modus=='suche'&&auto&&s>0)$('text').textContent=`${AUSDEMBILD} ${s} s`},200);
$('passt').onclick=async()=>{
 if(vorne){auto=auto?0:Date.now()+6000;ruhig=0;zuletzt=null;$('passt').textContent=auto?'Abbrechen':'Ausrichten';return}
 let f=fund;if(!f)return;modus='fest';zeige();$('text').textContent='Kamera nicht berühren, Ausrichtung wird fixiert ...';
 await warte(900);
 for(let i=0;i<3;i++){try{const j=await erkenne();if(j.gefunden&&j.ganz){f=j;break}}catch(e){}}
 if(!await fixieren(f.punkte))suchen()};
async function fixieren(p,hand){let r,j;try{r=await api('kalibrieren',{punkte:p,w:roh.width,h:roh.height});j=await r.json()}catch(e){r={ok:false};j={fehler:'PC nicht erreichbar.'}}
 if(!r.ok){$('text').textContent=j.fehler;await warte(2500);return false}
 raster=j.raster;rasterBis=Date.now()+(vorne?20000:8000);modus='lauf';merken(p,!!hand);zeige('leer','kal','wechsel');return true}
/* Von Hand ausrichten, falls die Automatik nichts findet */
$('hand').onclick=async()=>{if(vorne){modus='fest';zeige();await zaehlen('Geh aus dem Bild. Foto der Scheibe in',5)}
 modus='kal';pts=[];akt=null;raster=fund=null;standbild=document.createElement('canvas');
 standbild.width=roh.width;standbild.height=roh.height;ausschnitt(standbild.getContext('2d'),roh.width,roh.height);
 zeige('ok','kal','wechsel');$('ok').disabled=true;frage()};
function frage(){const i=pts.length;$('text').textContent=`Punkt ${i+1} von 4 (${ORT[i]}): Außenkante des Doppelrings antippen, genau am Draht zwischen ${NAMEN[i]}.`}
const pos=e=>{const r=c.getBoundingClientRect();return[Math.min(1,Math.max(0,(e.clientX-r.left)/r.width)),Math.min(1,Math.max(0,(e.clientY-r.top)/r.height))]};
let start=null;const finger=new Map();let griff=null;
function greifen(){const f=[...finger.values()];griff=f.length?{x:f.reduce((a,p)=>a+p[0],0)/f.length,y:f.reduce((a,p)=>a+p[1],0)/f.length,d:f[1]?Math.hypot((f[0][0]-f[1][0])*c.width,(f[0][1]-f[1][1])*c.height):0,cx,cy,zoom}:null}
c.onpointerdown=e=>{if(modus=='suche'){c.setPointerCapture(e.pointerId);finger.set(e.pointerId,pos(e));greifen();return}if(modus!='kal')return;c.setPointerCapture(e.pointerId);const p=pos(e);
 // weit weg: Punkt springt hin; nah dran: feines Nachziehen
 if(!akt||Math.hypot((p[0]-akt[0])*c.width,(p[1]-akt[1])*c.height)>c.width*.12)akt=p;
 start={p,a:akt};$('ok').disabled=false;$('lupe').hidden=false};
c.onpointermove=e=>{if(modus=='suche'&&finger.has(e.pointerId)){finger.set(e.pointerId,pos(e));const f=[...finger.values()];
  if(f[1]&&griff.d>10)setzeZoom(griff.zoom*Math.hypot((f[0][0]-f[1][0])*c.width,(f[0][1]-f[1][1])*c.height)/griff.d);
  const x=f.reduce((a,p)=>a+p[0],0)/f.length,y=f.reduce((a,p)=>a+p[1],0)/f.length;
  if(dig>1){mitte(griff.cx-(x-griff.x)/dig,griff.cy-(y-griff.y)/dig);veraltet()}return}
 if(!start)return;const p=pos(e);akt=[0,1].map(k=>Math.min(1,Math.max(0,start.a[k]+(p[k]-start.p[k])*.5)))};
c.onpointerup=c.onpointercancel=e=>{start=null;finger.delete(e.pointerId);greifen()};
$('ok').onclick=async()=>{pts.push(akt);akt=null;$('ok').disabled=true;$('lupe').hidden=true;
 if(pts.length<4)return frage();
 modus='fest';zeige();let p=pts;$('text').textContent='Wird fixiert ...';
 try{const b=await new Promise(r=>standbild.toBlob(r,'image/jpeg',.9)),j=await(await api('erkennen?punkte='+pts.flat().map(x=>x.toFixed(5)).join(','),b,'image/jpeg')).json();if(j.gefunden)p=j.punkte}catch(e){}
 if(vorne)await zaehlen('Geh aus dem Bild. Es geht los in',5);
 if(!await fixieren(p,true))$('hand').onclick()};
function kreuz(p,f){const x=p[0]*c.width,y=p[1]*c.height;g.strokeStyle=f;g.lineWidth=2;g.beginPath();g.moveTo(x-16,y);g.lineTo(x-3,y);g.moveTo(x+3,y);g.lineTo(x+16,y);g.moveTo(x,y-16);g.lineTo(x,y-3);g.moveTo(x,y+3);g.lineTo(x,y+16);g.stroke()}
function malen(){setTimeout(()=>requestAnimationFrame(malen),70);
 if(modus!='kal'&&modus!='fest')masse();
 if(unsichtbar())return;
 if(modus=='kal')g.drawImage(standbild,0,0,c.width,c.height);else ausschnitt(g,c.width,c.height);
 if(modus=='kal'){pts.forEach(p=>kreuz(p,'#4be08c'));if(akt){kreuz(akt,'#ffe23d');
  const l=$('lupe').getContext('2d'),s=c.width/16;l.fillStyle='#000';l.fillRect(0,0,240,240);
  l.drawImage(standbild,akt[0]*c.width-s/2,akt[1]*c.height-s/2,s,s,0,0,240,240);
  l.strokeStyle='#ffe23d';l.lineWidth=2;l.beginPath();l.moveTo(120,60);l.lineTo(120,180);l.moveTo(60,120);l.lineTo(180,120);l.stroke();
  $('lupe').style.left=akt[0]>.5?'8px':'auto';$('lupe').style.right=akt[0]>.5?'auto':'8px'}}
 else if(modus!='kal'){const q=fund?fund.raster:raster&&Date.now()<rasterBis?raster:null;if(q){g.strokeStyle='#4be08c';g.lineWidth=1.5;
  for(const l of q.linien){g.beginPath();l.forEach((p,i)=>g[i?'lineTo':'moveTo'](p[0]*c.width,p[1]*c.height));g.stroke()}
  g.font='bold 22px sans-serif';g.textAlign='center';g.textBaseline='middle';g.lineWidth=5;g.strokeStyle='#000';g.fillStyle='#ffe23d';
  for(const[z,x,y]of q.zahlen){g.strokeText(z,x*c.width,y*c.height);g.fillText(z,x*c.width,y*c.height)}}}}
/* Beim Spielen folgt das naechste Bild sofort, hoechstens etwa 12 je Sekunde */
/* Am PC laeuft die Kamera auch in einem verdeckten Tab. Handys halten sie dort an: dann kein altes Bild schicken */
let bildZeit=-1;
function steht(){const alt=bildZeit;bildZeit=v.currentTime;return document.hidden&&bildZeit==alt}
async function schleife(){let t=0;for(;;){await warte(modus=='lauf'?klemm(80-(performance.now()-t),5,80):130);t=performance.now();if(steht()||!roh.width||!v.videoWidth)continue;
 try{if(modus=='suche')await sucheEinmal();else if(modus=='pruefen')await pruefen();
 else if(modus=='lauf'){const j=await(await api('bild',await jpeg(),'image/jpeg')).json();
  if(modus=='lauf'&&j.status=='kalibrieren'&&merkLaden()){modus='pruefen';pruefBis=0;zeige('kal')}     // das Programm wurde neu gestartet
  if(modus=='lauf'){if(!ansage)$('text').textContent=j.text;$('stand').textContent=j.name?`${j.name}: ${j.rest}${vorne?'\\n':'   '}${j.darts.join('  ')}`:''}}
 }catch(e){$('text').textContent='PC nicht erreichbar. Läuft das Programm noch?';await warte(1000)}}}
if(name!='neu'&&merkLaden()){geraet=merk.geraet||geraet;starten(merk.vorne,merk)}
</script></body></html>"""


def seite(html):
    async def f(req):
        return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})
    return f


def app_bauen():
    app = web.Application(client_max_size=8 * 1024 * 1024)
    app[ORT] = HIER
    app.cleanup_ctx.append(takt)
    app.add_routes([
        web.get("/", seite(LIVE)), web.get("/kamera", seite(KAMERA)), web.get("/events", events),
        web.get("/bild.jpg", bild_jpg), web.get("/qr.svg", qr_svg), web.get("/export.csv", export_csv),
        web.post("/api/bild", api_bild), web.post("/api/kalibrieren", api_kalibrieren),
        web.post("/api/leer", api_leer), web.post("/api/erkennen", api_erkennen), web.post("/api/spiel", api_spiel),
        web.post("/api/aktion", api_aktion), web.post("/api/online", api_online),
        web.get("/api/menue", api_menue)])
    return app


async def haupt():
    global LAN_IP, VERSION
    LAN_IP = eigene_ip()
    VERSION = git("rev-parse", "--short", "HEAD") or "lokal"
    if "--weiter" in sys.argv and AUSRICHTUNG.exists():
        try:                           # nach einem Update ohne neues Ausrichten weitermachen
            plaetze[HIER].auge.kalibrieren(*json.loads(AUSRICHTUNG.read_text("utf-8")))
        except (ValueError, TypeError, cv2.error):
            pass
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(*zertifikat())
    runner = web.AppRunner(app_bauen(), access_log=None, shutdown_timeout=1)
    await runner.setup()
    try:
        await web.TCPSite(runner, port=HTTP_PORT).start()
        await web.TCPSite(runner, port=HTTPS_PORT, ssl_context=ctx).start()
    except OSError as e:
        sys.exit(f"Port {HTTP_PORT} oder {HTTPS_PORT} ist belegt. Laeuft EasyDarts schon? ({e})")
    print(f"\n  Live-Ansicht:  http://localhost:{HTTP_PORT}   (andere Geraete: http://{LAN_IP}:{HTTP_PORT})"
          f"\n  Handykamera:   https://{LAN_IP}:{HTTPS_PORT}/#kamera\n  Version:       {VERSION}\n\n  Beenden mit Strg+C\n")
    if "--kein-browser" not in sys.argv and "--weiter" not in sys.argv:
        webbrowser.open(f"http://localhost:{HTTP_PORT}")
    ende = asyncio.Event()
    waechter_aufgabe = None if "--kein-update" in sys.argv else asyncio.create_task(auf_updates_achten(ende))
    try:
        await ende.wait()
    finally:
        if waechter_aufgabe:
            waechter_aufgabe.cancel()
        await online.stop()
        await runner.cleanup()
    return NEUSTART


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(haupt()))
    except KeyboardInterrupt:
        pass
