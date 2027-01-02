# EasyDarts

Wertet eine Dartscheibe mit der Handykamera aus und zeigt den Spielstand live im Browser.

Alle Funktionen und Neuerungen stehen im [Wiki](https://github.com/myst3rix/autodart/wiki).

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

Nach dem Ausrichten zeigt das Handy das Menü von EasyDarts, die Erkennung läuft dort unsichtbar weiter. Du kannst am Handy
also Spielmodus und Spieler wählen und Darts korrigieren, der große Bildschirm zieht mit. Lass EasyDarts am Handy offen und
das Display an. Die Kamera stellst du unter „Kamera einstellen“ nach.

### Webcam am Laptop oder PC

Statt des Handys geht auch eine Webcam am selben Gerät. Auf der Startseite „Webcam einrichten“ anklicken, Webcam starten
und „Raster passt“ drücken. Danach schließt sich das Fenster und die Erkennung läuft unsichtbar im selben Tab weiter, auch
wenn du in einen anderen Tab wechselst. Der Tab mit EasyDarts muss offen bleiben.

Die Ausrichtung musst du nur einmal machen. Beim nächsten Öffnen startet die Webcam von selbst und EasyDarts prüft, ob die
Scheibe noch an derselben Stelle ist. Nur wenn sie woanders ist, fragt es nach. Dafür muss der Browser die Kamera dauerhaft
erlauben. Unter dem Livebild kannst du die Kamera einstellen oder ausschalten.

Hängen mehrere Kameras am PC, lässt sich beim Einrichten die richtige auswählen. Steht man dabei selbst im Bild, hilft
„Mit Selbstauslöser ausrichten“.

### Frontkamera

Mit „Mit Frontkamera starten“ (oder später „Zur Frontkamera“) schaut die Selfiekamera auf die Scheibe. Der Bildschirm
zeigt dann zu dir und du siehst Rest und Darts groß am Handy. „Ausrichten“ drücken und aus dem Bild gehen: Nach sechs
Sekunden richtet sich die Kamera von selbst aus, sobald die Scheibe frei zu sehen ist. Frontkameras sind oft unschärfer
als die Rückkamera. Stell das Handy dafür näher an die Scheibe.

## Average

Die Anzeige zeigt für jeden Spieler den Average (Punkte je drei Darts) über das ganze Spiel, ab dem zweiten Leg darunter
auch den des laufenden Legs. Ist ein Finish möglich, fährt links neben dem Namen der Wurfweg heraus, und das nächste Feld
leuchtet auf der Scheibe.

Der Rest bleibt während der Aufnahme stehen, klein darunter steht „danach 441“. Sobald du die Darts ziehst, zählt er
herunter.

## Darty, der Sprachassistent

Unten rechts sitzt Darty, ein Dartpfeil mit lächelndem Gesicht. Anklicken, „Gespräch starten“ drücken und einen Satz sagen:

- „Dart 2 war Triple 20“, „20 statt 5“, „Dart 3 ging daneben“: korrigiert einen Wurf. Das geht auch noch, wenn die Darts
  schon gezogen sind, bis der nächste Spieler wirft. Hat die Kamera den dritten Dart übersehen, lässt er sich so nachtragen.
- „Nächster Spieler“, „Letzten Dart zurücknehmen“, „Triple 20 eintragen“, „Wie steht es?“
- „Starte 501 mit Anna und Ben“, „301 ohne Doppel, 3 Legs“, „Starte Highscore“, „Menü“, „Kamera einrichten“, „Raster passt“:
  steuert den Rest der App. Bevor ein laufendes Spiel oder eine Online-Verbindung endet, fragt Darty nach.
- „Hilfe“ zeigt Beispiele, „Danke“ schließt das Fenster.

Stimme, Tempo und Tonhöhe und ob er laut antwortet, stellst du auf seiner eigenen Seite ein: „Einstellungen“ in seinem Fenster oder „Darty einstellen“ auf der Startseite.

Auf „Hey Darty“ reagiert er auch ohne Klick, wenn du das einmal einschaltest (Knopf neben Darty oder Haken in seinen Einstellungen): „Hey Darty, Dart 2 war
Triple 20“, oder nach „Hey Darty“ den Ton abwarten und dann sprechen. Das gilt je Gerät. Das Mikrofon bleibt dann an, solange
EasyDarts zu sehen ist, in einem verdeckten Tab pausiert es. Das gekoppelte Handy hört nie dauernd zu, damit nicht zwei antworten.

Das Fenster zeigt euer Gespräch wie in einem Chat, deine Worte laufen beim Sprechen mit.
Darty antwortet laut und schließt sich nach einer Korrektur oder wenn du nichts mehr sagst. Das Zuhören übernimmt der Browser, und nur solange Darty offen ist oder „Hey Darty“
eingeschaltet ist. Ohne deutsches Sprachpaket im Browser wird das Gesprochene je nach Browser an dessen Anbieter geschickt. Kann der Browser keine Sprache erkennen oder
ist das Mikrofon gesperrt, lässt sich der Satz eintippen.

## Startseite und Modi

Beim Öffnen wählst du auf der Startseite, was du spielen willst. Über „Menü“ kommst du aus jedem Spiel dorthin zurück,
das laufende Spiel bleibt erhalten („Weiterspielen“). Im Hintergrund läuft ein 9-Darter in Dauerschleife. Er lässt sich
anhalten, den Jubel gibt es auf Wunsch auch mit Ton.

- **Online Modus:** gegen einen Freund an seiner eigenen Scheibe (siehe unten).
- **Offline Modus:** 1 bis 8 Spieler an dieser Scheibe, mit oder ohne feste Zahl an Legs zum Sieg.
- **Trainingsgames:** „Rund um die Uhr“ (1 bis 20, dann Bull), „Doppel-Training“ (Bob's 27) und „Highscore“
  (zehn Aufnahmen). EasyDarts merkt sich deinen Rekord je Spiel. Highscore beginnt nach der zehnten Aufnahme von selbst
  neu, sobald du die Darts ziehst.
- **Ranked Mode:** zwei Spieler, 501 mit Doppel aus. Der Sieger des Matches holt sich Wertungspunkte vom Verlierer
  (Elo, Start bei 1000). Stufen: Bronze, Silber ab 950, Gold ab 1050, Platin ab 1150, Diamant ab 1250. Ein Spieler wird
  an seinem Namen erkannt, abgebrochene Matches zählen nicht. Die Rangliste liegt nur auf deinem PC.

## Online spielen

Auf der Startseite „Online Modus“ wählen und den QR-Code oder Link an einen Freund schicken. Er öffnet ihn im
Browser, gibt seinen Namen ein und richtet sein Handy auf seine eigene Scheibe. Installieren muss er nichts: Dein PC
wertet beide Kameras aus. Danach „Spiel starten“ drücken. Ist er verbunden, geht auch Ranked online.

Der QR-Code erscheint erst, wenn der Link wirklich erreichbar ist. Cloudflare braucht dafür manchmal über 20 Minuten.

Die Verbindung läuft über einen kostenlosen Tunnel von Cloudflare (ohne Konto). Das Programm dafür wird beim ersten
Mal geladen (etwa 55 MB). Der Link gilt nur, bis du die Verbindung beendest, EasyDarts schließt oder 30 Minuten
niemand verbunden war. Wer ihn hat, kann mitspielen, sieht aber nur die Runde und nicht deine Kamera. Bilder
vom Freund werden nicht gespeichert. Während einer Online-Verbindung wartet EasyDarts mit Updates.

## Webversion für Freunde

Unter https://myst3rix.github.io/autodart/ läuft EasyDarts komplett im Browser, ohne Installation und ohne deinen PC.
Die Seite auf einem Laptop oder Tablet öffnen und den QR-Code mit dem Handy scannen, das auf die Scheibe schaut. Es geht
auch mit einem Gerät allein („Webcam einrichten“ oder „Kamera dieses Geräts einrichten“). Beim ersten Öffnen lädt die Seite etwa 25 MB.

Jedes Gerät fragt beim ersten Öffnen nach einem Passwort und merkt es sich dann. Es hält Besucher ab, schützt aber nichts Geheimes,
denn der Code ist öffentlich. Im Repository steht nur der Hash, wie man ihn ändert, steht oben in `web/passwort.js`.

Die Erkennung ist dieselbe wie im Programm. Kamerabilder gehen direkt vom Handy zur Anzeige und werden nicht gespeichert.
Beide Geräte finden sich über den kostenlosen Vermittler von PeerJS, der keine Bilder sieht. Spielstände und Rangliste
liegen nur im Browser des jeweiligen Geräts.

Der Online Modus geht dort auch: „Online Modus“ wählen und QR-Code oder Link an einen Freund schicken. Die beiden Browser
verbinden sich direkt, ohne Tunnel und Wartezeit. Jeder wertet seine eigene Kamera aus, übertragen werden nur die Würfe.
Der Spielstand liegt bei dem, der eingeladen hat. Lädt er die Seite neu, geht die Runde weiter.

Liegt noch eine alte Fassung im Zwischenspeicher des Browsers, lädt sich die Seite beim Öffnen von selbst neu.

Die Seite entsteht bei jeder Änderung an `main` neu (`.github/workflows/webseite.yml`). Selbst bauen und testen:
`py web/bauen.py`, dann `py tests/webseite.py` (mit `handy` oder `online` am Ende auch die
Verbindung zwischen zwei Geräten, siehe Kopf der Datei).

## Aktualisieren

Passiert von selbst: beim Start und alle 30 Sekunden im Betrieb. Neu gestartet wird erst, wenn keine
Darts stecken; Spielstand und Ausrichtung bleiben erhalten. Abschalten mit `--kein-update`. Spielstände (`autodart_daten.json`) bleiben auf dem PC.

Jede Änderung kommt als Pull Request und wird auf GitHub automatisch getestet. Sobald sie in `main`
übernommen ist, lädt EasyDarts sie in den Ordner.

## Erkennung testen

`py tests/simulation.py 35 0` prüft die Erkennung mit künstlichen Bildern (Winkel seitlich, Winkel hoch).
Mit `py tests/simulation.py 35 0 85 2` wackelt die Kamera zusätzlich um etwa 2 Pixel je Wurf.

`py tests/online.py` spielt eine Online-Runde mit zwei künstlichen Kameras, ohne echten Tunnel.

`py tests/webcam.py` richtet eine künstliche Webcam auf der Startseite ein und spielt, während der Tab verdeckt ist. Danach
prüft es, ob die Ausrichtung nach Neuladen und Neustart erhalten bleibt.

## Erkennungsprotokoll

Zu jedem Wurf speichert EasyDarts ein Bild davor und danach in `autodart_daten_bilder` (die letzten 200 Würfe),
dazu das Ergebnis und deine Korrekturen. Der Ordner bleibt auf dem PC und wird nicht zu GitHub hochgeladen.
