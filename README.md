# Image Compressor

A Windows desktop app for compressing images in bulk.

## Features
- Add many images at once (button, whole folder, or drag & drop)
- See each image's dimensions and current size
- Output format: Keep original / JPG / PNG / WebP
- Background: keep as original, or **remove** it (AI, transparent PNG/WebP)
- **Max file size** (KB / MB): finds the best quality that fits, then shrinks dimensions only if needed
- Or turn the limit off and use a quality slider
- Background quality: **Fast** (u2net) / **Better** (isnet, edge cleanup) / **Best** (BiRefNet),
  plus "Subject is a person" for portrait-tuned models
- **Performance**: Low power (1 CPU thread, lowest priority, less memory, short rest between images) /
  Balanced / Maximum speed — the time estimate adjusts to the chosen mode.
  AI models are unloaded after each batch to free memory, and a warning shows if free memory is too low.
- **Estimate** button: expected size per image and total time before you start
- Live progress: progress bar, per-image status, time remaining, final summary
- Originals are never overwritten: results are saved as `name_compressed.ext`

## Run
Double-click **`run.bat`**. The first run installs everything (a few minutes).
The first time you remove a background, the AI model (~170 MB) downloads once.

Or manually:
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

## Tests
```
.venv\Scripts\python -m pytest
```

## License
[MIT](LICENSE). The AI models that `rembg` downloads have their own licenses.
