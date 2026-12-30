"""Spielt die Webversion (_site) in einem echten Browser durch, mit kuenstlichen Kamerabildern.

python web/bauen.py && python tests/webseite.py [handy]
Ohne Zusatz: Kamera und Anzeige auf einem Geraet. handy: zweites Geraet per QR-Link, der Vermittler laeuft hier
auf Port 9123 (npx peer@1.0.2 --port 9123). CHROMIUM: Pfad zu einem vorhandenen Browser."""
import base64
import functools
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

HANDY = "handy" in sys.argv
KAMERA = """(()=>{const c=document.createElement('canvas');c.width=1280;c.height=720;const g=c.getContext('2d');
let b=new Image();window.kamerabild=s=>new Promise(r=>{const n=new Image();n.onload=()=>{b=n;r()};n.src='data:image/jpeg;base64,'+s});
setInterval(()=>{if(b.width)g.drawImage(b,0,0)},60);
if(navigator.mediaDevices)navigator.mediaDevices.getUserMedia=async()=>c.captureStream(15)})()"""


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
adresse = f"http://localhost:{server.server_port}/" + ("?vermittler=9123" if HANDY else "")
cam, rng, rd = S.kamera(35, 0), np.random.default_rng(3), random.Random(3)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    fehler = []

    def seite(kontext, url):
        s = kontext.new_page()
        s.on("pageerror", lambda e: fehler.append(str(e)))
        s.goto(url)
        return s
    kontext = b.new_context(viewport={"width": 1280, "height": 900})
    kontext.add_init_script(KAMERA)
    t = time.time()
    s = seite(kontext, adresse)
    s.wait_for_selector("#modi", timeout=90000)
    print(f"Startseite nach {time.time() - t:.0f} s")
    if s.locator("#monline").is_visible():
        sys.exit("Der Online Modus braucht einen PC und darf hier nicht erscheinen")
    s.click("a[href='#offline']")
    s.locator("#namen input").first.fill("Anna")
    s.click("#los")
    s.wait_for_selector("#aufnahme")

    if HANDY:
        warten("QR-Code", lambda: s.locator("#adr").inner_text() and (s.get_attribute("#kqr", "src") or "").startswith("blob:"))
        zweites = b.new_context(viewport={"width": 400, "height": 800})
        zweites.add_init_script(KAMERA)
        k = seite(zweites, s.locator("#adr").inner_text())
    else:
        s.click("#hierkamera")
        k = s.wait_for_selector("#hier iframe").content_frame()

    darts = []

    def zeige():
        k.evaluate("s=>kamerabild(s)", base64.b64encode(S.szene(cam, darts, rng)).decode())
    zeige()
    k.click("#an")
    warten("Scheibe finden", lambda: k.locator("#passt").is_enabled())
    k.click("#passt")
    warten("Ausrichten", lambda: k.locator("#text").inner_text() == "Bereit")
    if not HANDY:
        s.click("text=Zum Spielstand")

    def felder():
        return [x.split("\n")[0] for x in s.locator("#aufnahme button").all_inner_texts()]
    soll = []
    for ziel in (("T", 20), ("", 5), ("D", 11)):      # klar getrennte Felder, jeweils mitten hinein
        x, y = A.polar(A.ZAHLEN.index(ziel[1]) * 18, {"T": 103, "D": 166, "": 135}[ziel[0]])
        darts.append({**S.dart(rd), "x": x, "y": y})
        soll.append(f"{ziel[0]}{ziel[1]}")
        zeige()
        warten(f"Dart {soll[-1]}, erkannt: {felder()}", lambda: felder()[len(soll) - 1] != "–")
    print("Geworfen:", soll, "erkannt:", felder())
    if felder() != soll:
        sys.exit("Falsch erkannt")
    if ordner := os.environ.get("BILDER"):
        s.wait_for_timeout(1500)
        s.screenshot(path=f"{ordner}/anzeige{'-handy' if HANDY else ''}.png")
    darts.clear()
    zeige()
    warten("Darts gezogen", lambda: re.search(r"Spieler 2 ist dran|\w+ ist dran", s.locator("#hinweis").inner_text())
           and felder() == ["–"] * 3)
    s.wait_for_timeout(2000)

    s.reload()                                         # Spielstand bleibt im Browser gespeichert
    s.wait_for_selector("#aufnahme", timeout=90000)
    rest = str(501 - 60 - 5 - 22)
    warten("Spielstand nach dem Neuladen", lambda: rest in s.locator("#spieler").inner_text())
    if HANDY:                                          # das Handy findet die Anzeige von selbst wieder
        warten("Handy wieder verbunden", lambda: s.locator("#cam").is_visible())
    if fehler:
        sys.exit("Fehler auf der Seite: " + "; ".join(fehler))
    print("Webversion laeuft, Spielstand bleibt nach dem Neuladen erhalten")
    b.close()
