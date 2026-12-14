"""Plain-data interface shared by the command line and the MCP server (no UI)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Optional

from .batch import estimate, run_batch, startup_seconds
from .engine import FORMATS, INPUT_EXTS, Settings
from .performance import MODES

BG_QUALITIES = ("fast", "better", "best")
_UNITS = {"": 1, "b": 1, "k": 1024, "kb": 1024, "m": 1024 ** 2, "mb": 1024 ** 2}


def parse_size(text: str | int | None) -> Optional[int]:
    """'200KB', '1.5 MB' or a number of bytes -> bytes."""
    if text is None or text == "":
        return None
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)\s*", str(text))
    if not m or m.group(2).lower() not in _UNITS:
        raise ValueError(f"Invalid size {text!r}; use for example 200KB or 1.5MB")
    value = int(float(m.group(1)) * _UNITS[m.group(2).lower()])
    if value <= 0:
        raise ValueError("Size must be greater than zero")
    return value


def collect_images(inputs: list[str], recursive: bool = False) -> list[Path]:
    """Expand files and folders into image paths. Folders skip earlier '_compressed' outputs."""
    found: dict[Path, None] = {}
    for item in inputs:
        p = Path(item).expanduser()
        if p.is_dir():
            walk = p.rglob("*") if recursive else p.iterdir()
            for f in sorted(walk):
                if f.is_file() and f.suffix.lower() in INPUT_EXTS and "_compressed" not in f.stem:
                    found[f.resolve()] = None
        elif p.is_file():
            found[p.resolve()] = None
        else:
            raise ValueError(f"No such file or folder: {item}")
    return list(found)


def make_settings(
    format: str = "keep",
    max_size: str | int | None = None,
    quality: int = 80,
    remove_background: bool = False,
    background_quality: str = "better",
    person: bool = False,
    performance: str = "balanced",
    output_dir: str | None = None,
) -> Settings:
    fmt = format.lower().lstrip(".")
    fmt = "jpg" if fmt == "jpeg" else fmt
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {', '.join(FORMATS)}")
    if background_quality not in BG_QUALITIES:
        raise ValueError(f"background_quality must be one of {', '.join(BG_QUALITIES)}")
    if performance not in MODES:
        raise ValueError(f"performance must be one of {', '.join(MODES)}")
    if not 10 <= quality <= 95:
        raise ValueError("quality must be between 10 and 95")
    return Settings(fmt=fmt, max_bytes=parse_size(max_size), quality=quality, remove_bg=remove_background,
                    bg_quality=background_quality, bg_portrait=person, performance=performance,
                    out_dir=Path(output_dir).expanduser() if output_dir else None)


def estimate_images(inputs: list[str], recursive: bool = False, **options) -> dict:
    s = make_settings(**options)
    files, total_secs = [], startup_seconds(s)
    for p in collect_images(inputs, recursive):
        row = {"source": str(p), "original_bytes": p.stat().st_size}
        try:
            row["estimated_bytes"], secs = estimate(p, s)
            total_secs += secs
        except Exception as e:  # noqa: BLE001 - report per file
            row["error"] = f"{type(e).__name__}: {e}"
        files.append(row)
    return {"count": len(files), "estimated_seconds": round(total_secs, 1), "files": files}


def compress_images(
    inputs: list[str],
    recursive: bool = False,
    on_progress: Optional[Callable[[int, int, dict], None]] = None,
    **options,
) -> dict:
    s = make_settings(**options)
    paths = collect_images(inputs, recursive)

    def row(r) -> dict:
        return {"source": str(r.src), "output": str(r.out) if r.out else None,
                "original_bytes": r.orig_bytes, "output_bytes": r.out_bytes,
                "width": r.size[0], "height": r.size[1], "met_max_size": r.met_target,
                "format_changed": r.format_changed, "error": r.error}

    def on_event(e: dict) -> None:
        if on_progress and e["type"] in ("done", "error"):
            on_progress(e["index"] + 1, len(paths), row(e["result"]))

    results = run_batch(paths, s, on_event) if paths else []
    ok = [r for r in results if not r.error]
    return {"count": len(results), "succeeded": len(ok), "failed": len(results) - len(ok),
            "original_bytes": sum(r.orig_bytes for r in ok), "output_bytes": sum(r.out_bytes for r in ok),
            "files": [row(r) for r in results]}
