import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "guitars.db")
    monkeypatch.setattr(config, "PHOTO_DIR", tmp_path / "photos")
    monkeypatch.setattr(config, "THUMB_DIR", tmp_path / "thumbs")
    config.ensure_dirs()
    from app import main
    # Re-point the static mounts at the temp dirs.
    for route in main.app.routes:
        if getattr(route, "name", None) == "photos":
            route.app.directory = str(config.PHOTO_DIR)
            route.app.all_directories = [str(config.PHOTO_DIR)]
        if getattr(route, "name", None) == "thumbs":
            route.app.directory = str(config.THUMB_DIR)
            route.app.all_directories = [str(config.THUMB_DIR)]
    with TestClient(main.app) as c:
        yield c


def jpeg_bytes(color="red", size=(1200, 800)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


def add_guitar(client, **overrides):
    data = {"brand": "Fender", "model": "Stratocaster", "year": "1965",
            "guitar_type": "Electric", "status": "current", "handedness": "Right",
            "purchase_price": "$1,500", "estimated_value": "25000"}
    data.update(overrides)
    r = client.post("/guitars", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1].split("?")[0])


def test_empty_index(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "No guitars found" in r.text


def test_create_and_view(client):
    gid = add_guitar(client)
    r = client.get(f"/guitars/{gid}")
    assert r.status_code == 200
    assert "1965 Fender Stratocaster" in r.text
    assert "$1,500" in r.text and "$25,000" in r.text
    assert "Stratocaster" in client.get("/").text


def test_validation(client):
    r = client.post("/guitars", data={"brand": "", "model": "X", "year": "abc"})
    assert r.status_code == 400
    assert "Brand is required" in r.text
    assert "Year must be a whole number" in r.text


def test_edit(client):
    gid = add_guitar(client)
    r = client.post(f"/guitars/{gid}", data={"brand": "Fender", "model": "Telecaster",
                                             "status": "current"}, follow_redirects=False)
    assert r.status_code == 303
    assert "Telecaster" in client.get(f"/guitars/{gid}").text
    assert "Edit guitar" in client.get(f"/guitars/{gid}/edit").text


def test_archive_and_restore(client):
    gid = add_guitar(client)
    client.post(f"/guitars/{gid}/archive")
    assert "Stratocaster" not in client.get("/?status=current").text
    assert "Stratocaster" in client.get("/?status=archived").text
    assert "Restore to current" in client.get(f"/guitars/{gid}").text
    client.post(f"/guitars/{gid}/restore")
    assert "Stratocaster" in client.get("/?status=current").text


def test_archive_via_form_sets_date(client):
    gid = add_guitar(client, status="archived", archive_reason="Sold")
    page = client.get(f"/guitars/{gid}").text
    assert "Sold" in page and "Archived" in page


def test_search_and_filters(client):
    add_guitar(client)
    add_guitar(client, brand="Gibson", model="Les Paul", guitar_type="Electric",
               serial_number="ABC123")
    add_guitar(client, brand="Martin", model="D-28", guitar_type="Acoustic")
    assert "Les Paul" in client.get("/?q=abc123").text
    assert "Stratocaster" not in client.get("/?q=abc123").text
    r = client.get("/?type=Acoustic")
    assert "D-28" in r.text and "Les Paul" not in r.text
    r = client.get("/?brand=gibson&view=table&sort=year_desc")
    assert "Les Paul" in r.text and "D-28" not in r.text


def test_my_builds_tab(client):
    add_guitar(client, brand="KAI", model="Strat")
    add_guitar(client, brand="Gibson", model="Les Paul")
    r = client.get("/?mine=1&view=table")
    assert "Strat" in r.text and "Les Paul" not in r.text
    assert "Les Paul" in client.get("/").text


def test_photo_upload_primary_and_delete(client):
    gid = add_guitar(client)
    files = [("photos", ("a.jpg", jpeg_bytes("red"), "image/jpeg")),
             ("photos", ("b.jpg", jpeg_bytes("blue"), "image/jpeg"))]
    r = client.post(f"/guitars/{gid}/photos", files=files, follow_redirects=False)
    assert r.status_code == 303 and "photo_error" not in r.headers["location"]

    from app import db
    with db.get_conn() as conn:
        photos = conn.execute("SELECT * FROM photos ORDER BY id").fetchall()
    assert [p["is_primary"] for p in photos] == [1, 0]
    assert client.get(f"/photos/{photos[0]['filename']}").status_code == 200
    thumb = client.get("/thumbs/" + photos[0]["filename"].rsplit(".", 1)[0] + ".jpg")
    assert thumb.status_code == 200
    assert max(Image.open(io.BytesIO(thumb.content)).size) <= 600

    client.post(f"/photo/{photos[1]['id']}/primary")
    client.post(f"/photo/{photos[1]['id']}/caption", data={"caption": "Headstock"})
    with db.get_conn() as conn:
        rows = conn.execute("SELECT id, is_primary, caption FROM photos ORDER BY id").fetchall()
    assert [r["is_primary"] for r in rows] == [0, 1]
    assert rows[1]["caption"] == "Headstock"

    client.post(f"/photo/{photos[1]['id']}/delete")
    with db.get_conn() as conn:
        rows = conn.execute("SELECT id, is_primary FROM photos").fetchall()
    assert len(rows) == 1 and rows[0]["is_primary"] == 1
    assert client.get(f"/photos/{photos[1]['filename']}").status_code == 404


def test_create_with_photo_and_png_alpha(client):
    buf = io.BytesIO()
    Image.new("RGBA", (300, 200), (0, 0, 255, 128)).save(buf, "PNG")
    r = client.post("/guitars", data={"brand": "PRS", "model": "Custom 24", "status": "current"},
                    files=[("photos", ("p.png", buf.getvalue(), "image/png"))],
                    follow_redirects=False)
    assert r.status_code == 303 and "photo_error" not in r.headers["location"]
    assert "/thumbs/" in client.get("/").text


def test_reject_non_image(client):
    gid = add_guitar(client)
    r = client.post(f"/guitars/{gid}/photos",
                    files=[("photos", ("x.jpg", b"not an image", "image/jpeg"))],
                    follow_redirects=False)
    assert "photo_error=1" in r.headers["location"]


def test_delete_guitar_removes_photos(client, tmp_path):
    gid = add_guitar(client)
    client.post(f"/guitars/{gid}/photos",
                files=[("photos", ("a.jpg", jpeg_bytes(), "image/jpeg"))])
    assert any((tmp_path / "photos").iterdir())
    client.post(f"/guitars/{gid}/delete")
    assert client.get(f"/guitars/{gid}").status_code == 404
    assert not any((tmp_path / "photos").iterdir())
    assert not any((tmp_path / "thumbs").iterdir())


def test_merge_guitars(client, tmp_path):
    keep = add_guitar(client, serial_number="", notes="Keep notes", finish="")
    dupe = add_guitar(client, serial_number="SN42", notes="Dupe notes", finish="Sunburst",
                      model="Strat (dupe)")
    client.post(f"/guitars/{keep}/photos",
                files=[("photos", ("a.jpg", jpeg_bytes("red"), "image/jpeg"))])
    client.post(f"/guitars/{dupe}/photos",
                files=[("photos", ("b.jpg", jpeg_bytes("blue"), "image/jpeg")),
                       ("photos", ("c.jpg", jpeg_bytes("green"), "image/jpeg"))])

    assert "Merge this guitar into" in client.get(f"/guitars/{dupe}").text
    r = client.post(f"/guitars/{dupe}/merge", data={"target_id": str(keep)},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/guitars/{keep}"
    assert client.get(f"/guitars/{dupe}").status_code == 404

    from app import db
    with db.get_conn() as conn:
        g = conn.execute("SELECT * FROM guitars WHERE id = ?", (keep,)).fetchone()
        photos = conn.execute("SELECT * FROM photos WHERE guitar_id = ? ORDER BY sort_order",
                              (keep,)).fetchall()
    assert g["model"] == "Stratocaster"          # existing values win
    assert g["serial_number"] == "SN42" and g["finish"] == "Sunburst"  # blanks filled
    assert g["notes"] == "Keep notes\n\nDupe notes"
    assert len(photos) == 3 and sum(p["is_primary"] for p in photos) == 1
    assert photos[0]["original_name"] == "a.jpg" and photos[0]["is_primary"] == 1
    assert len(list((tmp_path / "photos").iterdir())) == 3   # files kept


def test_merge_rejects_self_and_missing(client):
    gid = add_guitar(client)
    assert client.post(f"/guitars/{gid}/merge", data={"target_id": str(gid)}).status_code == 400
    assert client.post(f"/guitars/{gid}/merge", data={"target_id": ""}).status_code == 400
    assert client.post(f"/guitars/{gid}/merge", data={"target_id": "999"}).status_code == 404
    assert client.get(f"/guitars/{gid}").status_code == 200


def test_showcase_export(client):
    import json
    import re
    import zipfile

    gid = add_guitar(client, serial_number="SECRET-SN", storage_location="Closet safe",
                     purchased_from="Some Shop", notes="Private note", finish="Sunburst")
    client.post(f"/guitars/{gid}/photos",
                files=[("photos", ("a.png", jpeg_bytes(size=(2400, 1600)), "image/jpeg"))])
    add_guitar(client, brand="Gibson", model="Les Paul", status="archived",
               archive_notes="Sold to Bob for $900")

    assert "Showcase for friends" in client.get("/export/showcase").text
    r = client.get("/export/showcase.zip?title=Eric%27s+Guitars")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = zf.namelist()
    assert {"index.html", ".nojekyll", "README.md"} <= set(names)
    html = zf.read("index.html").decode()
    for secret in ("SECRET-SN", "Closet safe", "Some Shop", "Private note", "1500",
                   "25000", "Les Paul", "Bob"):
        assert secret not in html
    data = json.loads(re.search(r'id="data" type="application/json">(.*?)</script>',
                                html, re.S).group(1))
    assert data["title"] == "Eric's Guitars" and data["stats"]["guitars"] == 1
    photo = data["guitars"][0]["photos"][0]
    assert photo["src"] in names and photo["thumb"] in names
    assert max(Image.open(io.BytesIO(zf.read(photo["src"]))).size) <= 1600

    r = client.get("/export/showcase.zip?archived=true&notes=true&values=true")
    html = zipfile.ZipFile(io.BytesIO(r.content)).read("index.html").decode()
    assert "Les Paul" in html and "Private note" in html and "25000" in html
    assert "SECRET-SN" not in html and "Bob" not in html


def upload_collage(client, color="red"):
    r = client.post("/collages", files=[("photos", ("wall.jpg", jpeg_bytes(color), "image/jpeg"))],
                    follow_redirects=False)
    assert r.status_code == 303
    return int(r.headers["location"].rsplit("/", 1)[1])


def test_collage_tagging(client, tmp_path):
    strat = add_guitar(client)
    lp = add_guitar(client, brand="Gibson", model="Les Paul")
    cid = upload_collage(client)
    assert "No guitars tagged" in client.get("/collages").text

    r = client.post(f"/collages/{cid}/tags", data={"guitar_id": str(strat), "x": "25.5", "y": "140"},
                    follow_redirects=False)
    assert r.status_code == 303
    client.post(f"/collages/{cid}/tags", data={"guitar_id": str(lp)})  # no spot marked
    page = client.get(f"/collages/{cid}?guitar={strat}").text
    assert "left: 25.5%; top: 100.0%" in page          # clamped to the image
    assert "is-highlight" in page and "no spot marked" in page
    assert "2 guitars tagged" in client.get("/collages").text

    # Tagging the same guitar again moves its tag instead of duplicating it.
    client.post(f"/collages/{cid}/tags", data={"guitar_id": str(strat), "x": "60", "y": "40"})
    from app import db
    with db.get_conn() as conn:
        rows = conn.execute("SELECT guitar_id, x, y FROM collage_tags ORDER BY guitar_id").fetchall()
    assert [tuple(r) for r in rows] == [(strat, 60.0, 40.0), (lp, None, None)]

    detail = client.get(f"/guitars/{strat}").text
    assert "Appears in collages" in detail and f"/collages/{cid}?guitar={strat}" in detail

    client.post(f"/collages/{cid}/tags/{lp}/delete")
    client.post(f"/collages/{cid}/caption", data={"caption": "Wall 2022"})
    page = client.get(f"/collages/{cid}").text
    tagged_list = page.split('class="tag-list"')[1].split("Tag without marking a spot")[0]
    assert "Les Paul" not in tagged_list and "Stratocaster" in tagged_list and "Wall 2022" in page
    assert "1 guitar tagged" in client.get("/collages?untagged=").text
    assert "No untagged collages" in client.get("/collages?untagged=1").text

    # Deleting the guitar drops its tags; deleting the collage removes its files.
    client.post(f"/guitars/{strat}/delete")
    with db.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM collage_tags").fetchone()[0] == 0
    client.post(f"/collages/{cid}/delete")
    assert client.get(f"/collages/{cid}").status_code == 404
    assert not any((tmp_path / "photos").iterdir()) and not any((tmp_path / "thumbs").iterdir())


def test_collage_tag_errors(client):
    gid = add_guitar(client)
    cid = upload_collage(client)
    assert client.post(f"/collages/{cid}/tags", data={"guitar_id": ""}).status_code == 400
    assert client.post(f"/collages/{cid}/tags", data={"guitar_id": "999"}).status_code == 404
    assert client.post(f"/collages/999/tags", data={"guitar_id": str(gid)}).status_code == 404
    r = client.post("/collages", files=[("photos", ("x.jpg", b"nope", "image/jpeg"))],
                    follow_redirects=False)
    assert "upload_error=1" in r.headers["location"]


def test_merge_moves_collage_tags(client):
    keep = add_guitar(client)
    dupe = add_guitar(client, model="Strat dupe")
    both, only_dupe = upload_collage(client, "red"), upload_collage(client, "blue")
    for cid in (both, only_dupe):
        client.post(f"/collages/{cid}/tags", data={"guitar_id": str(dupe), "x": "10", "y": "10"})
    client.post(f"/collages/{both}/tags", data={"guitar_id": str(keep), "x": "50", "y": "50"})
    client.post(f"/guitars/{dupe}/merge", data={"target_id": str(keep)})
    from app import db
    with db.get_conn() as conn:
        rows = conn.execute("SELECT collage_id, guitar_id, x FROM collage_tags ORDER BY collage_id").fetchall()
    assert [tuple(r) for r in rows] == [(both, keep, 50.0), (only_dupe, keep, 10.0)]


def test_bulk_delete_guitar_photos(client, tmp_path):
    gid = add_guitar(client)
    other = add_guitar(client, model="Other")
    client.post(f"/guitars/{gid}/photos", files=[
        ("photos", (f"{c}.jpg", jpeg_bytes(c), "image/jpeg")) for c in ("red", "green", "blue")])
    client.post(f"/guitars/{other}/photos", files=[("photos", ("o.jpg", jpeg_bytes(), "image/jpeg"))])
    from app import db
    with db.get_conn() as conn:
        mine = [r["id"] for r in conn.execute(
            "SELECT id FROM photos WHERE guitar_id = ? ORDER BY id", (gid,))]
        theirs = conn.execute("SELECT id FROM photos WHERE guitar_id = ?", (other,)).fetchone()[0]
    assert "Delete selected" in client.get(f"/guitars/{gid}").text

    # Delete the main photo and one other; a photo of another guitar in the list is ignored.
    r = client.post(f"/guitars/{gid}/photos/delete",
                    data={"photo_ids": [str(mine[0]), str(mine[1]), str(theirs), "junk"]},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/guitars/{gid}"
    with db.get_conn() as conn:
        rows = conn.execute("SELECT id, guitar_id, is_primary FROM photos ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [(mine[2], gid, 1), (theirs, other, 1)]
    assert len(list((tmp_path / "photos").iterdir())) == 2
    assert len(list((tmp_path / "thumbs").iterdir())) == 2

    # Nothing selected is harmless.
    assert client.post(f"/guitars/{gid}/photos/delete", data={}).status_code == 200


def test_bulk_delete_collages(client, tmp_path):
    gid = add_guitar(client)
    ids = [upload_collage(client, c) for c in ("red", "green", "blue")]
    client.post(f"/collages/{ids[0]}/tags", data={"guitar_id": str(gid), "x": "5", "y": "5"})
    assert "Delete selected" in client.get("/collages").text
    r = client.post("/collages/delete", data={"collage_ids": [str(ids[0]), str(ids[1])]},
                    follow_redirects=False)
    assert r.status_code == 303
    assert client.get(f"/collages/{ids[0]}").status_code == 404
    assert client.get(f"/collages/{ids[2]}").status_code == 200
    assert client.get(f"/guitars/{gid}").status_code == 200          # guitar kept
    assert "Appears in collages" not in client.get(f"/guitars/{gid}").text
    assert len(list((tmp_path / "photos").iterdir())) == 1


def test_csv_export(client):
    add_guitar(client)
    r = client.get("/export.csv")
    assert r.status_code == 200
    assert r.text.splitlines()[0].startswith("id,brand,model,year")
    assert "Stratocaster" in r.text


def test_basic_auth(client, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "APP_PASSWORD", "secret")
    assert client.get("/").status_code == 401
    assert client.get("/healthz").status_code == 200
    assert client.get("/", auth=("admin", "wrong")).status_code == 401
    assert client.get("/", auth=("admin", "secret")).status_code == 200
