# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A self-hosted guitar collection tracker: one FastAPI app with server-rendered Jinja2 pages, SQLite and Pillow, shipped as a single Docker container meant to run on a Synology NAS (Container Manager). All state lives in one data folder (`DATA_DIR`): `guitars.db`, `photos/` (originals) and `thumbs/` (regenerable JPEG thumbnails). There is no build step and no frontend framework: `app/static/app.js` only handles photo drag and drop and the gallery.

## Commands

```bash
pip install -r requirements-dev.txt          # app deps + pytest, httpx
uvicorn app.main:app --reload                # http://127.0.0.1:8000, data in ./data
pytest                                       # all tests
pytest tests/test_app.py::test_validation    # one test
docker compose up --build                    # container on http://localhost:8765
```

There is no linter or formatter configured.

## Architecture

- **`app/db.py` drives the data model.** `FIELDS` is the single list of editable guitar columns as `(column, label, input type)`, in form order. Everything else derives from it: the `CREATE TABLE` schema (column types come from `INT_FIELDS` / `MONEY_FIELDS`, everything else is TEXT), form rendering (`form.html` loops over `FIELDS`, which is a Jinja global along with `CHOICES` and `FIELD_MAP`), form parsing (`parse_guitar_form` in `main.py`), and the CSV export columns. `select` fields get their options from `CHOICES`.
- **Adding a field** = add it to `FIELDS` (plus `INT_FIELDS`/`MONEY_FIELDS`/`CHOICES` if relevant). `init_db()` runs on startup and `ALTER TABLE`s in any missing columns, which is the only migration mechanism; existing NAS databases rely on it, so don't rename or drop columns. If the field should be searchable or autocompleted, also add it to `SEARCH_COLUMNS` or the suggestions list in `form_page` (`main.py`).
- **Raw SQL with `sqlite3`**, no ORM. Use `with db.get_conn() as conn:`, which commits on exit. Foreign keys are on, so deleting a guitar cascades to its `photos` rows, but photo files on disk must be removed separately with `images.delete_files`.
- **`app/main.py`** holds all routes. Forms POST and then redirect with a 303 (`redirect()`); there is no JSON API apart from `/healthz`. Status is `current` or `archived`; archiving fills in `archived_date` if it's empty. Optional HTTP Basic auth is a middleware turned on by `APP_PASSWORD`, and `/healthz` is exempt for the Docker healthcheck.
- **`app/images.py`**: uploads are validated with Pillow. JPEG/PNG/WEBP/GIF are stored byte-for-byte under a UUID name; anything else (e.g. HEIC through `pillow-heif`) is converted to JPEG. Thumbnails are always `<stem>.jpg` in `thumbs/` (`thumb_name()`). Photos and thumbs are served through `StaticFiles` mounts named `photos` and `thumbs`.
- **My builds tab** (`/?mine=1`) shows guitars the owner built, matched by the `OWN_BRAND` brand (`"Kai"`, case-insensitive) in `main.py`.
- **Merge** (`POST /guitars/{id}/merge`) moves a duplicate's photos to the target guitar, fills the target's empty fields, joins notes and modifications, then deletes the duplicate's record. The photo files are kept.
- **Collages** (`/collages`) are photos showing several guitars, stored in the `collages` and `collage_tags` tables, separate from the per-guitar `photos` table. Their image files share the photos and thumbs folders. A tag links one guitar to one collage, optionally at an `x`/`y` spot given as 0–100% of the image. Tagging the same guitar again moves its tag (an upsert), and merging guitars moves tags as well. The click-to-tag behavior lives in `app/static/app.js`.
- **Showcase export** (`app/showcase.py`, `templates/showcase.html`) builds a zip containing a self-contained static site for GitHub Pages: `index.html` with the data embedded as JSON, web-sized photos and thumbnails, and `.nojekyll`. Only fields listed in `PUBLIC_FIELDS` are published. Notes, values and archived guitars are opt-in. Serial numbers, purchase details, storage location and archive notes must never be included, and `test_showcase_export` checks this. The live copy is the separate repo `echang15/guitars`.
- **`app/config.py`** reads env vars (`DATA_DIR`, `APP_USERNAME`, `APP_PASSWORD`, `MAX_UPLOAD_MB`) at import time. The default `DATA_DIR` is `./data`; the Dockerfile sets `/data`.

## Tests

`tests/test_app.py` uses FastAPI's `TestClient`. The `client` fixture monkeypatches the `config` paths to `tmp_path` **and** re-points the already-mounted `photos`/`thumbs` StaticFiles apps, because the mounts are created at import time. Keep that in mind if you add mounts or change how config is read. Test images are generated in memory with Pillow (`jpeg_bytes()`), and `add_guitar()` creates a guitar through the real form POST.

## Deployment notes

The container listens on 8000, and `docker-compose.yml` maps it to host port 8765 with `./data:/data`. Users update by replacing the files and rebuilding in Container Manager, so keep schema changes additive and the data folder layout stable. Keep the README's Synology instructions and configuration table up to date when you change env vars, ports or the data layout.
