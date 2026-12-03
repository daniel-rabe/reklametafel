import pytest

from reklametafel import auth as auth_mod
from reklametafel.app import create_app
from reklametafel.auth import Auth
from reklametafel.cli import main as cli_main
from reklametafel.storage import Storage

LAN = {"REMOTE_ADDR": "192.168.1.50"}
LOCAL = {"REMOTE_ADDR": "127.0.0.1"}


@pytest.fixture
def setup(tmp_path):
    store = Storage(tmp_path / "data")
    app = create_app(store)
    return app, Auth(store.base)


def test_no_password_everything_open(setup):
    app, _ = setup
    c = app.test_client()
    assert c.get("/", environ_base=LAN).status_code == 200
    assert c.get("/api/items", environ_base=LAN).status_code == 200
    assert c.get("/login", environ_base=LAN).status_code == 302
    assert c.get("/api/session", environ_base=LAN).get_json() == {"password": False}


def test_password_required_from_lan(setup):
    app, auth = setup
    auth.set_password("geheim123")
    assert (auth.file.stat().st_mode & 0o777) == 0o600
    assert "geheim123" not in auth.file.read_text()

    c = app.test_client()
    r = c.get("/", environ_base=LAN)
    assert r.status_code == 302 and r.location.endswith("/login")
    assert c.get("/api/items", environ_base=LAN).status_code == 401
    assert c.get("/api/playlist", environ_base=LAN).status_code == 200  # /tafel braucht sie
    assert c.get("/login", environ_base=LAN).status_code == 200

    # Player auf dem Pi selbst (localhost) braucht keine Anmeldung.
    assert c.get("/api/playlist", environ_base=LOCAL).status_code == 200

    assert c.post("/login", json={"password": "falsch"}, environ_base=LAN).status_code == 401
    assert c.post("/login", json={"password": "geheim123"}, environ_base=LAN).status_code == 204
    assert c.get("/api/items", environ_base=LAN).status_code == 200
    assert c.get("/api/session", environ_base=LAN).get_json() == {"password": True}

    # Passwort auf dem Pi geändert -> alte Anmeldung ungültig.
    auth.set_password("neues-pw")
    assert c.get("/api/items", environ_base=LAN).status_code == 401

    # Kein Weg, das Passwort über das Web zu ändern.
    for path in ("/api/password", "/api/auth", "/passwort"):
        for method in (c.post, c.put):
            assert method(path, json={"password": "x"}, environ_base=LAN).status_code in (401, 302)


def test_logout(setup):
    app, auth = setup
    auth.set_password("geheim123")
    c = app.test_client()
    c.post("/login", json={"password": "geheim123"}, environ_base=LAN)
    assert c.post("/logout", environ_base=LAN).status_code == 204
    assert c.get("/api/items", environ_base=LAN).status_code == 401


def test_lockout_after_failed_attempts(setup, monkeypatch):
    app, auth = setup
    auth.set_password("geheim123")
    c = app.test_client()
    for _ in range(auth_mod.MAX_FAILS):
        assert c.post("/login", json={"password": "x"}, environ_base=LAN).status_code == 401
    r = c.post("/login", json={"password": "geheim123"}, environ_base=LAN)
    assert r.status_code == 429
    # Andere Adresse ist nicht betroffen.
    other = {"REMOTE_ADDR": "192.168.1.51"}
    assert c.post("/login", json={"password": "geheim123"}, environ_base=other).status_code == 204


def test_cli_password(tmp_path, monkeypatch):
    monkeypatch.setenv("REKLAMETAFEL_DATA", str(tmp_path))
    answers = iter(["abcd1234", "abcd1234"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))
    assert cli_main(["passwort"]) == 0
    assert Auth(tmp_path).check("abcd1234")

    answers = iter(["neu12345", "anders99"])
    assert cli_main(["passwort"]) == 1
    assert Auth(tmp_path).check("abcd1234")

    answers = iter(["abc", "abc"])
    assert cli_main(["passwort"]) == 1

    assert cli_main(["passwort", "--entfernen"]) == 0
    assert not Auth(tmp_path).enabled()


def test_tafel_view_public_but_control_protected(setup, tmp_path):
    from PIL import Image
    app, auth = setup
    store = app.config["STORAGE"]
    img = tmp_path / "a.png"
    Image.new("RGB", (10, 10), "red").save(img)
    item = store.add_file(img, "a.png", 7)
    auth.set_password("geheim123")
    c = app.test_client()
    r = c.get("/tafel", environ_base=LAN)
    assert r.status_code == 200 and b"player.js" in r.data
    assert c.get("/static/player.js", environ_base=LAN).status_code == 200
    play = c.get("/api/playlist", environ_base=LAN).get_json()
    assert play["items"][0]["duration"] == 7
    assert c.get(play["items"][0]["url"], environ_base=LAN).status_code == 200
    # Alles zum Ändern bleibt geschützt.
    assert c.get("/api/items", environ_base=LAN).status_code == 401
    assert c.patch(f"/api/items/{item['id']}", json={"duration": 1}, environ_base=LAN).status_code == 401
    assert c.delete(f"/api/items/{item['id']}", environ_base=LAN).status_code == 401
    assert c.post("/api/screen/manual", json={"state": "off"}, environ_base=LAN).status_code == 401
    assert c.get("/", environ_base=LAN).status_code == 302
