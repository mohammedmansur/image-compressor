# Image Compressor — batch compression and AI background removal

Free, open-source **image compressor and optimizer** that runs on your own computer: shrink images to a
**maximum file size**, convert between **JPG, PNG and WebP**, and **remove backgrounds** with AI.
Use it as a **desktop app**, a **command-line tool**, or an **MCP server for AI agents**.
No uploads: your images never leave your machine.

![Image Compressor desktop app](https://raw.githubusercontent.com/mohammedmansur/image-compressor/main/docs/screenshot.png)

## Features
- Batch processing: many files or whole folders, drag and drop in the app
- **Max file size** (e.g. 200 KB): picks the best quality that fits, shrinks dimensions only if needed
- Output format: keep original, JPG, PNG or WebP
- **Background removal** to transparent PNG/WebP, with Fast / Better / Best quality and a portrait mode
- Size and time **estimate** before you start, live progress while it runs
- **Performance modes**: low power, balanced, maximum speed
- Originals are never overwritten (`name_compressed.ext`)

Tested on Windows 10 with Python 3.12. Needs Python 3.11 or newer.

## Desktop app
Download the repository (**Code → Download ZIP**), unzip, and double-click **`run.bat`**.
The first run installs everything.

## Command line
```bash
pip install "git+https://github.com/mohammedmansur/image-compressor"

image-compressor compress photos/ --format webp --max-size 200KB
image-compressor compress portrait.jpg --remove-bg --person --bg-quality best
image-compressor estimate photos/ --max-size 500KB --json
image-compressor            # opens the desktop app
```
Run `image-compressor compress --help` for all options. `--json` prints one JSON object to stdout;
progress goes to stderr. Exit codes: `0` success, `1` some images failed, `2` invalid arguments.

## For AI agents (MCP)
```bash
pip install "mm-image-compressor[mcp] @ git+https://github.com/mohammedmansur/image-compressor"
```
Add to your MCP client configuration:
```json
{
  "mcpServers": {
    "image-compressor": { "command": "image-compressor-mcp" }
  }
}
```
Claude Code: `claude mcp add image-compressor -- image-compressor-mcp`

Tools: `compress_images`, `estimate_images`. Agents without MCP can use the command line with `--json`;
see [AGENTS.md](AGENTS.md).

## Notes
- Background removal downloads an AI model once: about 170 MB (Fast/Better) or 930 MB (Best).
- This project is not on PyPI. Install it from this repository as shown above.

## Development
```bash
git clone https://github.com/mohammedmansur/image-compressor
cd image-compressor
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m pytest
```

## License
[MIT](LICENSE). The AI models that `rembg` downloads have their own licenses.
