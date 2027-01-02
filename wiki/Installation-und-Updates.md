Diese Seite gilt für das Programm am PC. Die [Webversion](Webversion) braucht keine Installation.

## Starten

```
py autodart.py
```

Fehlende Pakete werden beim ersten Start installiert. Danach öffnet sich EasyDarts im Browser unter `http://localhost:8000`. Beendet wird das Programm mit Strg+C.

Das Programm heißt EasyDarts. Datei, Ordner und Projekt auf GitHub heißen weiter `autodart`.

## Updates

- EasyDarts sucht beim Start und danach alle 30 Sekunden nach einer neuen Version.
- Neu gestartet wird erst, wenn keine Darts stecken. Spielstand und Ausrichtung bleiben erhalten.
- Während einer Online-Verbindung wartet das Update.
- Dafür muss der Ordner mit GitHub verbunden sein. Ohne Verbindung läuft EasyDarts mit der vorhandenen Version.

## Startoptionen

| Option | Wirkung |
|---|---|
| `--kein-update` | sucht nicht nach neuen Versionen |
| `--kein-browser` | öffnet den Browser nicht von selbst |

## Was auf dem PC gespeichert wird

| Datei oder Ordner | Inhalt |
|---|---|
| `autodart_daten.json` | Spielstände, Rekorde und Rangliste |
| `autodart_daten_ausrichtung.json` | Ausrichtung der Kamera |
| `autodart_daten_bilder` | Bilder vor und nach den letzten 200 Würfen, dazu Ergebnis und Korrekturen |

Nichts davon wird zu GitHub hochgeladen. Alle Würfe gibt es als Tabelle (CSV) unter `http://localhost:8000/export.csv`.
