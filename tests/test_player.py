import subprocess
from pathlib import Path

import pytest
from PIL import Image

from reklametafel.app import create_app
from reklametafel.storage import MediaError, Storage


def make_png(path: Path, color="red", size=(64, 32)) -> Path:
    Image.new("RGB", size, color).save(path)
    return path


def make_pdf(path: Path, pages: int) -> Path:
    imgs = [Image.new("RGB", (200, 280), c) for c in ["white", "blue", "green"][:pages]]
    imgs[0].save(path, save_all=True, append_images=imgs[1:])
    return path


@pytest.fixture
def store(tmp_path):
    return Storage(tmp_path / "data")


def test_add_image(store, tmp_path):
    item = store.add_file(make_png(tmp_path / "a.png"), "a.png", 15)
    assert item["kind"] == "image"
    assert item["duration"] == 15
    assert (store.media_dir / item["file"]).exists()
    assert store.load()["version"] == 1


def test_add_single_page_pdf_renders_png(store, tmp_path):
    item = store.add_file(make_pdf(tmp_path / "f.pdf", 1), "Flyer.pdf")
    out = store.media_dir / item["file"]
    assert item["kind"] == "pdf" and out.suffix == ".png"
    with Image.open(out) as img:
        assert max(img.size) == 3840


def test_multi_page_pdf_rejected(store, tmp_path):
    with pytest.raises(MediaError, match="einseitige"):
        store.add_file(make_pdf(tmp_path / "f.pdf", 2), "f.pdf")
    assert store.load()["items"] == []


def test_bad_files_rejected(store, tmp_path):
    txt = tmp_path / "x.txt"
    txt.write_text("hi")
    with pytest.raises(MediaError):
        store.add_file(txt, "x.txt")
    fake = tmp_path / "fake.png"
    fake.write_text("kein bild")
    with pytest.raises(MediaError):
        store.add_file(fake, "fake.png")


def test_duration_clamped(store, tmp_path):
    item = store.add_file(make_png(tmp_path / "a.png"), "a.png", 0)
    assert item["duration"] == 1


def test_playlist_api_skips_paused(store, tmp_path):
    a = store.add_file(make_png(tmp_path / "a.png"), "a.png", 5)
    b = store.add_file(make_png(tmp_path / "b.png", "blue"), "b.png", 7)
    data = store.load()
    data["items"][0]["enabled"] = False
    store._save(data)

    client = create_app(store).test_client()
    res = client.get("/api/playlist").get_json()
    assert [i["id"] for i in res["items"]] == [b["id"]]
    assert res["items"][0] == {"id": b["id"], "url": f"/media/{b['file']}", "duration": 7}

    assert client.get(f"/media/{a['file']}").status_code == 200
    assert client.get("/media/..%2Fplaylist.json").status_code == 404
    assert client.get("/player").status_code == 200
    assert "url" in client.get("/api/info").get_json()
