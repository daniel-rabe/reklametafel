"""Webserver der Reklametafel: Player, Steuerungsoberfläche und API."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

from .netinfo import local_ip
from .screen import ScheduleError, ScreenControl
from .storage import DEFAULT_DURATION, MediaError, Storage

MAX_UPLOAD_MB = 100


def create_app(storage: Storage | None = None) -> Flask:
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
    store = storage or Storage()
    screen = ScreenControl(store.base)
    app.config["STORAGE"] = store
    app.config["SCREEN"] = screen

    def error(msg: str, code: int = 400):
        return jsonify({"error": msg}), code

    # ---------- Seiten ----------

    @app.get("/")
    def control():
        return send_from_directory(app.static_folder, "control.html")

    @app.get("/player")
    def player():
        return send_from_directory(app.static_folder, "player.html")

    # ---------- Player ----------

    @app.get("/api/playlist")
    def playlist():
        data = store.load()
        items = [
            {"id": i["id"], "url": f"/media/{i['file']}", "duration": i["duration"]}
            for i in data["items"]
            if i.get("enabled", True)
        ]
        return jsonify({
            "version": data["version"],
            "items": items,
            "screen": screen.status()["state"],
        })

    @app.get("/api/info")
    def info():
        port = int(os.environ.get("REKLAMETAFEL_PORT", "8080"))
        ip = local_ip()
        url = None
        if ip:
            url = f"http://{ip}" if port == 80 else f"http://{ip}:{port}"
        return jsonify({"ip": ip, "url": url})

    @app.get("/media/<path:filename>")
    def media(filename: str):
        if "/" in filename or filename.startswith("."):
            abort(404)
        resp = send_from_directory(store.media_dir, filename)
        # Dateinamen sind eindeutig und ändern sich nie -> lange cachen.
        resp.cache_control.max_age = 86400
        return resp

    # ---------- Elemente ----------

    @app.get("/api/items")
    def list_items():
        data = store.load()
        items = [dict(i, url=f"/media/{i['file']}") for i in data["items"]]
        return jsonify({"version": data["version"], "items": items})

    @app.post("/api/items")
    def upload():
        files = request.files.getlist("files")
        if not files:
            return error("Keine Datei ausgewählt.")
        duration = request.form.get("duration", DEFAULT_DURATION)
        added, errors = [], []
        for f in files:
            name = Path(f.filename or "datei").name
            with tempfile.NamedTemporaryFile(suffix=Path(name).suffix) as tmp:
                f.save(tmp.name)
                try:
                    added.append(store.add_file(Path(tmp.name), name, duration))
                except MediaError as exc:
                    errors.append(f"{name}: {exc}")
        status = 201 if added else 400
        return jsonify({"added": added, "errors": errors}), status

    @app.patch("/api/items/<item_id>")
    def update_item(item_id: str):
        changes = request.get_json(silent=True) or {}
        try:
            return jsonify(store.update_item(item_id, changes))
        except KeyError:
            return error("Element nicht gefunden.", 404)

    @app.delete("/api/items/<item_id>")
    def delete_item(item_id: str):
        try:
            store.delete_item(item_id)
        except KeyError:
            return error("Element nicht gefunden.", 404)
        return "", 204

    @app.put("/api/order")
    def reorder():
        ids = (request.get_json(silent=True) or {}).get("ids")
        if not isinstance(ids, list):
            return error("Liste 'ids' fehlt.")
        try:
            store.reorder([str(i) for i in ids])
        except MediaError as exc:
            return error(str(exc), 409)
        return "", 204

    # ---------- Bildschirm ----------

    @app.get("/api/screen")
    def screen_status():
        return jsonify(screen.status())

    @app.get("/api/screen/state")
    def screen_state():
        return jsonify({"state": screen.status()["state"]})

    @app.put("/api/screen/schedule")
    def screen_schedule():
        try:
            screen.set_schedule(request.get_json(silent=True) or {})
        except ScheduleError as exc:
            return error(str(exc))
        return jsonify(screen.status())

    @app.post("/api/screen/manual")
    def screen_manual():
        state = (request.get_json(silent=True) or {}).get("state")
        try:
            screen.set_manual(state)
        except ScheduleError as exc:
            return error(str(exc))
        return jsonify(screen.status())

    @app.errorhandler(413)
    def too_large(_):
        return error(f"Datei zu groß (maximal {MAX_UPLOAD_MB} MB).", 413)

    return app
