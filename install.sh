#!/usr/bin/env bash
# Installiert die Reklametafel auf einem Raspberry Pi
# (Raspberry Pi OS mit Desktop, Bookworm oder neuer).
#
#   git clone https://github.com/daniel-rabe/reklametafel.git
#   cd reklametafel
#   sudo ./install.sh
#
# Das Skript kann gefahrlos erneut ausgeführt werden (z. B. für Updates).
# Inhalte, Zeitplan und Passwort bleiben dabei erhalten.
set -euo pipefail

APP_DIR=/opt/reklametafel
DATA_DIR=/var/lib/reklametafel
SERVICE_USER=reklametafel
PORT=80
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

say()  { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mHinweis:\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31mFehler:\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "Bitte mit sudo starten: sudo ./install.sh"

# Desktop-Benutzer, in dessen Sitzung der Vollbild-Player läuft.
DESKTOP_USER="${SUDO_USER:-}"
if [ -z "$DESKTOP_USER" ] || [ "$DESKTOP_USER" = root ]; then
  DESKTOP_USER="$(getent passwd 1000 | cut -d: -f1 || true)"
fi
[ -n "$DESKTOP_USER" ] || die "Kein Desktop-Benutzer gefunden. Bitte als normaler Benutzer mit sudo starten."
DESKTOP_HOME="$(getent passwd "$DESKTOP_USER" | cut -d: -f6)"

say "Pakete installieren"
apt-get update -qq
BROWSER_PKG=chromium
apt-cache show chromium >/dev/null 2>&1 || BROWSER_PKG=chromium-browser
apt-get install -y -qq python3 python3-venv poppler-utils curl "$BROWSER_PKG" v4l-utils
# wlr-randr schaltet unter Wayland das HDMI-Signal ab (nicht überall verfügbar).
apt-get install -y -qq wlr-randr 2>/dev/null || warn "wlr-randr nicht verfügbar, Monitor-Standby nutzt dann xrandr/vcgencmd."

say "Benutzer und Ordner anlegen"
id "$SERVICE_USER" >/dev/null 2>&1 || useradd --system --home "$DATA_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
install -d -m 750 -o "$SERVICE_USER" -g "$SERVICE_USER" "$DATA_DIR"
# HDMI-CEC braucht Zugriff auf /dev/cec* (Gruppe video).
usermod -aG video "$DESKTOP_USER"

say "Programm nach $APP_DIR kopieren"
install -d "$APP_DIR"
rm -rf "$APP_DIR/reklametafel" "$APP_DIR/deploy"
cp -r "$SRC_DIR/reklametafel" "$SRC_DIR/deploy" "$SRC_DIR/requirements.txt" "$APP_DIR/"
find "$APP_DIR" -name __pycache__ -prune -exec rm -rf {} +
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -q --upgrade pip
"$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
chmod 755 "$APP_DIR/deploy/start-kiosk.sh"

say "Befehl 'reklametafel' einrichten"
cat > /usr/local/bin/reklametafel <<EOF
#!/bin/sh
# Lokale Verwaltung der Reklametafel, z. B.: sudo reklametafel passwort
if [ "\$(id -u)" -ne 0 ]; then
  echo "Bitte mit sudo ausführen: sudo reklametafel \$*" >&2
  exit 1
fi
cd /
exec runuser -u $SERVICE_USER -- env REKLAMETAFEL_DATA=$DATA_DIR \\
  PYTHONPATH=$APP_DIR $APP_DIR/.venv/bin/python -m reklametafel.cli "\$@"
EOF
chmod 755 /usr/local/bin/reklametafel

say "Passwort für die Steuerung (optional)"
if [ -f "$DATA_DIR/auth.json" ]; then
  echo "Es ist bereits ein Passwort gesetzt. Ändern mit: sudo reklametafel passwort"
elif [ -t 0 ]; then
  read -r -p "Soll die Steuerung mit einem Passwort geschützt werden? [j/N] " answer
  case "$answer" in
    [jJyY]*) /usr/local/bin/reklametafel passwort || warn "Kein Passwort gesetzt." ;;
    *) echo "Kein Passwort. Später setzen mit: sudo reklametafel passwort" ;;
  esac
fi

say "Webserver als Dienst einrichten"
sed -e "s/^Environment=REKLAMETAFEL_PORT=.*/Environment=REKLAMETAFEL_PORT=$PORT/" \
  "$APP_DIR/deploy/reklametafel.service" > /etc/systemd/system/reklametafel.service
systemctl daemon-reload
systemctl enable --now reklametafel.service
systemctl restart reklametafel.service

say "Vollbild-Player beim Anmelden starten"
AUTOSTART_DIR="$DESKTOP_HOME/.config/autostart"
install -d -o "$DESKTOP_USER" -g "$DESKTOP_USER" "$DESKTOP_HOME/.config" "$AUTOSTART_DIR"
cat > "$AUTOSTART_DIR/reklametafel.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Reklametafel
Exec=env REKLAMETAFEL_PORT=$PORT REKLAMETAFEL_DIR=$APP_DIR $APP_DIR/deploy/start-kiosk.sh
X-GNOME-Autostart-enabled=true
EOF
chown "$DESKTOP_USER:$DESKTOP_USER" "$AUTOSTART_DIR/reklametafel.desktop"

if command -v raspi-config >/dev/null 2>&1; then
  say "Automatische Anmeldung am Desktop und Bildschirmschoner aus"
  raspi-config nonint do_boot_behaviour B4 || warn "Automatische Anmeldung konnte nicht gesetzt werden."
  raspi-config nonint do_blanking 1 || warn "Bildschirmschoner konnte nicht abgeschaltet werden."
else
  warn "raspi-config fehlt: Bitte automatische Desktop-Anmeldung und 'Screen Blanking: aus' selbst einstellen."
fi

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
say "Fertig!"
echo "Steuerung im Browser: http://${IP:-<IP-des-Pi>}"
echo "Nach einem Neustart zeigt die Tafel den Player im Vollbild: sudo reboot"
echo "Passwort ändern oder entfernen: sudo reklametafel passwort [--entfernen]"
