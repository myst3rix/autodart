# AutoDart

Wertet eine Dartscheibe mit der Handykamera aus und zeigt den Spielstand live im Browser.

## Einrichten

```
py -m pip install -r requirements.txt
```

## Starten

```
py autodart.py
```

Die Live-Seite öffnet sich am PC. QR-Code mit dem Handy scannen (gleiches WLAN), Kamera starten
und bei leerer Scheibe die vier Punkte am Doppelring setzen. Handy fest aufstellen, 25 bis 45 Grad
seitlich versetzt.

## Aktualisieren

```
git pull
```

Danach das Programm neu starten. Spielstände (`autodart_daten.json`) bleiben auf dem PC.

## Erkennung testen

`py tests/simulation.py 35 0` prüft die Erkennung mit künstlichen Bildern (Winkel seitlich, Winkel hoch).
