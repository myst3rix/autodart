"""Rechnet Averages nach: je Leg und ueber das ganze Spiel, mit Ueberwerfen, Fehlwurf und Siegwurf."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import autodart as A


def aufnahme(spiel, *felder):
    for f in felder:
        mult = {"T": 3, "D": 2}.get(f[0], 1)
        zahl = int(f.lstrip("TD"))
        spiel.wurf({"name": f, "punkte": mult * zahl, "mult": mult, "x": 0, "y": 0})


def averages(spiel):
    return [(p["average"], p["average_leg"]) for p in spiel.stand()["spieler"]]


with tempfile.TemporaryDirectory() as t:
    A.DATEN = Path(t) / "daten.json"
    s = A.Spiel()
    s.neu(["Flo", "Max"], 170, True)
    assert averages(s) == [(None, None)] * 2
    aufnahme(s, "T20"); assert averages(s)[0] == (180.0, 180.0)              # laufende Aufnahme: ein Dart
    aufnahme(s, "20"); s.weiter(); assert averages(s)[0] == (80.0, 80.0)     # Fehlwurf nicht gesehen: drei Darts
    aufnahme(s, "20", "20", "20"); s.weiter()
    assert s.stand()["spieler"][0]["finish"] is not None                     # Rest 90
    aufnahme(s, "T20", "T20"); s.weiter()                                    # ueberworfen: 0 Punkte, drei Darts
    assert averages(s) == [(40.0, 40.0), (60.0, 60.0)]
    aufnahme(s, "20", "20", "20"); s.weiter()
    aufnahme(s, "T18", "D18")                                                # Sieg mit dem achten Dart
    assert s.stand()["sieger"] == 0 and averages(s) == [(63.8, 63.8), (60.0, 60.0)]
    s.naechstes_leg()
    assert averages(s) == [(63.8, None), (60.0, None)]
    aufnahme(s, "20", "20", "1"); s.weiter()                                 # Max beginnt das zweite Leg
    assert averages(s) == [(63.8, None), (53.7, 41.0)] and s.stand()["leg_nr"] == 2
    s.neu(["Flo", "Max"], 501, True)
    assert averages(s) == [(None, None)] * 2                                 # neues Spiel, neuer Average
print("Averages stimmen")
