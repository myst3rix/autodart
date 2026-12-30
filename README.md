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

### Frontkamera

Mit „Mit Frontkamera starten“ (oder später „Zur Frontkamera“) schaut die Selfiekamera auf die Scheibe. Der Bildschirm
zeigt dann zu dir und du siehst Rest und Darts groß am Handy. „Ausrichten“ drücken und aus dem Bild gehen: Nach sechs
Sekunden richtet sich die Kamera von selbst aus, sobald die Scheibe frei zu sehen ist. Frontkameras sind oft unschärfer
als die Rückkamera. Stell das Handy dafür näher an die Scheibe.

## Average

Die Anzeige zeigt für jeden Spieler den Average (Punkte je drei Darts) über das ganze Spiel, ab dem zweiten Leg darunter
auch den des laufenden Legs. Links neben dem Namen steht der Weg zum Finish.

Der Rest bleibt während der Aufnahme stehen, klein darunter steht „danach 441“. Sobald du die Darts ziehst, zählt er
herunter.

## Online spielen

Auf der Live-Seite „Online spielen“ drücken und den QR-Code oder Link an einen Freund schicken. Er öffnet ihn im
Browser, gibt seinen Namen ein und richtet sein Handy auf seine eigene Scheibe. Installieren muss er nichts: Dein PC
wertet beide Kameras aus. Danach „Spiel einrichten“ drücken.

Der QR-Code erscheint erst, wenn der Link wirklich erreichbar ist. Cloudflare braucht dafür manchmal über 20 Minuten.

Die Verbindung läuft über einen kostenlosen Tunnel von Cloudflare (ohne Konto). Das Programm dafür wird beim ersten
Mal geladen (etwa 55 MB). Der Link gilt nur, bis du die Verbindung beendest, AutoDart schließt oder 30 Minuten
niemand verbunden war. Wer ihn hat, kann mitspielen, sieht aber nur die Runde und nicht deine Kamera. Bilder
vom Freund werden nicht gespeichert. Während einer Online-Verbindung wartet AutoDart mit Updates.

## Aktualisieren

Passiert von selbst: beim Start und alle 30 Sekunden im Betrieb. Neu gestartet wird erst, wenn keine
Darts stecken; Spielstand und Ausrichtung bleiben erhalten. Abschalten mit `--kein-update`. Spielstände (`autodart_daten.json`) bleiben auf dem PC.

Jede Änderung kommt als Pull Request und wird auf GitHub automatisch getestet. Sobald sie in `main`
übernommen ist, lädt AutoDart sie in den Ordner.

## Erkennung testen

`py tests/simulation.py 35 0` prüft die Erkennung mit künstlichen Bildern (Winkel seitlich, Winkel hoch).
Mit `py tests/simulation.py 35 0 85 2` wackelt die Kamera zusätzlich um etwa 2 Pixel je Wurf.

`py tests/online.py` spielt eine Online-Runde mit zwei künstlichen Kameras, ohne echten Tunnel.

## Erkennungsprotokoll

Zu jedem Wurf speichert AutoDart ein Bild davor und danach in `autodart_daten_bilder` (die letzten 200 Würfe),
dazu das Ergebnis und deine Korrekturen. Der Ordner bleibt auf dem PC und wird nicht zu GitHub hochgeladen.
