"""Webserver der Reklametafel: Player, Steuerungsoberfläche und API."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from datetime import timedelta

from flask import Flask, abort, jsonify, redirect, request, send_from_directory, session

from .auth import Auth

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
    auth = Auth(store.base)
    app.config["AUTH"] = auth
    app.secret_key = auth.secret_key()
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    )

    # Ohne Anmeldung erreichbar: Anmeldeseite und die reine Anzeige unter
    # /tafel (zeigt nur, was ohnehin öffentlich auf der Tafel läuft; ändern
    # lässt sich darüber nichts).
    public = {"/login", "/tafel", "/static/player.js", "/api/playlist"}
    public_prefixes = ("/media/",)
    # Der Player läuft auf dem Pi selbst und fragt über localhost an.
    loopback = {"127.0.0.1", "::1"}

    def logged_in() -> bool:
        return session.get("pw") == auth.fingerprint()

    @app.before_request
    def require_login():
        if not auth.enabled() or request.path in public or request.path.startswith(public_prefixes):
            return None
        if request.remote_addr in loopback or logged_in():
            return None
        if request.path.startswith("/api/") or request.path.startswith("/media/"):
            return jsonify({"error": "Anmeldung nötig."}), 401
        return redirect("/login")

    @app.get("/login")
    def login_page():
        if not auth.enabled():
            return redirect("/")
        return send_from_directory(app.static_folder, "login.html")

    @app.post("/login")
    def login():
        addr = request.remote_addr or "?"
        wait = auth.locked_for(addr)
        if wait:
            return jsonify({"error": f"Zu viele Fehlversuche. Bitte {wait} Sekunden warten."}), 429
        password = (request.get_json(silent=True) or {}).get("password", "")
        ok = auth.check(password)
        auth.record(addr, ok)
        if not ok:
            return jsonify({"error": "Falsches Passwort."}), 401
        session.clear()
        session.permanent = True
        session["pw"] = auth.fingerprint()
        return "", 204

    @app.post("/logout")
    def logout():
        session.clear()
        return "", 204

    @app.get("/api/session")
    def session_info():
        return jsonify({"password": auth.enabled()})

    def error(msg: str, code: int = 400):
        return jsonify({"error": msg}), code

    # ---------- Seiten ----------

    @app.get("/")
    def control():
        return send_from_directory(app.static_folder, "control.html")

    @app.get("/tafel")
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
