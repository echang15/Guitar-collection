"""Build a static "showcase" site of the collection for hosting on GitHub Pages.

The output is a zip with index.html, web-sized photos and thumbnails. Only fields
that are safe to show publicly are included; prices, values, serial numbers,
storage location, purchase source and archive notes never leave the app unless
an option below asks for them.
"""
import io
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path

from PIL import Image, ImageOps

from . import config, db, images

# Fields shown on the public page, in display order.
PUBLIC_FIELDS = [
    "guitar_type", "finish", "body_style", "country", "num_strings", "handedness",
    "body_wood", "top_wood", "neck_wood", "fretboard_wood", "pickups", "bridge",
    "scale_length", "weight", "condition", "modifications",
]
FULL_SIZE = 1600

README = """# {title}

A static showcase of my guitar collection, exported from my Guitar Collection app
on {today}.

## Publish on GitHub Pages

1. Create a new public repository on GitHub (for example `guitars`).
2. Upload everything in this folder to the root of the repository, keeping the
   `img/` folder and the `.nojekyll` file.
3. In the repository, open **Settings → Pages**, set **Source** to
   *Deploy from a branch*, pick `main` and `/ (root)`, and save.
4. After a minute the site is live at `https://<your-username>.github.io/<repo>/`.

To update it, export again and replace the files in the repository.
"""


def _web_image(path: Path) -> bytes:
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, "white")
        bg.paste(img, mask=img.getchannel("A"))
        img = bg
    img = img.convert("RGB")
    img.thumbnail((FULL_SIZE, FULL_SIZE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82, optimize=True, progressive=True)
    return buf.getvalue()


def _counts(values) -> list[dict]:
    return [{"label": k, "count": v}
            for k, v in sorted(Counter(values).items(), key=lambda kv: (-kv[1], str(kv[0])))]


def build(templates, *, title: str, subtitle: str, include_archived: bool,
          include_notes: bool, include_values: bool, max_photos: int) -> bytes:
    with db.get_conn() as conn:
        where = "" if include_archived else "WHERE status = 'current'"
        guitars = conn.execute(
            f"SELECT * FROM guitars {where}"
            " ORDER BY status, brand COLLATE NOCASE, model COLLATE NOCASE").fetchall()
        photos_by_guitar = {
            g["id"]: conn.execute(
                "SELECT * FROM photos WHERE guitar_id = ?"
                " ORDER BY is_primary DESC, sort_order, id", (g["id"],)).fetchall()
            for g in guitars
        }

    labels = {name: label for name, label, _ in db.FIELDS}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        items = []
        for g in guitars:
            pics = []
            for p in photos_by_guitar[g["id"]][:max_photos]:
                src = config.PHOTO_DIR / p["filename"]
                if not src.exists():
                    continue
                stem = Path(p["filename"]).stem
                zf.writestr(f"img/{stem}.jpg", _web_image(src))
                thumb = config.THUMB_DIR / images.thumb_name(p["filename"])
                if thumb.exists():
                    zf.write(thumb, f"img/thumbs/{stem}.jpg")
                else:
                    zf.writestr(f"img/thumbs/{stem}.jpg", _web_image(src))
                pics.append({"src": f"img/{stem}.jpg", "thumb": f"img/thumbs/{stem}.jpg",
                             "caption": p["caption"] or ""})
            specs = [{"label": labels[f], "value": str(g[f])}
                     for f in PUBLIC_FIELDS if g[f] not in (None, "")]
            item = {
                "id": g["id"], "brand": g["brand"], "model": g["model"], "year": g["year"],
                "type": g["guitar_type"] or "", "finish": g["finish"] or "",
                "archived": g["status"] == "archived", "specs": specs, "photos": pics,
            }
            if include_notes and g["notes"]:
                item["notes"] = g["notes"]
            if include_values and g["estimated_value"] is not None:
                item["value"] = g["estimated_value"]
            items.append(item)

        current = [i for i in items if not i["archived"]]
        years = sorted(i["year"] for i in current if i["year"])
        stats = {
            "guitars": len(current),
            "past": len(items) - len(current),
            "brands": len({i["brand"].casefold() for i in current}),
            "photos": sum(len(i["photos"]) for i in items),
            "oldest": years[0] if years else None,
            "newest": years[-1] if years else None,
        }
        if include_values:
            stats["value"] = sum(i.get("value") or 0 for i in current)
        charts = {
            "brands": _counts(i["brand"] for i in current),
            "types": _counts(i["type"] for i in current if i["type"]),
            "decades": sorted(_counts(f"{i['year'] // 10 * 10}s" for i in current if i["year"]),
                              key=lambda d: d["label"]),
        }
        data = {"title": title, "subtitle": subtitle, "generated": date.today().isoformat(),
                "stats": stats, "charts": charts, "guitars": items}

        html = templates.get_template("showcase.html").render(data=data, title=title)
        zf.writestr("index.html", html)
        zf.writestr(".nojekyll", "")
        zf.writestr("README.md", README.format(title=title, today=date.today().isoformat()))
    return buf.getvalue()
