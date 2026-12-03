# Reklametafel

Eine Werbetafel für den Raspberry Pi: Ein Monitor oder alter Fernseher zeigt
Bilder und einseitige PDFs nacheinander an, jedes Element so lange wie
eingestellt. Gesteuert wird im lokalen Netz über den Browser.

## Stand

- [x] **Schritt 1: Player** – Vollbild-Anzeige, Playlist mit Dauer pro Element,
  PDF-Umwandlung beim Hinzufügen, IP-Anzeige beim Start, Änderungen erscheinen
  nach wenigen Sekunden ohne Neustart.
- [x] **Schritt 2: Steuerungsoberfläche** – Upload (auch mehrere Dateien und
  per Ziehen), Dauer pro Element, Reihenfolge per Ziehen oder Pfeilen,
  Pausieren, Löschen, Bildschirm-Zeitplan pro Wochentag und
  „Bildschirm jetzt aus/an“.
- [ ] **Schritt 3: Installation** – Installationsskript mit optionalem Passwort,
  lokaler Befehl zum Ändern oder Zurücksetzen des Passworts.

## Wie es funktioniert

- Ein kleiner Python-Webserver (`reklametafel/`) liefert den Player unter
  `/player` und die Playlist unter `/api/playlist` aus.
- Chromium läuft auf dem Pi im Kiosk-Modus (`deploy/start-kiosk.sh`) und zeigt
  `/player` im Vollbild.
- Inhalte und Einstellungen liegen nur auf dem Pi unter `/var/lib/reklametafel`
  (änderbar über `REKLAMETAFEL_DATA`), nie im Code-Verzeichnis.
- PDFs müssen genau eine Seite haben und werden beim Hinzufügen in ein
  hochauflösendes PNG umgewandelt (benötigt `poppler-utils`).

## Bildschirm an/aus

Der Zeitplan in der Steuerung legt pro Wochentag fest, wann die Tafel an ist.
Der Bildschirm-Agent (`reklametafel/screen_agent.py`) läuft neben dem
Kiosk-Browser und schaltet:

- **Fernseher** per HDMI-CEC in Standby und wieder an (`cec-ctl`, Paket `v4l-utils`),
- **Monitore** durch Abschalten des HDMI-Signals (`wlr-randr`, `xrandr` oder
  `vcgencmd`); der Monitor geht dann in Standby und wacht wieder auf, sobald das
  Signal zurückkommt.

Zusätzlich zeigt der Player Schwarz, solange der Bildschirm aus sein soll.
„Bildschirm jetzt aus/an“ gilt bis zum nächsten Wechsel laut Zeitplan.
Tipp: Falls ein Monitor nicht wieder aufwacht, im Monitormenü „Auto Power Off“
o. Ä. abschalten und den HDMI-Eingang fest einstellen.

## Zum Ausprobieren (bis das Installationsskript fertig ist)

```sh
sudo apt install poppler-utils chromium
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

export REKLAMETAFEL_DATA=$HOME/reklametafel-daten
.venv/bin/python -m reklametafel.cli hinzufuegen flyer.pdf --dauer 15
.venv/bin/python -m reklametafel.cli hinzufuegen angebot.jpg --dauer 10
.venv/bin/python -m reklametafel.cli liste

.venv/bin/python -m reklametafel        # Server: Steuerung auf http://<IP>:8080
./deploy/start-kiosk.sh                 # Player im Vollbild
```

## Tests

```sh
.venv/bin/pip install pytest
.venv/bin/python -m pytest
```
