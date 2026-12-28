# AutoDart

- Jede Änderung kommt als Pull Request gegen `main`, nie direkt auf `main`. Dafür einen neuen Branch vom aktuellen `main` anlegen und den PR ohne Nachfrage öffnen.
- Alles auf `main` lädt sich innerhalb von etwa 30 Sekunden auf Flos PC (`auf_updates_achten` in `autodart.py`). `main` muss deshalb immer lauffähig sein.
- PR-Titel und Beschreibung auf Deutsch, in einfachen Worten: was sich beim Spielen ändert.
- Vor dem PR ausführen: `python tests/start.py` und `python tests/simulation.py 35 0 85` (auch mit `2` am Ende: wackelnde Kamera).
- Das Repository ist öffentlich: keine Spielstände, Zertifikate, Fotos aus der Wohnung oder persönlichen Daten einchecken.
