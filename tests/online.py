"""Spielt eine Online-Runde mit zwei kuenstlichen Kameras. Statt des echten Tunnels laeuft ein Platzhalter."""
import asyncio, random, sys, tempfile
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import aiohttp
import numpy as np
from aiohttp import web
import autodart as A
import simulation as S

TUNNEL = """import sys, time
print("INF Requesting new quick Tunnel https://api.trycloudflare.com/tunnel", file=sys.stderr)
print("INF |  https://bunte-pfeile-test.trycloudflare.com  |", file=sys.stderr)
print("INF Registered tunnel connection connIndex=0", file=sys.stderr, flush=True)
time.sleep(600)"""
PORT = {}


def vorbereiten(ordner):
    """Nichts am echten Spielstand aendern."""
    A.DATEN, A.BILDER = ordner / "daten.json", ordner / "bilder"
    A.plaetze[A.HIER].auge.datei = ordner / "ausrichtung.json"
    A.spiel.legs = []
    A.spiel.neu(["Flo", "Gast am Brett"], 501, True)
    del A.spiel.leg["orte"]            # so sehen Spielstaende von vor dem Onlinemodus aus
    def befehl(port):
        PORT["gast"] = port
        return [sys.executable, "-c", TUNNEL]
    A.tunnel_befehl = befehl
    antworten = [False, True]          # der Link ist erst beim zweiten Nachsehen freigeschaltet
    def bekannt(adresse):
        assert adresse == "https://bunte-pfeile-test.trycloudflare.com", adresse
        assert A.online.link == ""     # vorher keinen QR-Code zeigen
        return antworten.pop(0)
    A.link_bekannt = bekannt


class Seite:
    """Ein Spieler: Live-Seite und Kamera."""
    def __init__(self, netz, basis, az):
        self.netz, self.basis, self.cam = netz, basis, S.kamera(az, 0)
        self.rng, self.rd, self.darts = np.random.default_rng(abs(az)), random.Random(az), []

    async def post(self, pfad, daten, status=200):
        art = {"data": daten} if isinstance(daten, bytes) else {"json": daten}
        async with self.netz.post(self.basis + "api/" + pfad, **art) as r:
            assert r.status == status, (pfad, r.status, await r.text())
            return await r.json()

    async def bilder(self, k=5):
        for _ in range(k):
            r = await self.post("bild", S.szene(self.cam, self.darts, self.rng))
            await asyncio.sleep(.1)                    # wie am Handy: die Erkennung wartet auf ein ruhiges Bild
        return r

    async def ausrichten(self):
        pts = [(S.proj(self.cam, (*A.polar(a, 170), 0))[0] / [S.W, S.H]).tolist() for a in A.KALIB_WINKEL]
        await self.post("kalibrieren", {"punkte": pts, "w": S.W, "h": S.H})
        await self.bilder()

    async def werfen(self, winkel):
        x, y = A.polar(winkel, 130)
        self.darts.append({**S.dart(self.rd), "x": x, "y": y, "u": np.array([0, 0, -1.]), "farbe": (40, 40, 220)})
        return await self.bilder()

    async def ziehen(self):
        self.darts.clear()
        await self.bilder()


async def warten(bedingung):
    for _ in range(200):
        if bedingung():
            return
        await asyncio.sleep(.1)
    raise AssertionError("Zeit abgelaufen: " + str(A.online.stand()))


async def runde():
    runner = web.AppRunner(A.app_bauen(), access_log=None, shutdown_timeout=1)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    try:
        async with aiohttp.ClientSession() as netz:
            flo = Seite(netz, f"http://127.0.0.1:{runner.addresses[0][1]}/", 35)
            assert not A.mitten_drin()
            await flo.post("online", {"an": True})
            await warten(lambda: A.online.status == "an")
            assert A.online.link == f"https://bunte-pfeile-test.trycloudflare.com/f/{A.online.code}/"
            assert A.mitten_drin()                     # kein Update waehrend der Runde
            wurzel = f"http://127.0.0.1:{PORT['gast']}"
            max_ = Seite(netz, f"{wurzel}/f/{A.online.code}/", -35)

            # Ohne den geheimen Code ist nichts erreichbar, mit Code nur die Seiten fuer den Freund
            for pfad in ("/", "/kamera", "/events", "/export.csv", "/api/bild", "/f/falsch/", "/f/falsch/stand",
                         f"/f/{A.online.code}/export.csv", f"/f/{A.online.code}/events"):
                async with netz.get(wurzel + pfad) as r:
                    assert r.status == 404, pfad
            for pfad in ("api/spiel", "api/online"):
                async with netz.post(max_.basis + pfad, json={"an": False}) as r:
                    assert r.status == 404, pfad
            for pfad in ("", "kamera", "qr.svg"):
                async with netz.get(max_.basis + pfad) as r:
                    assert r.status == 200 and len(await r.read()) > 500, pfad

            async def stand(nr=-1):
                async with netz.get(max_.basis + f"stand?nr={nr}") as r:
                    return await r.json()
            s = await stand()
            assert s["wartet"] and "spieler" not in s and "adresse" not in s["kamera"]
            await flo.post("spiel", {"spieler": ["Flo"], "start": 501, "online": True}, 400)
            frage = asyncio.create_task(stand(s["nr"]))   # wartet auf die naechste Aenderung
            await max_.post("beitreten", {"name": " Max "})
            assert (await asyncio.wait_for(frage, 5))["freund"] == "Max"
            await max_.post("aktion", {"typ": "wurf", "x": 0, "y": 0}, 403)

            await flo.ausrichten(); await max_.ausrichten()
            await flo.post("spiel", {"spieler": ["Flo"], "start": 501, "doppel_aus": True, "online": True})
            s = await stand()
            assert [p["name"] for p in s["spieler"]] == ["Flo", "Max"] and s["orte"] == [0, 1]

            # Max wirft, obwohl Flo dran ist: zaehlt nicht
            r = await max_.werfen(0)
            assert "Flo ist dran" in r["text"], r
            assert (await stand())["offen"] is None
            await max_.ziehen()
            await max_.post("aktion", {"typ": "weiter"}, 403)

            for w in (0, 72, 288):
                await flo.werfen(w)
            s = await stand()
            assert [d["name"] for d in s["offen"]["darts"]] == ["20", "13", "14"], s["offen"]
            # Max wirft schon, waehrend Flos Darts noch stecken
            await max_.werfen(0)
            s = await stand()
            assert s["dran"] == 1 and s["spieler"][0]["rest"] == 454 and s["spieler"][1]["rest"] == 481, s
            await flo.ziehen()                          # beendet nicht die Aufnahme von Max
            assert (await stand())["dran"] == 1
            await max_.post("aktion", {"typ": "korrektur", "i": 0, "x": 0, "y": -103})
            assert (await stand())["spieler"][1]["rest"] == 441
            await max_.post("aktion", {"typ": "wurf", "x": "nan", "y": 0}, 400)
            await max_.werfen(72); await max_.werfen(288)
            await max_.ziehen()
            s = await stand()
            assert s["dran"] == 0 and s["spieler"][1]["rest"] == 414, s
            await max_.post("aktion", {"typ": "ansage", "i": 0, "x": 0, "y": -103})     # Darty: auch nach dem Ziehen
            assert (await stand())["spieler"][1]["rest"] == 414
            await max_.post("aktion", {"typ": "zurueck"})   # eigenen letzten Dart, noch erlaubt
            s = await stand()
            assert s["dran"] == 1 and s["spieler"][1]["rest"] == 428, s
            await max_.post("aktion", {"typ": "weiter"})
            await flo.post("aktion", {"typ": "wurf", "x": 0, "y": 0})
            await max_.post("aktion", {"typ": "zurueck"}, 403)
            await max_.post("aktion", {"typ": "ansage", "i": 0, "x": 0, "y": -103}, 403)
            await max_.post("aktion", {"typ": "leg"})        # Leg laeuft noch: passiert nichts
            assert len(A.spiel.legs) == 2
            # Bilder vom Freund bleiben nicht liegen: nur Flos drei Wuerfe
            assert len(list(A.BILDER.glob("*_nach.jpg"))) == 3

            await flo.post("online", {"an": False})
            assert not A.mitten_drin() or A.plaetze[0].kamera()["an"]
            try:
                await stand()
                raise AssertionError("Link funktioniert nach dem Beenden noch")
            except aiohttp.ClientConnectionError:
                pass
    finally:
        await A.online.stop()
        await runner.cleanup()


if __name__ == "__main__":
    if "--laden" in sys.argv:          # nur pruefen, ob sich das Tunnelprogramm laden laesst
        print("Geladen:", A.cloudflared())
        sys.exit()
    with tempfile.TemporaryDirectory() as t:
        vorbereiten(Path(t))
        asyncio.run(runde())
    print("Online-Runde mit zwei Kameras klappt")
