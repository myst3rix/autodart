"""Webcam einmal auf der Startseite einrichten, danach laeuft sie unsichtbar mit, auch in einem verdeckten Tab.

python tests/webcam.py [web]     web: Webversion aus _site (vorher python web/bauen.py), sonst das Programm.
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


def filmen(datei, darts, cam=cam):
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


async def spielen(netz, video, neustart):
    for _ in range(60):
        try:
            tab = Tab(netz, (await tabs(netz))[0])
            break
        except (aiohttp.ClientError, IndexError):
            await asyncio.sleep(.5)
    fenster = "document.querySelector('#hier iframe').contentWindow"
    kamera = lambda x: f"(document.querySelector('#hier iframe')&&{fenster}.eval('typeof modus')!='undefined'?{fenster}.eval({json.dumps(x)}):null)"
    still, gross = "document.querySelector('#hier.still')", "document.querySelector('#hier:not(.still)')"
    laeuft = f"{still}&&{kamera('modus')}=='lauf'&&S.kamera.an&&S.kamera.status=='bereit'&&!S.kamera.text.includes('eingelesen')"
    felder = "[...document.querySelectorAll('#aufnahme button')].map(e=>e.innerText.split('\\n')[0])"

    async def werfen(wurf):
        darts, soll = [], []
        for ring, zahl in wurf:
            x, y = A.polar(A.ZAHLEN.index(zahl) * 18, {"T": 103, "D": 166, "": 135}[ring])
            darts.append({**S.dart(rd), "x": x, "y": y})
            soll.append(f"{ring}{zahl}")
            filmen(video, darts)
            t = time.time()
            await tab.bis(f"Dart {soll[-1]}", f"{felder}[{len(soll) - 1}]!='–'")
            print(f"{soll[-1]} nach {time.time() - t:.1f} s")
        if (ist := (await tab.js(felder))[:len(soll)]) != soll:
            sys.exit(f"Geworfen {soll}, erkannt {ist}")
        filmen(video, [])
        await tab.bis("Darts gezogen", f"{felder}.every(x=>x=='–')")

    bereit = "typeof S!='undefined'&&S&&!document.getElementById('laden')"
    await tab.bis("Startseite", bereit, 90)
    if await tab.js("!!document.querySelector('#hier')"):
        sys.exit("Die Kamera darf beim ersten Mal nicht von selbst starten")
    await tab.klick("hierkamera")
    await tab.bis("Kameraseite", f"{fenster}.document.readyState=='complete'&&{kamera('!!uhr')}")
    await tab.js(kamera("$('an').click()"))
    await tab.bis("Scheibe finden", kamera("!$('passt').hidden&&!$('passt').disabled"))
    await tab.js(kamera("$('passt').click()"))
    await tab.bis("Fenster schliesst sich nach dem Ausrichten", laeuft)
    print("Eingerichtet")

    await tab.js("location.hash='offline'")
    await tab.bis("Offline Modus", "document.querySelector('#namen input')")
    await tab.klick("los")
    await tab.bis("Spiel", "document.querySelector('#aufnahme button')")
    await netz.put(f"http://127.0.0.1:{CDP}/json/new?about:blank")
    await tab.bis("Tab verdeckt", "document.hidden")
    await werfen((("T", 20), ("", 5), ("D", 11)))

    await tab.js("window.alt=1;setTimeout(()=>location.reload(),50)")
    await tab.bis("Neu geladen", f"!window.alt&&{bereit}", 90)
    await tab.bis("Ausrichtung nach dem Neuladen", laeuft)
    await werfen((("", 20), ("T", 19)))
    print("Nach dem Neuladen geht es ohne neues Ausrichten weiter")

    if neustart:
        neustart()
        await tab.bis("Ausrichtung nach dem Neustart", laeuft + "&&!document.getElementById('kstat').textContent.includes('getrennt')", 40)
        await werfen((("D", 16),))
        print("Nach dem Neustart auch")
    filmen(video, [], S.kamera(35, 0, 1400))                 # Kamera umgestellt: nicht raten, sondern nachfragen
    if neustart:
        neustart()
    else:
        await tab.js("window.alt=1;setTimeout(()=>location.reload(),50)")
        await tab.bis("Neu geladen", f"!window.alt&&{bereit}", 90)
    await tab.bis("Nachfrage bei verstellter Kamera", f"{gross}&&{kamera('modus')}=='suche'", 60)
    await tab.klick("hierzu")
    if await tab.js("!!document.querySelector('#hier')||JSON.parse(localStorage.easydartsKamera).an"):
        sys.exit("Ausschalten wirkt nicht")
    print("Verstellte Kamera bemerkt, Ausschalten geht")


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
            programm = lambda: subprocess.Popen([sys.executable, str(ordner / "autodart.py"), "--kern", "--kein-update",
                                                 "--kein-browser"], stdout=subprocess.DEVNULL, **gruppe)
            laufend.append(programm())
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

                def neustart():
                    laufend[0].terminate()
                    laufend[0].wait()
                    laufend[0] = programm()
                await spielen(netz, video, None if WEB else neustart)
        finally:
            for p in laufend:
                if os.name == "nt":
                    p.terminate()
                else:
                    os.killpg(p.pid, signal.SIGTERM)
                p.wait()


asyncio.run(main())
