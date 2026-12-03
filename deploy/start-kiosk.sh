#!/bin/sh
# Startet den Player im Vollbild. Wird beim Anmelden der Desktop-Sitzung
# auf dem Pi automatisch aufgerufen (siehe deploy/README).
URL="http://localhost:${REKLAMETAFEL_PORT:-8080}/player"

# Warten, bis der Server antwortet (max. 60 s).
i=0
while [ $i -lt 60 ]; do
  if curl -fs -o /dev/null "$URL"; then break; fi
  i=$((i + 1))
  sleep 1
done

# Bildschirm-Agent (schaltet Monitor/TV nach Zeitplan) im Hintergrund starten.
APP_DIR=${REKLAMETAFEL_DIR:-/opt/reklametafel}
( cd "$APP_DIR" && exec "$APP_DIR/.venv/bin/python" -m reklametafel.screen_agent ) &

BROWSER=$(command -v chromium || command -v chromium-browser)

exec "$BROWSER" \
  --kiosk "$URL" \
  --noerrdialogs \
  --disable-infobars \
  --disable-session-crashed-bubble \
  --disable-features=Translate \
  --no-first-run \
  --check-for-update-interval=31536000 \
  --password-store=basic \
  --autoplay-policy=no-user-gesture-required
