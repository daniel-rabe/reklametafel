import io
from datetime import datetime, timedelta

import pytest
from PIL import Image

from reklametafel.app import create_app
from reklametafel.screen import ScreenControl, next_change, scheduled_state
from reklametafel.storage import Storage


def png_bytes(color="red"):
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), color).save(buf, "PNG")
    buf.seek(0)
    return buf


def pdf_bytes(pages=1):
    buf = io.BytesIO()
    imgs = [Image.new("RGB", (100, 140), "white") for _ in range(pages)]
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:])
    buf.seek(0)
    return buf


@pytest.fixture
def client(tmp_path):
    return create_app(Storage(tmp_path / "data")).test_client()


def upload(client, *files, duration=12):
    data = {"files": list(files), "duration": str(duration)}
    return client.post("/api/items", data=data, content_type="multipart/form-data")


def test_upload_edit_reorder_delete(client):
    res = upload(client, (png_bytes(), "a.png"), (pdf_bytes(), "flyer.pdf"), (pdf_bytes(3), "lang.pdf"))
    body = res.get_json()
    assert res.status_code == 201
    assert [i["name"] for i in body["added"]] == ["a.png", "flyer.pdf"]
    assert len(body["errors"]) == 1 and "einseitige" in body["errors"][0]
    a, f = body["added"]
    assert a["duration"] == 12

    assert client.patch(f"/api/items/{a['id']}", json={"duration": 30, "enabled": False}).status_code == 200
    assert client.put("/api/order", json={"ids": [f["id"], a["id"]]}).status_code == 204
    assert client.put("/api/order", json={"ids": [f["id"]]}).status_code == 409

    items = client.get("/api/items").get_json()["items"]
    assert [i["id"] for i in items] == [f["id"], a["id"]]
    assert items[1]["duration"] == 30 and items[1]["enabled"] is False

    play = client.get("/api/playlist").get_json()
    assert [i["id"] for i in play["items"]] == [f["id"]]
    assert play["screen"] == "on"

    assert client.delete(f"/api/items/{a['id']}").status_code == 204
    assert client.get(f"/media/{a['file']}").status_code == 404
    assert client.delete("/api/items/gibtsnicht").status_code == 404
    assert client.get("/").status_code == 200


def test_upload_without_files(client):
    assert client.post("/api/items", data={}, content_type="multipart/form-data").status_code == 400


def week(on="08:00", off="20:00", active=True):
    return {"enabled": True, "days": [{"on": on, "off": off, "active": active} for _ in range(7)]}


def at(day, hhmm):
    # 2026-12-07 ist ein Montag
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 12, 7 + day, h, m)


def test_schedule_basic():
    s = week()
    assert scheduled_state(s, at(0, "07:59")) == "off"
    assert scheduled_state(s, at(0, "08:00")) == "on"
    assert scheduled_state(s, at(0, "19:59")) == "on"
    assert scheduled_state(s, at(0, "20:00")) == "off"
    assert next_change(s, at(0, "12:00")) == at(0, "20:00")
    assert scheduled_state({"enabled": False, "days": s["days"]}, at(0, "03:00")) == "on"


def test_schedule_over_midnight_and_inactive_day():
    s = week("18:00", "02:00")
    s["days"][6]["active"] = False  # Sonntag aus
    assert scheduled_state(s, at(0, "17:00")) == "off"
    assert scheduled_state(s, at(0, "23:00")) == "on"
    assert scheduled_state(s, at(1, "01:30")) == "on"  # Dienstag früh, Fenster vom Montag
    assert scheduled_state(s, at(1, "02:00")) == "off"
    assert scheduled_state(s, at(6, "20:00")) == "off"  # Sonntag inaktiv
    assert scheduled_state(s, at(6, "01:00")) == "on"   # Rest vom Samstag


def test_manual_override_until_next_change(tmp_path):
    sc = ScreenControl(tmp_path)
    sc.set_schedule(week())
    sc.set_manual("off", now=at(0, "10:00"))
    assert sc.status(at(0, "10:05"))["state"] == "off"
    assert sc.status(at(0, "10:05"))["manual"] is True
    # Um 20:00 wechselt der Zeitplan auf "aus" -> manuelles Schalten endet.
    st = sc.status(at(0, "20:01"))
    assert st["state"] == "off" and st["manual"] is False
    # Am nächsten Morgen wieder normal an.
    assert sc.status(at(1, "08:01"))["state"] == "on"


def test_manual_without_schedule_persists(tmp_path):
    sc = ScreenControl(tmp_path)
    sc.set_manual("off")
    assert sc.status()["state"] == "off"
    sc.set_manual("on")
    assert sc.status()["state"] == "on"


def test_schedule_api_validation(client):
    bad = week()
    bad["days"][2]["on"] = "25:00"
    res = client.put("/api/screen/schedule", json=bad)
    assert res.status_code == 400 and "Uhrzeit" in res.get_json()["error"]
    assert client.put("/api/screen/schedule", json={"enabled": True, "days": []}).status_code == 400
    assert client.put("/api/screen/schedule", json=week("00:00", "00:01")).status_code == 200
    assert client.post("/api/screen/manual", json={"state": "kaputt"}).status_code == 400
    assert client.post("/api/screen/manual", json={"state": "off"}).get_json()["state"] == "off"
    assert client.get("/api/screen/state").get_json() == {"state": "off"}
    assert client.get("/api/playlist").get_json()["screen"] == "off"
