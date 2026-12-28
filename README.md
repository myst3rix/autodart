# AutoDart

Wertet eine Dartscheibe mit der Handykamera aus und zeigt den Spielstand live im Browser.

## Starten

```
py autodart.py
```

Fehlende Pakete werden beim ersten Start installiert.

Die Live-Seite öffnet sich am PC. QR-Code mit dem Handy scannen (gleiches WLAN) und Kamera starten.
Handy fest aufstellen, 25 bis 45 Grad seitlich versetzt. Heranzoomen (Regler oder zwei Finger), bis die
Scheibe das Bild füllt. Sie wird automatisch erkannt: Liegt das Raster auf den Drähten und stimmen die
Zahlen, „Raster passt“ drücken. Verrutscht die Kamera später bei leerer Scheibe, richtet sich das
Programm selbst neu aus.

## Aktualisieren

Passiert von selbst: beim Start und alle 30 Sekunden im Betrieb. Neu gestartet wird erst, wenn keine
Darts stecken; Spielstand und Ausrichtung bleiben erhalten. Abschalten mit `--kein-update`. Spielstände (`autodart_daten.json`) bleiben auf dem PC.

Jede Änderung kommt als Pull Request und wird auf GitHub automatisch getestet. Sobald sie in `main`
übernommen ist, lädt AutoDart sie in den Ordner.

## Erkennung testen

`py tests/simulation.py 35 0` prüft die Erkennung mit künstlichen Bildern (Winkel seitlich, Winkel hoch).
Mit `py tests/simulation.py 35 0 85 2` wackelt die Kamera zusätzlich um etwa 2 Pixel je Wurf.

## Erkennungsprotokoll

Zu jedem Wurf speichert AutoDart ein Bild davor und danach in `autodart_daten_bilder` (die letzten 200 Würfe),
dazu das Ergebnis und deine Korrekturen. Der Ordner bleibt auf dem PC und wird nicht zu GitHub hochgeladen.
