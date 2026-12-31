"""Anzeige und Webcam in zwei Tabs eines echten Browsers. Waehrend des Spiels ist der Kamera-Tab verdeckt.

python tests/tabs.py [web]     web: Webversion aus _site (vorher python web/bauen.py), sonst das Programm.
Braucht Chrome oder Chromium (CHROMIUM: Pfad), ohne Bildschirm auch xvfb-run. Die Webcam ist eine Videodatei, deren
Bild hier ausgetauscht wird. Playwright haelt alle Tabs fuer sichtbar, deshalb wird der Browser direkt gesteuert."""
import asyncio
import functools
import http.server
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import aiohttp
import cv2
import numpy as np

import simulation as S
import autodart as A

WEB = "web" in sys.argv
WURZEL = Path(__file__).resolve().parents[1]
CDP = 9333
cam, rng, rd = S.kamera(35, 0), np.random.default_rng(3), random.Random(3)


class Leise(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def filmen(datei, darts):
    """Tauscht das Bild der Webcam aus (y4m: fester Kopf, dann das Bild in YUV)."""
    img = cv2.imdecode(np.frombuffer(S.szene(cam, darts, rng), np.uint8), cv2.IMREAD_COLOR)
    kopf = f"YUV4MPEG2 W{S.W} H{S.H} F15:1 Ip A1:1 C420\nFRAME\n".encode()
    with open(datei, "r+b" if datei.exists() else "wb") as f:
        f.write(kopf + cv2.cvtColor(img, cv2.COLOR_BGR2YUV_I420).tobytes())


class Tab:
    def __init__(self, netz, ziel):
        self.netz, self.id, self.url, self.nr = netz, ziel["id"], ziel["webSocketDebuggerUrl"], 0

    async def js(self, ausdruck):
        async with self.netz.ws_connect(self.url, max_msg_size=0) as w:
            await w.send_json({"id": 1, "method": "Runtime.evaluate", "params": {
                "expression": ausdruck, "returnByValue": True, "awaitPromise": True, "userGesture": True}})
            r = (await w.receive_json())["result"]
        if "exceptionDetails" in r:
            sys.exit(f"Fehler auf der Seite bei {ausdruck}: {r['exceptionDetails']}")
        return r["result"].get("value")

    async def text(self, i):
        return await self.js(f"document.getElementById('{i}').innerText")

    async def klick(self, i):
        await self.js(f"document.getElementById('{i}').click()")

    async def nach_vorne(self):
        await self.netz.get(f"http://127.0.0.1:{CDP}/json/activate/{self.id}")

    async def bis(self, was, ausdruck, sekunden=30):
        ende = time.time() + sekunden
        while time.time() < ende:
            if await self.js(f"!!({ausdruck})"):
                return
            await asyncio.sleep(.2)
        sys.exit(f"Zeit abgelaufen: {was}")


async def tabs(netz):
    async with netz.get(f"http://127.0.0.1:{CDP}/json") as r:
        return [z for z in await r.json() if z["type"] == "page"]


async def spielen(netz, video):
    for _ in range(60):
        try:
            anzeige = Tab(netz, (await tabs(netz))[0])
            break
        except (aiohttp.ClientError, IndexError):
            await asyncio.sleep(.5)
    await anzeige.bis("Startseite", "typeof S!='undefined'&&S&&!document.getElementById('laden')", 90)
    await anzeige.js("location.hash='offline'")
    await anzeige.bis("Offline Modus", "document.querySelector('#namen input')")
    await anzeige.klick("los")
    await anzeige.bis("Spiel", "document.querySelector('#aufnahme button')")

    await anzeige.klick("kameratab")
    for _ in range(50):
        neu = [z for z in await tabs(netz) if z["id"] != anzeige.id and "/kamera" in z["url"]]
        if neu:
            break
        await asyncio.sleep(.2)
    else:
        sys.exit("Der Kamera-Tab hat sich nicht geoeffnet")
    kamera = Tab(netz, neu[0])
    await kamera.bis("Kameraseite", "document.readyState=='complete'&&typeof PC!='undefined'")
    print("Knopf:", await kamera.text("an"))
    await kamera.klick("an")
    await kamera.bis("Scheibe finden", "!$('passt').hidden&&!$('passt').disabled")
    await kamera.klick("passt")
    await kamera.bis("Ausrichten", "modus=='lauf'&&$('text').textContent=='Bereit'")
    if await kamera.js("$('tabhinweis').hidden"):
        sys.exit("Der Hinweis zum Tabwechsel fehlt")

    await anzeige.nach_vorne()
    await kamera.bis("Kamera-Tab verdeckt", "document.hidden")
    felder = "[...document.querySelectorAll('#aufnahme button')].map(e=>e.innerText.split('\\n')[0])"
    darts, soll = [], []
    for ring, zahl in (("T", 20), ("", 5), ("D", 11)):
        x, y = A.polar(A.ZAHLEN.index(zahl) * 18, {"T": 103, "D": 166, "": 135}[ring])
        darts.append({**S.dart(rd), "x": x, "y": y})
        soll.append(f"{ring}{zahl}")
        filmen(video, darts)
        t = time.time()
        await anzeige.bis(f"Dart {soll[-1]}", f"{felder}[{len(soll) - 1}]!='–'")
        print(f"{soll[-1]} nach {time.time() - t:.1f} s")
    ist = await anzeige.js(felder)
    if ist != soll:
        sys.exit(f"Geworfen {soll}, erkannt {ist}")
    filmen(video, [])
    await anzeige.bis("Darts gezogen", "$('hinweis').innerText.includes('Spieler 2 ist dran')")

    await anzeige.js("setTimeout(()=>location.reload(),50)")       # die Kamera findet die Anzeige wieder
    await asyncio.sleep(1)
    await anzeige.bis("Kamera nach dem Neuladen", "typeof S!='undefined'&&S&&S.kamera.an", 90)
    if not await kamera.js("document.hidden&&modus=='lauf'"):
        sys.exit("Der Kamera-Tab lief nicht verdeckt weiter")
    print("Zwei Tabs laufen, der Kamera-Tab auch verdeckt")


async def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ordner:
        ordner = Path(ordner)
        video = ordner / "webcam.y4m"
        filmen(video, [])
        laufend = []
        gruppe = {"start_new_session": True} if os.name != "nt" else {}
        if WEB:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Leise, directory=WURZEL / "_site"))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            adresse = f"http://localhost:{server.server_port}/"
        else:                          # Kopie, damit Spielstand und Ausrichtung unberuehrt bleiben
            shutil.copy(WURZEL / "autodart.py", ordner)
            laufend.append(subprocess.Popen([sys.executable, str(ordner / "autodart.py"), "--kern", "--kein-update",
                                             "--kein-browser"], stdout=subprocess.DEVNULL, **gruppe))
            adresse = f"http://localhost:{A.HTTP_PORT}/"
        try:
            async with aiohttp.ClientSession() as netz:
                for _ in range(60):
                    try:
                        async with netz.get(adresse):
                            break
                    except aiohttp.ClientError:
                        await asyncio.sleep(.5)
                chrome = os.environ.get("CHROMIUM") or shutil.which("google-chrome") or shutil.which("chromium")
                if not chrome:
                    sys.exit("Kein Chrome gefunden, bitte Pfad in CHROMIUM angeben")
                vorweg = ["xvfb-run", "-a"] if sys.platform == "linux" and not os.environ.get("DISPLAY") else []
                laufend.append(subprocess.Popen(
                    [*vorweg, chrome, "--no-first-run", f"--remote-debugging-port={CDP}", f"--user-data-dir={ordner / 'profil'}",
                     "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                     f"--use-file-for-fake-video-capture={video}", *(["--no-sandbox"] if sys.platform == "linux" else []),
                     adresse], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **gruppe))
                await spielen(netz, video)
        finally:
            for p in laufend:
                if os.name == "nt":
                    p.terminate()
                else:
                    os.killpg(p.pid, signal.SIGTERM)
                p.wait()


asyncio.run(main())
