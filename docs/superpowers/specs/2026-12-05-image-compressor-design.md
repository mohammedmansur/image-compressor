# Image Compressor — Design

## Intent
A Windows desktop app (Python) that compresses one or many images, lets the user pick
the output format, set a maximum output file size, and either keep the original
background or remove it (transparent). Before starting it shows an estimate; while
running it shows progress.

## Goals
- Add multiple images (file picker + drag & drop).
- Show each image's current file size and dimensions.
- Output format: Keep original / JPG / PNG / WebP.
- Background: Keep (as original) / Remove (AI, transparent).
- Max output size (KB/MB) — app searches quality, then downscales if needed.
- Estimate (per-file output size + total time) before starting.
- Progress: overall bar, per-file status, time remaining, final summary.
- Never overwrite originals (`<name>_compressed.<ext>` next to original, or chosen folder).

## Non-goals
Image editing (crop, filters), cloud upload, installer/packaging to .exe (can come later).

## Anti-goals
- UI freezing during work.
- Silently producing a file bigger than the max size without telling the user.
- Losing transparency silently (JPG + remove background → switch to PNG and say so).

## Constraints
- JPG cannot store transparency. Background removal forces PNG/WebP (WebP if chosen, else PNG).
- AI background removal (`rembg`, u2net model ~170 MB) downloads once on first use.

## Approaches considered
1. **CustomTkinter + Pillow + rembg (chosen)** — light, native-feeling desktop window, pure Python.
2. PyQt/PySide — more powerful but heavier, no benefit here.
3. Web app — not the desktop app requested.

## How it works
- `engine.py` (no UI): `compress_image(src, settings) -> Result`.
  - JPG/WebP: binary search quality 95→10 to fit max size; if still too big, scale by 0.85 steps.
  - PNG: optimize; if over max, palette-quantize (256 colours, keeps alpha), then downscale.
  - No max size: use a quality setting (default 80).
- `estimate.py`: compress a reduced copy in memory, scale result by pixel ratio, and time it to estimate total duration.
- `background.py`: lazy-loaded `rembg` session, returns RGBA image.
- `app.py`: CustomTkinter window with table, settings, Estimate/Start buttons, progress; worker thread + queue to UI.

## Left to the builder
Exact layout styling, estimation sampling size, colours.
