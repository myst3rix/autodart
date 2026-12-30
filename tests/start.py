"""Startet EasyDarts ohne Update und Browser und prueft, ob Live- und Kameraseite antworten."""
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PROGRAMM = Path(__file__).resolve().parents[1] / "autodart.py"


def laden(pfad):
    with urllib.request.urlopen(f"http://127.0.0.1:8000{pfad}", timeout=5) as r:
        return r.status == 200 and len(r.read()) > 500


p = subprocess.Popen([sys.executable, str(PROGRAMM), "--kern", "--kein-update", "--kein-browser"])
try:
    ende = time.time() + 60
    while True:
        if p.poll() is not None:
            sys.exit(f"EasyDarts hat sich beendet (Code {p.returncode})")
        try:
            ok = laden("/") and laden("/kamera")
            break
        except OSError:
            if time.time() > ende:
                sys.exit("EasyDarts antwortet nach 60 Sekunden nicht")
            time.sleep(1)
    if not ok:
        sys.exit("Live- oder Kameraseite ist leer")
    print("EasyDarts startet, beide Seiten antworten")
finally:
    p.terminate()
    p.wait()
