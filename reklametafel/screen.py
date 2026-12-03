"""Bildschirm-Zeitplan: wann soll die Tafel an oder aus sein?

Der Server entscheidet hier nur, welcher Zustand gewünscht ist. Das
eigentliche Ein- und Ausschalten übernimmt der Bildschirm-Agent in der
Desktop-Sitzung des Pi (reklametafel/screen_agent.py), weil nur dort die
Rechte für HDMI und HDMI-CEC vorhanden sind. Zusätzlich zeigt der Player
Schwarz, solange der Bildschirm aus sein soll.

Zeitplan: pro Wochentag (0 = Montag … 6 = Sonntag) ein Zeitfenster, in
dem der Bildschirm an ist. Liegt "aus" vor "an" (z. B. 18:00 bis 02:00),
läuft das Fenster über Mitternacht.

Manuelles Schalten ("jetzt aus/an") gilt bis zum nächsten Wechsel laut
Zeitplan. Ist der Zeitplan abgeschaltet, gilt es, bis man wieder schaltet.
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, time, timedelta
from pathlib import Path

TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
DAY_NAMES = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def default_settings() -> dict:
    return {
        "schedule": {
            "enabled": False,
            "days": [{"active": True, "on": "08:00", "off": "20:00"} for _ in range(7)],
        },
        "override": None,  # {"state": "on"|"off", "scheduled_at_set": "on"|"off"}
    }


class ScheduleError(ValueError):
    pass


def _parse(t: str) -> time:
    m = TIME_RE.match(t or "")
    if not m:
        raise ScheduleError(f"Ungültige Uhrzeit: {t!r} (Format HH:MM)")
    return time(int(m.group(1)), int(m.group(2)))


def validate_schedule(schedule: dict) -> dict:
    days = schedule.get("days")
    if not isinstance(days, list) or len(days) != 7:
        raise ScheduleError("Der Zeitplan braucht genau 7 Wochentage.")
    clean = []
    for n, day in enumerate(days):
        on, off = str(day.get("on", "")), str(day.get("off", ""))
        _parse(on)
        _parse(off)
        if on == off and day.get("active", True):
            raise ScheduleError(f"{DAY_NAMES[n]}: An- und Ausschaltzeit sind gleich.")
        clean.append({"active": bool(day.get("active", True)), "on": on, "off": off})
    return {"enabled": bool(schedule.get("enabled")), "days": clean}


def scheduled_state(schedule: dict, now: datetime) -> str:
    """'on' oder 'off' laut Zeitplan zum Zeitpunkt now."""
    if not schedule.get("enabled"):
        return "on"
    days = schedule["days"]
    t = now.time()
    today = days[now.weekday()]
    yesterday = days[(now.weekday() - 1) % 7]

    # Fenster von gestern, das über Mitternacht in heute hineinreicht.
    if yesterday["active"]:
        y_on, y_off = _parse(yesterday["on"]), _parse(yesterday["off"])
        if y_off < y_on and t < y_off:
            return "on"
    if today["active"]:
        on, off = _parse(today["on"]), _parse(today["off"])
        if on < off:
            if on <= t < off:
                return "on"
        elif t >= on:  # über Mitternacht, heutiger Teil
            return "on"
    return "off"


def next_change(schedule: dict, now: datetime) -> datetime | None:
    """Zeitpunkt des nächsten Wechsels laut Zeitplan (minutengenau)."""
    if not schedule.get("enabled"):
        return None
    current = scheduled_state(schedule, now)
    probe = now.replace(second=0, microsecond=0)
    for _ in range(8 * 24 * 60):
        probe += timedelta(minutes=1)
        if scheduled_state(schedule, probe) != current:
            return probe
    return None


class ScreenControl:
    def __init__(self, base: Path):
        self.file = Path(base) / "settings.json"
        self._lock = threading.Lock()

    def load(self) -> dict:
        settings = default_settings()
        if self.file.exists():
            with self.file.open(encoding="utf-8") as f:
                stored = json.load(f)
            settings.update({k: stored[k] for k in ("schedule", "override") if k in stored})
        return settings

    def _save(self, settings: dict) -> None:
        tmp = self.file.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.file)

    def status(self, now: datetime | None = None) -> dict:
        now = now or datetime.now()
        with self._lock:
            settings = self.load()
            scheduled = scheduled_state(settings["schedule"], now)
            override = settings["override"]
            # Manuelles Schalten endet, sobald der Zeitplan selbst wechselt.
            if override and settings["schedule"]["enabled"] and override.get("scheduled_at_set") != scheduled:
                settings["override"] = override = None
                self._save(settings)
        state = override["state"] if override else scheduled
        nxt = next_change(settings["schedule"], now)
        return {
            "state": state,
            "scheduled": scheduled,
            "manual": override is not None,
            "next_change": nxt.strftime("%Y-%m-%dT%H:%M") if nxt else None,
            "schedule": settings["schedule"],
        }

    def set_schedule(self, schedule: dict) -> None:
        clean = validate_schedule(schedule)
        with self._lock:
            settings = self.load()
            settings["schedule"] = clean
            settings["override"] = None
            self._save(settings)

    def set_manual(self, state: str | None, now: datetime | None = None) -> None:
        if state not in ("on", "off", None):
            raise ScheduleError("Zustand muss 'on', 'off' oder leer sein.")
        now = now or datetime.now()
        with self._lock:
            settings = self.load()
            scheduled = scheduled_state(settings["schedule"], now)
            if state is None or (state == scheduled and settings["schedule"]["enabled"]):
                settings["override"] = None
            else:
                settings["override"] = {"state": state, "scheduled_at_set": scheduled}
            self._save(settings)
