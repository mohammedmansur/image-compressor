"""MCP server so AI agents can compress images. Start with: image-compressor-mcp (stdio)."""
from __future__ import annotations

import sys
from contextlib import redirect_stdout
from typing import Literal

from . import api

try:
    from mcp.server.mcpserver import MCPServer
except ImportError as exc:  # optional dependency
    raise SystemExit(
        'The MCP server needs the "mcp" extra:\n  pip install "mm-image-compressor[mcp] @ '
        'git+https://github.com/mohammedmansur/image-compressor"') from exc

Format = Literal["keep", "jpg", "png", "webp"]
BgQuality = Literal["fast", "better", "best"]
Performance = Literal["low", "balanced", "max"]

server = MCPServer(
    "image-compressor",
    instructions="Compress local images, convert formats, fit a maximum file size and remove "
                 "backgrounds. Originals are never overwritten; outputs are named name_compressed.ext.",
)


@server.tool()
def compress_images(
    inputs: list[str],
    format: Format = "keep",
    max_size: str | None = None,
    quality: int = 80,
    remove_background: bool = False,
    background_quality: BgQuality = "better",
    person: bool = False,
    performance: Performance = "balanced",
    output_dir: str | None = None,
    recursive: bool = False,
) -> dict:
    """Compress images on this computer and write new files.

    inputs: absolute paths of image files or folders.
    max_size: largest allowed output such as "200KB" or "1.5MB" (quality, then dimensions, are reduced).
    quality: 10-95, used only when max_size is not given.
    remove_background: transparent background (JPG output is saved as PNG). The AI model is
    downloaded once on first use (about 170 MB; about 930 MB for "best").
    person: set true when the subject is a person.
    output_dir: defaults to the folder of each original.
    """
    with redirect_stdout(sys.stderr):  # stdout carries the MCP protocol
        return api.compress_images(
            inputs, recursive, format=format, max_size=max_size, quality=quality,
            remove_background=remove_background, background_quality=background_quality,
            person=person, performance=performance, output_dir=output_dir)


@server.tool()
def estimate_images(
    inputs: list[str],
    format: Format = "keep",
    max_size: str | None = None,
    quality: int = 80,
    remove_background: bool = False,
    background_quality: BgQuality = "better",
    performance: Performance = "balanced",
    recursive: bool = False,
) -> dict:
    """Predict output sizes and processing time without writing any files."""
    with redirect_stdout(sys.stderr):
        return api.estimate_images(
            inputs, recursive, format=format, max_size=max_size, quality=quality,
            remove_background=remove_background, background_quality=background_quality,
            performance=performance)


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
