# RepousseStudio

Catalogue jewellery pattern stamps, give each one a serial number to laser-engrave,
and plan stamp patterns for a given gold wire width. Show the patterns to clients
full-screen.

## Quick start (Windows)

```bat
setup.bat      :: one time: creates .venv and installs pinned dependencies
run.bat        :: start the app
test.bat       :: run all unit tests
```

Linux/macOS: `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m repousse_studio`

## How it works

| Step | Where |
|---|---|
| Photo each stamp face, enter its size → serial (e.g. `R50-001`) is given. Engrave it. **Save & Next** for fast cataloguing. | Stamps tab (Ctrl+N, or drop photos on the page) |
| Enter wire width → Generate → pick a suggestion → numbered bench steps | Pattern Studio |
| Save, rename, export a PNG/PDF reference sheet | Saved Patterns |
| Full-screen showcase for clients (← → browse, Esc exit) | F11 |

| Photo → automatic cut-out of the stamp face, shape suggested from the outline; mirror option for photos of the steel face | Add Stamp dialog |
| Spacing **by outline** (default): shapes nest, e.g. triangles flipped up/down; or simple **by box** | Pattern Studio → Spacing |
| **✨ AI ideas**: Claude proposes patterns from your own stamps; every idea is checked before it is shown | Pattern Studio (needs a Claude API key in File → Settings) |
| Light / Dark / Follow Windows theme | View → Theme |

Photo tips: stamp face on plain black card (or white paper), even light, phone on a stand.
If the edge is not found, choose *Round / oval* or *Rectangle* outline in the dialog.

Serial format: `<Shape><Size>-<Seq>` — R round, S square, T triangle, O oval, D diamond, X other;
size = largest face dimension in 0.1 mm; seq = running number, never reused.

Data lives in `%LOCALAPPDATA%\RepousseStudio` (override with `REPOUSSE_DATA_DIR`).
Settings (theme, API key) are in `settings.json` in the same folder; the key can also come from `ANTHROPIC_API_KEY`.
Back up from **File → Back up library…**.

## Requirements and tests

* `docs/REQUIREMENTS.md` — numbered requirements.
* Every requirement has unit tests marked `@pytest.mark.req("REQ-xxx")`;
  `tests/test_traceability.py` fails if any requirement is untested.
* GitHub Actions runs everything on Windows and Ubuntu on every push / PR.

## Layout

```
repousse_studio/   core (no Qt): library.py serials.py generator.py geometry.py image_tools.py render.py ai.py settings.py demo.py
repousse_studio/ui Qt (PySide6) desktop UI
tests/             pytest + pytest-qt
```

The core has no Qt dependency so it can later sit behind a public web version.
