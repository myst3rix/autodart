"""Baut die oeffentliche Webversion aus autodart.py in den Ordner _site.

python web/bauen.py [Zielordner]     Pyodide (Python im Browser) und PeerJS werden einmal nach web/.cache geladen.
"""
import base64
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

WEB = Path(__file__).resolve().parent
sys.path.insert(0, str(WEB.parent))
CACHE = WEB / ".cache"
NPM = {"pyodide": ("https://registry.npmjs.org/pyodide/-/pyodide-314.0.8.tgz", "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ=="),
       "peerjs": ("https://registry.npmjs.org/peerjs/-/peerjs-1.5.5.tgz",
                  "viMUCPDL6CSfOu0ZqVcFqbWRXNHIbv2lPqNbrBIjbFYrflebOjItJ4hPfhjnuUCstqciHVu9vVJ7jFqqKi/EuQ==")}
PAKETE = "https://github.com/pyodide/pyodide/releases/download/314.0.8/pyodide-314.0.8.tar.bz2"
KERN = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]


def npm(name, dateien):
    """Einzelne Dateien aus einem npm-Paket, mit Pruefsumme."""
    if all((CACHE / Path(d).name).exists() for d in dateien):
        return
    url, summe = NPM[name]
    roh = urllib.request.urlopen(url, timeout=120).read()
    if base64.b64encode(hashlib.sha512(roh).digest()).decode() != summe:
        sys.exit(f"Pruefsumme von {name} stimmt nicht")
    with tarfile.open(fileobj=io.BytesIO(roh)) as t:
        for d in dateien:
            (CACHE / Path(d).name).write_bytes(t.extractfile(f"package/{d}").read())


def bildpakete():
    """numpy und OpenCV fuer den Browser. Es gibt sie nur zusammen mit allen anderen Paketen (340 MB)."""
    liste = json.loads((CACHE / "pyodide-lock.json").read_text("utf-8"))["packages"]
    offen = {liste[p]["file_name"]: liste[p]["sha256"] for p in ("numpy", "opencv-python")}
    namen = list(offen)
    offen = {n: s for n, s in offen.items() if not (CACHE / n).exists()}
    if offen:
        print("Lade OpenCV fuer den Browser (340 MB, nur beim ersten Mal) ...")
        with urllib.request.urlopen(PAKETE, timeout=120) as r, tarfile.open(fileobj=r, mode="r|bz2") as t:
            for eintrag in t:
                n = Path(eintrag.name).name
                if n in offen:
                    roh = t.extractfile(eintrag).read()
                    if hashlib.sha256(roh).hexdigest() != offen.pop(n):
                        sys.exit(f"Pruefsumme von {n} stimmt nicht")
                    (CACHE / n).write_bytes(roh)
                    if not offen:
                        break
    if offen:
        sys.exit(f"Nicht gefunden: {', '.join(offen)}")
    return namen


def ersetzen(html, *paare):
    """Bricht ab, wenn eine Stelle in autodart.py nicht mehr so heisst: dann muss sie hier angepasst werden."""
    for alt, neu in paare:
        if alt not in html:
            sys.exit(f"In autodart.py nicht gefunden: {alt}")
        html = html.replace(alt, neu)
    return html


def bauen(ziel):
    import autodart as A
    import qrcode
    CACHE.mkdir(exist_ok=True)
    npm("pyodide", KERN)
    npm("peerjs", ["dist/peerjs.min.js"])
    pakete = bildpakete()
    shutil.rmtree(ziel, ignore_errors=True)
    (ziel / "pyodide").mkdir(parents=True)
    for n in KERN + pakete:
        shutil.copy(CACHE / n, ziel / "pyodide" / n)
    for n in ("programm.py", "arbeiter.js", "verbindung.js", "anzeige.js", "kamera.js", "stil.css"):
        shutil.copy(WEB / n, ziel / n)
    shutil.copy(CACHE / "peerjs.min.js", ziel)
    shutil.copy(WEB.parent / "autodart.py", ziel)
    with zipfile.ZipFile(ziel / "qrcode.zip", "w", zipfile.ZIP_DEFLATED) as z:
        ordner = Path(qrcode.__file__).parent
        for f in sorted(ordner.rglob("*.py")):
            z.write(f, Path("qrcode") / f.relative_to(ordner))

    try:
        version = subprocess.run(["git", "-C", str(WEB), "rev-parse", "--short", "HEAD"],
                                 capture_output=True, text=True).stdout.strip()
    except OSError:
        version = ""
    version = version or "lokal"

    passwort = f"</title><script>{(WEB / 'passwort.js').read_text('utf-8')}</script>"       # vor allem anderen auf der Seite

    def skripte(seite):
        return ("<script>\n", '<script src="peerjs.min.js"></script>'
                              f'<script src="verbindung.js?v={version}"></script><script src="{seite}.js?v={version}"></script>\n<script>\n')
    neueste = f"<script>const WEBVERSION='{version}';{(WEB / 'neueste.js').read_text('utf-8')}</script>"
    live = ersetzen(
        A.LIVE, skripte("anzeige"), ("</title>", passwort), ("</head>", f'<link rel="stylesheet" href="stil.css?v={version}">{neueste}</head>'),
        ('<img src="qr.svg" ', '<img id="kqr" '), ("Mit dem Handy scannen, am besten im gleichen WLAN.", "Das Handy wird vorbereitet ..."),
        ("f.src='kamera'", f"f.src='kamera.html?v={version}'"),
        ("$('cam').src='bild.jpg?'+Date.now()", "EasyDarts.bild($('cam'),'bild.jpg')"),
        ("$('oqr').src='qr.svg?online&'+Date.now()", "EasyDarts.qr($('oqr'),o.link)"))
    (ziel / "index.html").write_text(live, "utf-8")
    gast = ersetzen(live, ("const GAST=false", "const GAST=true"))
    (ziel / "gast.html").write_text(gast, "utf-8")
    (ziel / "fern.html").write_text(live, "utf-8")             # fuer das Handy, das den QR-Code scannt
    (ziel / "ferngast.html").write_text(gast, "utf-8")
    (ziel / "kamera.html").write_text(ersetzen(
        A.KAMERA, skripte("kamera"), ("</title>", passwort),
        ("PC nicht erreichbar. Läuft das Programm noch?", "Die Anzeige antwortet nicht. Ist EasyDarts dort noch offen?"),
        ("PC nicht erreichbar.", "Die Anzeige antwortet nicht.")), "utf-8")
    groessen = {f.name: f.stat().st_size for f in (ziel / "pyodide").iterdir()
                if f.suffix != ".mjs"}         # fuer den Ladescreen; Skripte laedt der Browser selbst
    (ziel / "groessen.json").write_text(json.dumps(groessen), "utf-8")
    (ziel / "version.txt").write_text(version, "utf-8")
    mb = sum(f.stat().st_size for f in ziel.rglob("*") if f.is_file()) / 1e6
    print(f"Fertig: {ziel} ({mb:.0f} MB)")


if __name__ == "__main__":
    bauen(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else WEB.parent / "_site")
