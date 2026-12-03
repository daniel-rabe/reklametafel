"""Optionales Passwort für die Steuerungsoberfläche.

Das Passwort wird nur als Hash im Datenordner des Pi gespeichert
(auth.json). Setzen, Ändern und Entfernen geht ausschließlich über den
lokalen Befehl auf dem Pi (``reklametafel passwort``), nicht über die
Weboberfläche.
"""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

MIN_LENGTH = 4
MAX_FAILS = 5          # Fehlversuche pro Adresse …
LOCK_SECONDS = 60      # … danach so lange gesperrt


class Auth:
    def __init__(self, base: Path):
        self.base = Path(base)
        self.file = self.base / "auth.json"
        self.secret_file = self.base / "secret_key"
        self._fails: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    # ---------- Passwort ----------

    def _load(self) -> dict:
        if not self.file.exists():
            return {}
        with self.file.open(encoding="utf-8") as f:
            return json.load(f)

    def password_hash(self) -> str | None:
        return self._load().get("hash")

    def enabled(self) -> bool:
        return bool(self.password_hash())

    def fingerprint(self) -> str | None:
        """Kurzer Wert, der sich bei jeder Passwortänderung ändert.

        Steht in der Sitzung; nach einer Änderung sind alle bisherigen
        Anmeldungen ungültig.
        """
        h = self.password_hash()
        return h[-16:] if h else None

    def set_password(self, password: str | None) -> None:
        if password is None:
            self.file.unlink(missing_ok=True)
            return
        if len(password) < MIN_LENGTH:
            raise ValueError(f"Das Passwort braucht mindestens {MIN_LENGTH} Zeichen.")
        data = {"hash": generate_password_hash(password)}
        tmp = self.file.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, self.file)

    def check(self, password: str) -> bool:
        h = self.password_hash()
        return bool(h) and check_password_hash(h, password or "")

    # ---------- Schutz vor Durchprobieren ----------

    def locked_for(self, addr: str) -> int:
        with self._lock:
            fails, since = self._fails.get(addr, (0, 0.0))
            if fails >= MAX_FAILS:
                left = int(since + LOCK_SECONDS - time.monotonic())
                if left > 0:
                    return left
                self._fails.pop(addr, None)
            return 0

    def record(self, addr: str, ok: bool) -> None:
        with self._lock:
            if ok:
                self._fails.pop(addr, None)
                return
            fails, _ = self._fails.get(addr, (0, 0.0))
            self._fails[addr] = (fails + 1, time.monotonic())

    # ---------- Sitzungsschlüssel ----------

    def secret_key(self) -> bytes:
        if self.secret_file.exists():
            return self.secret_file.read_bytes()
        key = secrets.token_bytes(32)
        fd = os.open(self.secret_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(key)
        return key
