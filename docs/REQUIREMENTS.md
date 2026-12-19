# RepousseStudio — Requirements

Each requirement has an ID. Every ID must be covered by at least one unit test
marked `@pytest.mark.req("REQ-xxx")`. `tests/test_traceability.py` fails the
build if any requirement has no test.

Main goal: **usability at the bench and in front of a client.**

## Library and storage

| ID | Requirement |
|---|---|
| REQ-001 | The app creates its SQLite database and image folders automatically on first run. The data folder defaults to `%LOCALAPPDATA%\RepousseStudio` (Windows) or `~/.local/share/RepousseStudio`, and can be overridden with the `REPOUSSE_DATA_DIR` environment variable. |
| REQ-027 | The whole library (database + photos) can be backed up to one `.zip` file and restored from it. |

## Stamps

| ID | Requirement |
|---|---|
| REQ-002 | Add a stamp with: face photo, shape, face width (mm), face height (mm), optional name, tags and notes. A serial number is assigned on save. |
| REQ-003 | Serial format is `<ShapeCode><Size>-<Seq>`, e.g. `R50-001`. Shape codes: R round, S square, T triangle, O oval, D diamond, X other. Size = largest face dimension in tenths of a mm (5.0 mm → `50`). Seq = running number, at least 3 digits. |
| REQ-004 | Serials are unique and are never reused, not even after a stamp is permanently deleted. |
| REQ-005 | A serial never changes after it is assigned (it is laser-engraved on the stamp), even if the stamp's size or shape is edited. |
| REQ-006 | Input is validated with a clear message: face sizes must be 0.5–50 mm, and the photo must be a readable image. |
| REQ-007 | The photo is copied into the library (the original file is never changed) and a thumbnail is made. |
| REQ-008 | A stamp's details and photo can be edited. |
| REQ-009 | Deleting a stamp moves it to the Trash. Trashed stamps can be restored, or deleted forever (which removes its photo files). |
| REQ-010 | Stamps can be searched by serial, name or tag (case-insensitive) and filtered by shape and by maximum face size. |
| REQ-011 | A stamp can be looked up by its exact serial, case-insensitive and ignoring spaces (bench workflow: read the engraving, type it). |
| REQ-012 | One action loads a set of demo stamps with generated face images, so the app can be tried before real stamps are photographed. |

## Pattern generation and layout

| ID | Requirement |
|---|---|
| REQ-013 | Given a wire width, pattern suggestions only use stamps that fit across the wire (in 0° or 90° orientation) and fill at least the minimum fill ratio (default 50%) of the width. |
| REQ-014 | Suggestions cover several motif types (Single, Alternate, Triple, Double-Single, Mirror, Flip), contain no duplicates and are the same for the same input. |
| REQ-015 | If no stamp fits, the result is empty and gives a plain reason (e.g. "No stamps are 3.0 mm or narrower"). |
| REQ-016 | For a wire length and spacing, the layout gives the ordered strike positions; no strike goes past the end of the wire. |
| REQ-017 | The layout produces numbered bench steps: step number, serial, rotation and position in mm. |

## Saved patterns

| ID | Requirement |
|---|---|
| REQ-018 | Patterns can be saved, listed, renamed and deleted. |
| REQ-019 | A saved pattern that uses a trashed or deleted stamp is flagged as needing attention. |
| REQ-020 | A reference sheet (layout picture + numbered steps + stamp legend) can be exported as PNG or PDF. |

## User interface (usability)

| ID | Requirement |
|---|---|
| REQ-021 | Main window has tabs: Stamps, Pattern Studio, Saved Patterns. Shortcuts: Ctrl+N add stamp, Ctrl+F search, F11 client mode, Delete deletes the selected stamp. |
| REQ-022 | The Add Stamp dialog accepts a photo by drag-and-drop or Browse, shows a preview and a live "Serial will be …" preview, and keeps Save disabled until the input is valid. |
| REQ-023 | Deleting a stamp from the Stamps page can be undone right away (Undo button in the status bar, or Ctrl+Z). |
| REQ-024 | Pattern Studio: enter wire width → Generate → click a suggestion → large preview and steps → Save. |
| REQ-028 | The Stamps grid can be sorted by serial, size, newest or name; an empty search result says "No stamps match"; the Trash button shows how many stamps are in the Trash. |
| REQ-029 | Pattern Studio shows ideas as soon as it is opened and regenerates by itself when wire width or fill changes. Suggestions made for an old width are never shown or saved with a new width. An empty library gets its own message. |
| REQ-030 | Reference sheet rows break between strikes, never through a stamp. PDF export is split into A4-shaped pages. |
| REQ-031 | Cataloguing flow: Enter / Ctrl+Enter = Save & Next; after saving, a large banner shows the serial to engrave and the cursor goes back to the size field. Deleting a stamp forever lists the saved patterns that use it. |
| REQ-025 | Client mode shows patterns full screen with large previews and no edit controls; arrow keys browse, Esc exits. It uses client-friendly wording (no serials or motif names) and hides patterns that need attention. |

## Photos, outlines and AI (v0.2)

| ID | Requirement |
|---|---|
| REQ-032 | Theme: Light, Dark or Follow Windows (View → Theme or File → Settings). The choice is remembered. Light and Dark set every colour explicitly, so text stays readable whatever Windows' own dark mode is. |
| REQ-033 | When a photo is added, the stamp face is cut out of the background automatically (largest object, holes filled) and shown on a checkerboard. The user can choose Auto cut-out, Round/oval outline, Rectangle outline or Keep whole photo, and adjust edge sensitivity. If no clear edge is found, the photo is kept and a plain message says what to try. The untouched photo is kept too, so the stamp can be re-cut later. |
| REQ-034 | The shape (round, square, oval, triangle, diamond, other) and the height/width ratio are suggested from the outline, unless the user has already set them. |
| REQ-035 | A stamp can be marked "photo shows the steel face"; previews, sheets and spacing then use the mirror image (the mark it leaves on the metal). |
| REQ-036 | Pattern spacing can follow each stamp's real outline (default) instead of its box: strikes move as close as their outlines allow while keeping the gap, never overlap, and stay in order. Triangles flipped up/down nest. Box spacing is still available. Saved patterns remember which spacing they use. |
| REQ-037 | AI ideas: from Pattern Studio, the user can ask Claude for pattern ideas from their own stamps with a short brief. The request includes only stamps that fit the wire and a contact sheet of their faces. Every returned idea is checked (known serial, allowed rotation, fits the wire, 1–8 strikes); failing ideas are dropped and counted. Missing key, network and API errors give a plain message. The call runs in the background so the app stays responsive. |
| REQ-038 | Settings (theme, Claude API key, AI model) are saved in the library folder; the key can also come from the ANTHROPIC_API_KEY environment variable. Older libraries are upgraded automatically on start. |

## Quality

| ID | Requirement |
|---|---|
| REQ-026 | GitHub Actions runs the full test suite on Windows and Ubuntu on every push and pull request. |
