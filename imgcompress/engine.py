"""Image compression engine (no UI)."""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Optional

from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 300_000_000

FORMATS = ("keep", "jpg", "png", "webp")
EXT_TO_FMT = {".jpg": "jpg", ".jpeg": "jpg", ".jfif": "jpg", ".png": "png", ".webp": "webp"}
INPUT_EXTS = {".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".ico"}

Q_MIN, Q_MAX = 10, 95
MIN_SIDE = 64
PNG_COLOR_LEVELS = (None, 256, 128, 64, 32)

BgRemover = Callable[[Image.Image], Image.Image]


@dataclass
class Settings:
    fmt: str = "keep"
    max_bytes: Optional[int] = None
    quality: int = 80
    remove_bg: bool = False
    out_dir: Optional[Path] = None
    bg_quality: str = "fast"      # fast / better / best
    bg_portrait: bool = False     # use a model tuned for people
    performance: str = "balanced" # low / balanced / max — CPU threads, priority, memory


@dataclass
class Result:
    src: Path
    out: Optional[Path]
    orig_bytes: int
    out_bytes: int = 0
    size: tuple = (0, 0)
    met_target: bool = True
    format_changed: bool = False
    error: Optional[str] = None


# ---------------------------------------------------------------- helpers
def resolve_format(src: Path, s: Settings) -> tuple[str, bool]:
    """Return the real output format and whether it differs from what was asked."""
    changed = False
    fmt = s.fmt
    if fmt == "keep":
        fmt = EXT_TO_FMT.get(src.suffix.lower())
        if fmt is None:
            fmt, changed = "png", True
    if s.remove_bg and fmt == "jpg":
        fmt, changed = "png", True
    return fmt, changed


def output_path(src: Path, fmt: str, out_dir: Optional[Path]) -> Path:
    folder = Path(out_dir) if out_dir else src.parent
    base = f"{src.stem}_compressed"
    p = folder / f"{base}.{fmt}"
    n = 2
    while p.exists():
        p = folder / f"{base}_{n}.{fmt}"
        n += 1
    return p


def effective_max(s: Settings, orig_bytes: int) -> Optional[int]:
    """Target size: the user's max, but never above the original (unless removing background)."""
    if not s.max_bytes:
        return None
    if s.remove_bg or not orig_bytes:
        return s.max_bytes
    return min(s.max_bytes, orig_bytes)


def has_alpha(img: Image.Image) -> bool:
    if img.mode in ("RGBA", "LA", "PA"):
        return img.getextrema()[-1][0] < 255
    return img.mode == "P" and "transparency" in img.info


def load_image(src: Path) -> Image.Image:
    """Open an image, apply EXIF rotation and convert to L / RGB / RGBA."""
    with Image.open(src) as im:
        im.load()
        img = ImageOps.exif_transpose(im) or im
        img = img.copy()
    if img.mode in ("I", "I;16", "I;16B", "I;16L", "F"):
        img = img.convert("I") if img.mode != "F" else img
        hi = img.getextrema()[1] or 1
        img = img.point(lambda v: v * (255.0 / hi) if hi > 255 else v).convert("L")
    if has_alpha(img):
        return img.convert("RGBA")
    if img.mode == "L":
        return img
    return img.convert("RGB")


def _prepare(img: Image.Image, fmt: str) -> Image.Image:
    if fmt == "jpg" and img.mode == "RGBA":
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.getchannel("A"))
        return bg
    return img


def encode(img: Image.Image, fmt: str, quality: int = 80, colors: Optional[int] = None) -> bytes:
    img = _prepare(img, fmt)
    buf = io.BytesIO()
    if fmt == "jpg":
        img.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    elif fmt == "webp":
        img.save(buf, "WEBP", quality=quality, method=4)
    elif fmt == "png":
        if colors:
            method = Image.Quantize.FASTOCTREE if img.mode == "RGBA" else Image.Quantize.MEDIANCUT
            img = img.quantize(colors=colors, method=method, dither=Image.Dither.FLOYDSTEINBERG)
        img.save(buf, "PNG", optimize=True)
    else:
        raise ValueError(f"Unknown format {fmt}")
    return buf.getvalue()


def _best_at_size(img: Image.Image, fmt: str, max_bytes: int) -> bytes:
    """Highest-quality encoding not over max_bytes at this resolution (or smallest attempt)."""
    if fmt == "png":
        data = b""
        for colors in PNG_COLOR_LEVELS:
            data = encode(img, fmt, colors=colors)
            if len(data) <= max_bytes:
                return data
        return data
    lo, hi = Q_MIN, Q_MAX
    best = None
    smallest = encode(img, fmt, Q_MIN)
    if len(smallest) > max_bytes:
        return smallest
    while lo <= hi:
        mid = (lo + hi) // 2
        data = encode(img, fmt, mid)
        if len(data) <= max_bytes:
            best, lo = data, mid + 1
        else:
            hi = mid - 1
    return best or smallest


def fit(img: Image.Image, fmt: str, s: Settings) -> tuple[bytes, tuple, bool]:
    """Encode img; with max_bytes, search quality then downscale. Returns (data, size, met)."""
    if not s.max_bytes:
        return encode(img, fmt, s.quality), img.size, True
    cur = img
    best = None
    while True:
        data = _best_at_size(cur, fmt, s.max_bytes)
        if best is None or len(data) < len(best[0]):
            best = (data, cur.size)
        if len(data) <= s.max_bytes:
            return data, cur.size, True
        ratio = min(0.85, max(0.5, math.sqrt(s.max_bytes / len(data)) * 0.95))
        w, h = int(cur.width * ratio), int(cur.height * ratio)
        if min(w, h) < MIN_SIDE:
            return best[0], best[1], False
        cur = img.resize((w, h), Image.Resampling.LANCZOS)


def compress_image(src: Path, s: Settings, bg_remover: Optional[BgRemover] = None) -> Result:
    src = Path(src)
    orig = src.stat().st_size if src.exists() else 0
    try:
        fmt, changed = resolve_format(src, s)
        img = load_image(src)
        if s.remove_bg:
            if bg_remover is None:
                from . import background
                bg_remover = background.BackgroundRemover(s.bg_quality, s.bg_portrait, s.performance)
            img = bg_remover(img).convert("RGBA")
        data, size, met = fit(img, fmt, replace(s, max_bytes=effective_max(s, orig)))
        if s.max_bytes:
            met = len(data) <= s.max_bytes
        same_fmt = EXT_TO_FMT.get(src.suffix.lower()) == fmt
        if same_fmt and not s.remove_bg and size == img.size and len(data) >= orig and (
            not s.max_bytes or orig <= s.max_bytes
        ):
            data = src.read_bytes()  # re-encoding would only make it bigger
            met = True
        out = output_path(src, fmt, s.out_dir)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return Result(src, out, orig, len(data), size, met, changed)
    except MemoryError as e:
        return Result(src, None, orig, error=str(e) or "Not enough free memory.")
    except Exception as e:  # noqa: BLE001 - report any failure on that row
        return Result(src, None, orig, error=f"{type(e).__name__}: {e}")
