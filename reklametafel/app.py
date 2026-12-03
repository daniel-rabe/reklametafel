"""Webserver der Reklametafel: liefert den Player und die Playlist aus."""

from __future__ import annotations

import os

from flask import Flask, abort, jsonify, send_from_directory

from .netinfo import local_ip
from .storage import Storage


def create_app(storage: Storage | None = None) -> Flask:
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    store = storage or Storage()
    app.config["STORAGE"] = store

    @app.get("/player")
    def player():
        return send_from_directory(app.static_folder, "player.html")

    @app.get("/api/playlist")
    def playlist():
        data = store.load()
        items = [
            {"id": i["id"], "url": f"/media/{i['file']}", "duration": i["duration"]}
            for i in data["items"]
            if i.get("enabled", True)
        ]
        return jsonify({"version": data["version"], "items": items})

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

    return app
