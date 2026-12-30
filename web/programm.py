"""Laesst autodart.py unveraendert im Browser laufen (Pyodide): ersetzt nur Webserver, Threads und Dateien."""
import asyncio
import io
import json
import sys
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


class Anfrage:
    app = {A.ORT: A.HIER}

    def __init__(self, query, koerper):
        self.query, self.koerper = query, koerper

    async def read(self):
        return self.koerper

    async def json(self):
        return json.loads(self.koerper)


WEGE = {"api/bild": A.api_bild, "api/erkennen": A.api_erkennen, "api/kalibrieren": A.api_kalibrieren,
        "api/leer": A.api_leer, "api/spiel": A.api_spiel, "api/aktion": A.api_aktion,
        "api/menue": A.api_menue, "bild.jpg": A.bild_jpg}


async def anfrage(adresse, koerper):
    weg, _, rest = adresse.partition("?")
    query = dict(p.partition("=")[::2] for p in rest.split("&") if p)
    if weg == "qr.svg":
        import qrcode.image.svg
        out = io.BytesIO()
        qrcode.make(koerper.to_bytes().decode(), border=2, image_factory=qrcode.image.svg.SvgPathImage).save(out)
        r = Antwort(body=out.getvalue(), content_type="image/svg+xml")
    elif weg in WEGE:
        r = await WEGE[weg](Anfrage(query, koerper.to_bytes() if koerper else b""))
    else:
        r = Antwort(status=404)
    return r.status, r.content_type, r.body


def starten(version):
    global takt
    A.VERSION = version
    A.zuhoerer.add(Zuhoerer())
    takt = A.takt(None)
    asyncio.ensure_future(takt.__anext__())
    A.melden()
