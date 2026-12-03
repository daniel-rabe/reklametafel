# Reklametafel

Eine Werbetafel für den Raspberry Pi: Ein Monitor oder alter Fernseher zeigt
Bilder und einseitige PDFs nacheinander an, jedes Element so lange wie
eingestellt. Gesteuert wird im lokalen Netz über den Browser.

## Stand

- [x] **Schritt 1: Player** – Vollbild-Anzeige, Playlist mit Dauer pro Element,
  PDF-Umwandlung beim Hinzufügen, IP-Anzeige beim Start, Änderungen erscheinen
  nach wenigen Sekunden ohne Neustart.
- [ ] **Schritt 2: Steuerungsoberfläche** – Upload, Dauer, Reihenfolge,
  Pausieren, Bildschirm-Zeitpläne und „Bildschirm jetzt aus/an“.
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

## Zum Ausprobieren (bis die Weboberfläche fertig ist)

```sh
sudo apt install poppler-utils chromium
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

export REKLAMETAFEL_DATA=$HOME/reklametafel-daten
.venv/bin/python -m reklametafel.cli hinzufuegen flyer.pdf --dauer 15
.venv/bin/python -m reklametafel.cli hinzufuegen angebot.jpg --dauer 10
.venv/bin/python -m reklametafel.cli liste

.venv/bin/python -m reklametafel        # Server auf Port 8080
./deploy/start-kiosk.sh                 # Player im Vollbild
```

## Tests

```sh
.venv/bin/pip install pytest
.venv/bin/python -m pytest
```
