"""Laesst autodart.py unveraendert im Browser laufen (Pyodide): ersetzt nur Webserver, Threads und Dateien."""
import asyncio
import io
import json
import secrets
import sys
import time
import types
from unittest.mock import MagicMock

import js


class Antwort:
    def __init__(self, body=None, text=None, status=200, content_type="text/plain", headers=None):
        self.body = body if body is not None else (text or "").encode()
        self.status, self.content_type = status, content_type


def json_antwort(daten, status=200, headers=None):
    return Antwort(text=json.dumps(daten, ensure_ascii=False), status=status, content_type="application/json")


web = types.ModuleType("aiohttp.web")
web.AppKey = lambda name, typ=None: name
web.middleware = lambda f: f
web.Response, web.json_response = Antwort, json_antwort
aiohttp = types.ModuleType("aiohttp")
aiohttp.web = web
sys.modules.update({"aiohttp": aiohttp, "aiohttp.web": web, "certifi": MagicMock()})
for name in ("", ".x509", ".x509.oid", ".hazmat", ".hazmat.primitives", ".hazmat.primitives.asymmetric"):
    sys.modules["cryptography" + name] = MagicMock()


async def direkt(f, *a, **k):          # im Browser gibt es keine Threads
    return f(*a, **k)

asyncio.to_thread = direkt

import autodart as A  # noqa: E402
import qrcode         # noqa: E402

A.probe_speichern = A.merken = lambda *a: None      # Kamerabilder werden nirgends gespeichert

speichern = A.Spiel.speichern


def speichern_und_melden(self):
    speichern(self)
    js.sichern()

A.Spiel.speichern = speichern_und_melden


class Zuhoerer:
    """Verhaelt sich wie die Warteschlange einer Live-Ansicht."""
    def full(self):
        return False

    def put_nowait(self, stand):
        js.melden(stand)


# ---------------------------------------------------------------- Online: Freund in einem anderen Browser
class FernAuge:
    """Steht fuer die Scheibe des Freundes. Sein Browser wertet die Kamera selbst aus und meldet nur das Ergebnis."""
    probe = H = None
    steckt = ziehen = False

    def __init__(self):
        self.status, self.text = "aus", ""
        self.letzte = 0                # Nummer des letzten Ereignisses: nach Funkloechern kommt es doppelt
        self.befehl = [0, False]       # zaehlt hoch, sobald der Freund "Darts ziehen" abwarten soll

    def ziehen_abwarten(self, an=True):
        self.befehl = [self.befehl[0] + 1, bool(an)]

    def bild(self, meldung):
        m = json.loads(meldung)
        self.status, self.text = str(m["status"])[:20], str(m["text"])[:200]
        e = m.get("ereignis")
        if not e or int(e["nr"]) <= self.letzte:
            return None
        self.letzte = int(e["nr"])
        if e["art"] == "gezogen":
            return ("gezogen",)
        if e["art"] in ("zeigt", "geprueft"):          # [[x, y]] oder [[x, y bisher, x, y neu]]
            z = [[float(k) for k in p] for p in e["darts"][:3]]
            if any(not abs(k) < 1000 for p in z for k in p):
                return None
            if e["art"] == "zeigt":
                return ("zeigt", [A.werten(x, y) for x, y in z])
            return ("geprueft", [(A.werten(a, b), A.werten(c, d)) for a, b, c, d in z])
        x, y = float(e["x"]), float(e["y"])
        return ("wurf", A.werten(x, y)) if abs(x) < 1000 and abs(y) < 1000 else None


def fern_platz():
    platz = A.Platz()
    platz.auge = FernAuge()
    return platz


class Online(A.Online):
    """Statt des Tunnels eine direkte Verbindung der beiden Browser. Aufgebaut wird sie in anzeige.js."""
    DATEI = A.ORDNER / "online.json"   # damit die Runde ein Neuladen der Seite uebersteht

    def start(self):
        if not self.laeuft():
            self._zuruecksetzen("verbinden", "Link wird vorbereitet ...")
            self.code = "easydarts-" + secrets.token_hex(16)
            self.kontakt = time.monotonic()
            A.plaetze[A.FREUND] = fern_platz()
            A.melden()

    def bereit(self, link):
        if self.status == "verbinden":
            self.status, self.text, self.link = "an", "Schick deinem Freund den QR-Code oder den Link.", link
            self.merken()
            A.melden()

    def merken(self):
        self.DATEI.write_text(json.dumps([self.code, self.link, self.freund, time.time()]), "utf-8")
        js.sichern()

    async def stop(self):
        self._zuruecksetzen()
        A.plaetze[A.FREUND] = fern_platz()
        self.DATEI.unlink(missing_ok=True)
        js.sichern()
        A.melden()

    def fortsetzen(self):
        try:
            code, link, freund, zeit = json.loads(self.DATEI.read_text("utf-8"))
        except (OSError, ValueError):
            return
        if time.time() - zeit < 3 * 3600:
            self.status, self.text = "an", "Schick deinem Freund den QR-Code oder den Link."
            self.code, self.link, self.freund, self.kontakt = code, link, freund, time.monotonic()
            A.plaetze[A.FREUND] = fern_platz()

    def stand(self):
        return {**super().stand(), "code": self.code}


online = A.online = Online()


async def beitreten(req):
    r = await A.api_beitreten(req)
    online.merken()
    return r


async def fern_bild(req):
    r = await A.api_bild(req)
    r.body = json.dumps({**json.loads(r.body), "befehl": A.plaetze[A.FREUND].auge.befehl}).encode()
    return r


async def online_bereit(req):
    online.bereit((await req.read()).decode())
    return Antwort()


class Eigenes:
    """Browser des Freundes: wertet seine Kamera hier aus. Spielstand und Regeln liegen beim Gastgeber."""
    async def bild(self, req):
        platz = A.plaetze[A.HIER]
        jpg = await req.read()
        platz.bild_da(jpg)
        erg = platz.auge.bild(jpg)
        platz.auge.probe = None
        e = erg and {"art": erg[0]}
        if e and e["art"] == "wurf":
            e.update(x=erg[1]["x"], y=erg[1]["y"])
        elif e and e["art"] == "zeigt":
            e["darts"] = [[d["x"], d["y"]] for d in erg[1]]
        elif e and e["art"] == "geprueft":
            e["darts"] = [[a["x"], a["y"], n["x"], n["y"]] for a, n in erg[1]]
        return json_antwort({"status": platz.auge.status, "text": platz.auge.text, "ereignis": e})

    async def ziehen(self, req):
        A.plaetze[A.HIER].auge.ziehen_abwarten(await req.json())
        return Antwort()


class Anfrage:
    def __init__(self, query, koerper, ort):
        self.query, self.koerper, self.app = query, koerper, {A.ORT: ort}

    async def read(self):
        return self.koerper

    async def json(self):
        return json.loads(self.koerper)


eigenes = Eigenes()
WEGE = {"api/bild": A.api_bild, "api/erkennen": A.api_erkennen, "api/kalibrieren": A.api_kalibrieren,
        "api/leer": A.api_leer, "api/spiel": A.api_spiel, "api/aktion": A.api_aktion, "api/online": A.api_online,
        "api/menue": A.api_menue, "bild.jpg": A.bild_jpg, "online/bereit": online_bereit,
        "eigenes/bild": eigenes.bild, "eigenes/ziehen": eigenes.ziehen}
FREUND_DARF = {"stand": A.gast_stand, "api/beitreten": beitreten, "api/aktion": A.api_aktion, "api/bild": fern_bild}


async def anfrage(adresse, koerper, vom_freund=False):
    weg, _, rest = adresse.partition("?")
    query = dict(p.partition("=")[::2] for p in rest.split("&") if p)
    roh = koerper.to_bytes() if koerper else b""
    if weg == "qr.svg" and not vom_freund:
        import qrcode.image.svg
        out = io.BytesIO()
        qrcode.make(roh.decode(), border=2, image_factory=qrcode.image.svg.SvgPathImage).save(out)
        r = Antwort(body=out.getvalue(), content_type="image/svg+xml")
    elif vom_freund and weg in FREUND_DARF and online.status == "an":
        online.kontakt = time.monotonic()
        r = await FREUND_DARF[weg](Anfrage(query, roh, A.FREUND))
    elif weg in WEGE and not vom_freund:
        r = await WEGE[weg](Anfrage(query, roh, A.HIER))
    else:
        r = Antwort(status=404)
    return r.status, r.content_type, r.body


def starten(version, gast):
    global takt
    A.VERSION = version
    if not gast:
        online.fortsetzen()
    A.zuhoerer.add(Zuhoerer())
    takt = A.takt(None)
    asyncio.ensure_future(takt.__anext__())
    A.melden()
