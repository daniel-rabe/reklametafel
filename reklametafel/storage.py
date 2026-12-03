"""Playlist und Mediendateien auf dem Pi verwalten.

Alle Daten liegen in einem Datenordner (Standard: /var/lib/reklametafel),
niemals im Code-Verzeichnis. So landen keine Inhalte im Git-Repo.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from PIL import Image

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
PDF_EXTENSIONS = {".pdf"}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | PDF_EXTENSIONS

DEFAULT_DURATION = 10  # Sekunden
MIN_DURATION = 1
MAX_DURATION = 24 * 60 * 60

# Auflösung, mit der PDF-Seiten gerendert werden. Die längere Seite wird
# auf diese Pixelzahl skaliert, das reicht auch für 4K-Bildschirme.
PDF_RENDER_LONG_EDGE = 3840


class MediaError(ValueError):
    """Datei kann nicht als Element übernommen werden."""


def data_dir() -> Path:
    return Path(os.environ.get("REKLAMETAFEL_DATA", "/var/lib/reklametafel"))


class Storage:
    def __init__(self, base: Path | None = None):
        self.base = Path(base) if base else data_dir()
        self.media_dir = self.base / "media"
        self.playlist_file = self.base / "playlist.json"
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    # ---------- Playlist ----------

    def load(self) -> dict:
        if not self.playlist_file.exists():
            return {"version": 0, "items": []}
        with self.playlist_file.open(encoding="utf-8") as f:
            data = json.load(f)
        data.setdefault("version", 0)
        data.setdefault("items", [])
        return data

    def _save(self, data: dict) -> dict:
        data["version"] = int(data.get("version", 0)) + 1
        tmp = self.playlist_file.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.playlist_file)
        return data

    def active_items(self) -> list[dict]:
        return [i for i in self.load()["items"] if i.get("enabled", True)]

    # ---------- Elemente ----------

    def add_file(self, src: Path, original_name: str, duration: int = DEFAULT_DURATION) -> dict:
        """Übernimmt ein Bild oder eine einseitige PDF als neues Element."""
        ext = Path(original_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise MediaError(f"Dateityp {ext or '(ohne Endung)'} wird nicht unterstützt.")

        item_id = uuid.uuid4().hex[:12]
        if ext in PDF_EXTENSIONS:
            filename = f"{item_id}.png"
            render_pdf_first_page(src, self.media_dir / filename)
            kind = "pdf"
        else:
            verify_image(src)
            filename = f"{item_id}{ext}"
            shutil.copyfile(src, self.media_dir / filename)
            kind = "image"

        item = {
            "id": item_id,
            "name": Path(original_name).name,
            "file": filename,
            "kind": kind,
            "duration": clamp_duration(duration),
            "enabled": True,
        }
        with self._lock:
            data = self.load()
            data["items"].append(item)
            self._save(data)
        return item

    def update_item(self, item_id: str, changes: dict) -> dict:
        with self._lock:
            data = self.load()
            item = _find(data, item_id)
            if "duration" in changes:
                item["duration"] = clamp_duration(changes["duration"])
            if "enabled" in changes:
                item["enabled"] = bool(changes["enabled"])
            if "name" in changes:
                name = str(changes["name"]).strip()[:200]
                if name:
                    item["name"] = name
            self._save(data)
            return item

    def delete_item(self, item_id: str) -> None:
        with self._lock:
            data = self.load()
            item = _find(data, item_id)
            data["items"].remove(item)
            self._save(data)
        (self.media_dir / item["file"]).unlink(missing_ok=True)

    def reorder(self, ids: list[str]) -> None:
        with self._lock:
            data = self.load()
            by_id = {i["id"]: i for i in data["items"]}
            if sorted(ids) != sorted(by_id):
                raise MediaError("Die Reihenfolge passt nicht zur aktuellen Liste.")
            data["items"] = [by_id[i] for i in ids]
            self._save(data)


def _find(data: dict, item_id: str) -> dict:
    for item in data["items"]:
        if item["id"] == item_id:
            return item
    raise KeyError(item_id)


def clamp_duration(value) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        return DEFAULT_DURATION
    return max(MIN_DURATION, min(MAX_DURATION, value))


def verify_image(path: Path) -> None:
    try:
        with Image.open(path) as img:
            img.verify()
    except Exception as exc:  # noqa: BLE001 - Pillow wirft viele Typen
        raise MediaError("Die Datei ist kein gültiges Bild.") from exc


def pdf_page_count(path: Path) -> int:
    result = subprocess.run(
        ["pdfinfo", str(path)], capture_output=True, text=True, timeout=30
    )
    if result.returncode != 0:
        raise MediaError("Die PDF-Datei konnte nicht gelesen werden.")
    for line in result.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":", 1)[1])
    raise MediaError("Die PDF-Datei konnte nicht gelesen werden.")


def render_pdf_first_page(src: Path, dest: Path) -> None:
    """Rendert die (einzige) Seite einer PDF als PNG."""
    pages = pdf_page_count(src)
    if pages != 1:
        raise MediaError(f"Nur einseitige PDFs sind erlaubt (diese hat {pages} Seiten).")
    with tempfile.TemporaryDirectory() as tmp:
        out_base = Path(tmp) / "page"
        result = subprocess.run(
            [
                "pdftoppm", "-png", "-singlefile", "-f", "1", "-l", "1",
                "-scale-to", str(PDF_RENDER_LONG_EDGE),
                str(src), str(out_base),
            ],
            capture_output=True, text=True, timeout=120,
        )
        rendered = out_base.with_suffix(".png")
        if result.returncode != 0 or not rendered.exists():
            raise MediaError("Die PDF-Datei konnte nicht umgewandelt werden.")
        shutil.move(rendered, dest)
