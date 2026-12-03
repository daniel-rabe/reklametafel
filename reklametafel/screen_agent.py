"""Bildschirm-Agent: schaltet Monitor/Fernseher wirklich an und aus.

Läuft in der Desktop-Sitzung des Pi (neben dem Kiosk-Browser), fragt alle
paar Sekunden beim Server nach dem gewünschten Zustand und setzt ihn um:

* HDMI-CEC (Fernseher): Standby bzw. Einschalten über cec-ctl.
* HDMI-Signal (Monitore): Ausgang ab- bzw. anschalten über wlr-randr
  (Wayland, Raspberry Pi OS ab Bookworm), xrandr (X11) oder vcgencmd
  (ältere Systeme). Ohne Signal gehen Monitore in den Standby-Modus und
  wachen auf, sobald das Signal zurückkommt.

Beide Wege werden versucht; was das Gerät nicht kann, ignoriert es. Mit
REKLAMETAFEL_SCREEN_METHOD=cec|hdmi|none lässt sich das einschränken.
Nur Standardbibliothek, damit der Agent ohne Abhängigkeiten läuft.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

POLL_SECONDS = 5


def log(msg: str) -> None:
    print(f"[bildschirm] {msg}", flush=True)


def run(cmd: list[str]) -> subprocess.CompletedProcess | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log(f"{cmd[0]} fehlgeschlagen: {exc}")
        return None


# ---------- HDMI-CEC ----------

def cec_device() -> str | None:
    for n in range(4):
        dev = f"/dev/cec{n}"
        if os.path.exists(dev):
            return dev
    return None


def cec(state: str) -> bool:
    dev = cec_device()
    if not dev or not shutil.which("cec-ctl"):
        return False
    # Als Abspielgerät anmelden (nötig, damit der TV Befehle annimmt).
    run(["cec-ctl", "-d", dev, "--playback", "--osd-name", "Reklametafel"])
    if state == "off":
        r = run(["cec-ctl", "-d", dev, "--to", "0", "--standby"])
    else:
        r = run(["cec-ctl", "-d", dev, "--to", "0", "--image-view-on"])
        run(["cec-ctl", "-d", dev, "--to", "0", "--active-source", "phys-addr=1.0.0.0"])
    return bool(r and r.returncode == 0)


# ---------- HDMI-Signal ----------

def wlr_outputs() -> list[str]:
    r = run(["wlr-randr"])
    if not r or r.returncode != 0:
        return []
    # Ausgabe-Zeilen beginnen ohne Einrückung mit dem Namen, z. B. "HDMI-A-1 ..."
    return [line.split()[0] for line in r.stdout.splitlines() if line and not line[0].isspace()]


def xrandr_outputs() -> list[str]:
    r = run(["xrandr", "--query"])
    if not r or r.returncode != 0:
        return []
    return re.findall(r"^(\S+) connected", r.stdout, flags=re.M)


def hdmi(state: str) -> bool:
    if os.environ.get("WAYLAND_DISPLAY"):
        outputs = wlr_outputs()
        if outputs:
            flag = "--off" if state == "off" else "--on"
            ok = True
            for out in outputs:
                r = run(["wlr-randr", "--output", out, flag])
                ok = ok and bool(r and r.returncode == 0)
            return ok
    if os.environ.get("DISPLAY"):
        outputs = xrandr_outputs()
        if outputs:
            flag = "--off" if state == "off" else "--auto"
            ok = True
            for out in outputs:
                r = run(["xrandr", "--output", out, flag])
                ok = ok and bool(r and r.returncode == 0)
            return ok
    r = run(["vcgencmd", "display_power", "0" if state == "off" else "1"])
    return bool(r and r.returncode == 0)


def apply(state: str, method: str) -> None:
    results = []
    # Beim Ausschalten erst CEC (braucht ggf. noch Signal), beim Einschalten erst HDMI.
    order = ["cec", "hdmi"] if state == "off" else ["hdmi", "cec"]
    for m in order:
        if method not in ("auto", m):
            continue
        ok = cec(state) if m == "cec" else hdmi(state)
        results.append(f"{m}={'ok' if ok else 'nicht verfügbar'}")
    log(f"Bildschirm {'aus' if state == 'off' else 'an'} ({', '.join(results) or 'nur Schwarzbild'})")


def fetch_state(url: str) -> str | None:
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return json.load(resp).get("state")
    except Exception:  # noqa: BLE001 - Server evtl. noch nicht da
        return None


def main() -> int:
    port = os.environ.get("REKLAMETAFEL_PORT", "8080")
    url = f"http://127.0.0.1:{port}/api/screen/state"
    method = os.environ.get("REKLAMETAFEL_SCREEN_METHOD", "auto")
    if method == "none":
        log("Schalten deaktiviert, nur Schwarzbild.")
        return 0
    current = None
    while True:
        state = fetch_state(url)
        if state in ("on", "off") and state != current:
            apply(state, method)
            current = state
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
