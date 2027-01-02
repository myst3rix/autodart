# EasyDarts

Das Programm heißt seit Dezember 2026 EasyDarts. Datei, Ordner und Repository heißen weiter `autodart`, weil Start und Updates auf Flos PC daran hängen.

- Jede Änderung kommt als Pull Request gegen `main`, nie direkt auf `main`. Dafür einen neuen Branch vom aktuellen `main` anlegen und den PR ohne Nachfrage öffnen.
- Alles auf `main` lädt sich innerhalb von etwa 30 Sekunden auf Flos PC (`auf_updates_achten` in `autodart.py`). `main` muss deshalb immer lauffähig sein.
- PR-Titel und Beschreibung auf Deutsch, in einfachen Worten: was sich beim Spielen ändert.
- Vor dem PR ausführen: `python tests/start.py` und `python tests/simulation.py 35 0 85` (auch mit `2` am Ende: wackelnde Kamera).
- Das Repository ist öffentlich: keine Spielstände, Zertifikate, Fotos aus der Wohnung oder persönlichen Daten einchecken.
- Ändert sich etwas beim Spielen, im selben PR die passende Seite in `wiki/` anpassen und oben in `wiki/Was-ist-neu.md` eine Zeile ergänzen. Nach dem Mergen überträgt `.github/workflows/wiki.yml` den Ordner ins GitHub-Wiki.
