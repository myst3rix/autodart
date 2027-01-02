"""Highscore: Auswahl der Felder statt Scheibe, und fliegt die Rakete auf den richtigen Stand?

python tests/highscore.py [Bilderordner]     Braucht playwright. CHROMIUM: Pfad zu einem vorhandenen Browser."""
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
BILDER = Path(sys.argv[1]) if len(sys.argv) > 1 else None


def post(weg, daten):
    a = urllib.request.Request(ADRESSE + "api/" + weg, json.dumps(daten).encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(a, timeout=5).read()


def highscore():
    post("spiel", {"spieler": ["Flo"], "training": "punkte"})


def pruefen(s):
    fehler = []
    s.on("pageerror", lambda e: fehler.append(str(e)))
    s.goto(ADRESSE + "#spiel")
    s.wait_for_selector("#rakete")
    darts = s.locator("#aufnahme button")

    def stand(*felder, punkte):
        s.wait_for_function("([d,p])=>S.spieler[0].rest==p&&(S.offen?S.offen.darts:[]).map(x=>x.name).join()==d",
                            arg=[",".join(felder), punkte], timeout=5000)
        s.wait_for_function("p=>Math.round(rh)==p&&!rflug", arg=punkte, timeout=5000)

    def waehlen(i, feld):
        darts.nth(i).click()
        s.click(f"#felder [data-feld='{feld}']")

    def bild(name):
        if BILDER:
            s.screenshot(path=BILDER / f"{name}.png")
    assert not s.is_visible("#board") and not s.is_visible("#felder") and s.locator("#fmatrix button").count() == 60
    assert darts.nth(0).is_enabled() and darts.nth(1).is_disabled()
    bild("boden")
    waehlen(0, "T20"); stand("T20", punkte=60)               # nicht erkannter Dart
    assert not s.is_visible("#felder")
    waehlen(1, "5"); stand("T20", "5", punkte=65)
    darts.nth(1).click()
    assert s.locator("#felder [aria-pressed=true]").inner_text() == "5"
    bild("auswahl")
    s.click("#felder [data-feld='D16']"); stand("T20", "D16", punkte=92)     # falsch erkannter Dart
    waehlen(0, "Bull"); stand("Bull", "D16", punkte=82)
    waehlen(0, "25"); stand("25", "D16", punkte=57)
    darts.nth(2).click()
    s.keyboard.press("Escape")
    assert not s.is_visible("#felder")
    waehlen(2, "0"); stand("25", "D16", "0", punkte=57)
    darts.nth(0).click()
    post("aktion", {"typ": "weiter"})                        # Darts gezogen: die Auswahl gilt nicht fuer die naechste Aufnahme
    s.wait_for_selector("#felder", state="hidden")
    s.click("#null"); stand("0", punkte=57)
    s.click("#zurueck"); stand(punkte=57)
    for hoehe in (237, 597, 957, 1317):                      # unterwegs: Flugzeuge, Satelliten, Raumschiffe
        for _ in range(2):
            for _ in range(3):
                post("aktion", {"typ": "wurf", "x": 0, "y": -103})
            post("aktion", {"typ": "weiter"})
        s.wait_for_function("p=>Math.round(rh)==p&&!rflug", arg=min(hoehe + 180, 1497), timeout=8000)
        bild(f"hoehe-{hoehe + 180}")
    # Die anderen Spiele behalten ihre Scheibe
    post("spiel", {"spieler": ["Flo"], "training": "uhr"})
    s.wait_for_selector("#board")
    assert not s.is_visible("#rakete") and darts.nth(0).is_disabled()
    s.locator("#board").click(position={"x": 5, "y": 5})
    s.wait_for_function("S.offen&&S.offen.darts[0].name=='0'")
    darts.nth(0).click()
    assert not s.is_visible("#felder")
    assert not fehler, fehler


with tempfile.TemporaryDirectory() as t:
    shutil.copy(PROGRAMM, t)
    p = subprocess.Popen([sys.executable, str(Path(t) / PROGRAMM.name), "--kern", "--kein-update", "--kein-browser"])
    try:
        for _ in range(60):
            try:
                highscore()
                break
            except OSError:
                time.sleep(1)
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
            pruefen(b.new_page(viewport={"width": 1440, "height": 900}))
            highscore()
            s = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True).new_page()
            s.goto(ADRESSE + "#spiel")                       # Handy: zwischen den Wuerfen steht das Bild still
            s.wait_for_selector("#rakete")
            s.locator("#aufnahme button").nth(0).tap()
            assert s.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if BILDER:
                s.screenshot(path=BILDER / "handy.png", full_page=True)
            s.tap("#felder [data-feld='T20']")
            s.wait_for_function("Math.round(rh)==60&&!rflug&&!rwurf&&!rruft", timeout=8000)
            b.close()
        print("Highscore: Auswahl und Rakete stimmen")
    finally:
        p.terminate()
        p.wait()
