# Instructions for AI agents

## Using this tool to compress images
Install (not on PyPI — always install from this repository):
```bash
pip install "git+https://github.com/mohammedmansur/image-compressor"
```
Always pass `--json` and read stdout; progress and warnings go to stderr.
```bash
image-compressor compress <files or folders> [--format keep|jpg|png|webp] [--max-size 200KB]
    [--quality 10-95] [--remove-bg] [--bg-quality fast|better|best] [--person]
    [--performance low|balanced|max] [--out-dir DIR] [--recursive] --json
image-compressor estimate <files or folders> [same options] --json   # writes nothing
```
`compress` result:
```json
{"count": 1, "succeeded": 1, "failed": 0, "original_bytes": 1215387, "output_bytes": 2108,
 "files": [{"source": "...", "output": "..._compressed.webp", "original_bytes": 1215387,
            "output_bytes": 2108, "width": 800, "height": 600, "met_max_size": true,
            "format_changed": false, "error": null}]}
```
`estimate` result: `{"count", "estimated_seconds", "files": [{"source", "original_bytes", "estimated_bytes"}]}`.

Rules:
- Originals are never overwritten; use the `output` path from the result.
- Check `met_max_size`; `false` means the limit could not be reached.
- JPG cannot be transparent: with `--remove-bg`, JPG output becomes PNG (`format_changed: true`).
- Without `--out-dir`, files are written next to the originals.
- `--remove-bg` downloads a model on first use (170–930 MB). Tell the user before using `best`.
- Do not run `image-compressor` with no arguments: it opens a window and blocks.

MCP server (stdio): install the `mcp` extra and run `image-compressor-mcp` (see README).

## Working on this code
- `imgcompress/engine.py` compression, `batch.py` estimate and batch runner, `background.py` AI removal,
  `performance.py` CPU modes, `api.py` shared by `cli.py` and `mcp_server.py`, `app.py` desktop UI.
- Tests: `python -m pytest`. Never overwrite a user's original image.
