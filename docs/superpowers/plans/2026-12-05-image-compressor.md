# Image Compressor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Desktop app that batch-compresses images to a max size, chosen format, keep/remove background, with estimate and progress.

**Architecture:** Pure-logic package `imgcompress/` (engine, background, estimate) tested with pytest; `imgcompress/app.py` CustomTkinter UI running work on a thread and posting events via `queue.Queue`.

**Tech Stack:** Python 3.12, Pillow, CustomTkinter, tkinterdnd2, rembg[cpu], pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-image-compressor-design.md`

## Global Constraints
- Never overwrite originals; output name `<stem>_compressed.<ext>`, add `_2`, `_3`… if taken.
- Formats: `keep`, `jpg`, `png`, `webp`. Remove background + jpg → png (flag `format_changed=True`).
- Quality search range 10–95; default quality without max size 80; downscale step 0.85, min side 64 px.
- UI must never block; all work on a worker thread.

## Review Focus
- CMYK / palette / LA / 16-bit images → converted correctly, no crash (Task 1 test `test_odd_modes`).
- Transparent PNG saved as JPG → alpha flattened on white, not black (Task 1 `test_alpha_to_jpg_white`).
- Max size unreachable → result reports `met_target=False` and smallest file produced (Task 1).
- EXIF rotation → output upright (Task 1 `test_exif_orientation`).
- Corrupt / non-image file in the list → that row errors, batch continues (Task 3 `test_batch_continues_on_error`).

---

### Task 1: Compression engine
**Files:** Create `imgcompress/__init__.py`, `imgcompress/engine.py`; Test `tests/test_engine.py`
**Produces:**
- `@dataclass Settings(fmt: str="keep", max_bytes: int|None=None, quality: int=80, remove_bg: bool=False, out_dir: Path|None=None)`
- `@dataclass Result(src: Path, out: Path|None, orig_bytes: int, out_bytes: int, size: tuple[int,int], met_target: bool, format_changed: bool, error: str|None=None)`
- `resolve_format(src: Path, s: Settings) -> tuple[str, bool]` → (`"jpg"|"png"|"webp"`, changed)
- `encode(img: Image, fmt: str, s: Settings) -> bytes` (quality search + downscale)
- `compress_image(src: Path, s: Settings, bg_remover=None) -> Result`
- `output_path(src: Path, fmt: str, out_dir: Path|None) -> Path`

Tests: fits under max for jpg/webp; png quantizes to fit; unreachable target → `met_target False`; remove_bg+jpg → png; odd modes; alpha→jpg white; EXIF orientation; output_path never collides.
Commit: `feat: compression engine`

### Task 2: Background removal
**Files:** Create `imgcompress/background.py`; Test `tests/test_background.py` (skip if rembg unavailable)
**Produces:** `class BackgroundRemover: def __call__(self, img: Image) -> Image` (RGBA; lazy `rembg.new_session("u2net")`, thread lock).
Commit: `feat: AI background removal`

### Task 3: Estimate + batch runner
**Files:** Create `imgcompress/batch.py`; Test `tests/test_batch.py`
**Produces:**
- `estimate(src: Path, s: Settings) -> tuple[int, float]` (est bytes, est seconds) — encode a ≤800px copy, scale bytes by pixel ratio (capped at max_bytes), scale time; add 1.5 s/img when remove_bg.
- `run_batch(paths: list[Path], s: Settings, on_event: Callable[[dict], None], cancel: threading.Event, bg_remover=None) -> list[Result]` — events `{"type":"start"|"done"|"error"|"finished", "index", "result", "eta"}`.
Tests: estimate close to real (within 2x); batch continues on error; cancel stops.
Commit: `feat: estimate and batch runner`

### Task 4: Desktop UI
**Files:** Create `imgcompress/app.py`, `main.py`, `run.bat`, `requirements.txt`, `README.md`
Table (ttk.Treeview: File, Dimensions, Size, Estimate, Result, Status), Add/Remove/Clear, drag & drop, format menu, background radio, max-size entry + KB/MB, save-to (same folder / choose), Estimate, Start/Cancel, progress bar + "n / N · ~Xs left", summary dialog.
Verify: launch, add Pictures images, estimate, run, outputs in a test folder.
Commit: `feat: desktop UI`
