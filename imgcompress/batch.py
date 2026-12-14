"""Estimation and batch processing."""
from __future__ import annotations

import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Callable, Optional

from PIL import Image

from .engine import (EXT_TO_FMT, BgRemover, Result, Settings, compress_image, effective_max, fit, load_image,
                     resolve_format)
from .performance import ai_time_factor, encode_time_factor, profile, set_priority

SAMPLE_SIDE = 800


def estimate(src: Path, s: Settings) -> tuple[int, float]:
    """Estimate (output bytes, seconds) by compressing a reduced copy in memory."""
    t0 = time.perf_counter()
    s = replace(s, max_bytes=effective_max(s, Path(src).stat().st_size))
    fmt, _ = resolve_format(Path(src), s)
    img = load_image(Path(src))
    full_px = img.width * img.height
    if max(img.size) > SAMPLE_SIDE:
        img.thumbnail((SAMPLE_SIDE, SAMPLE_SIDE), Image.Resampling.LANCZOS)
    if s.remove_bg and img.mode != "RGBA":
        img = img.convert("RGBA")
    ratio = full_px / max(1, img.width * img.height)
    sample_max = int(s.max_bytes / ratio) if s.max_bytes else None
    data, _, _ = fit(img, fmt, replace(s, max_bytes=sample_max))
    est_bytes = int(len(data) * ratio)
    if s.max_bytes:
        est_bytes = min(est_bytes, s.max_bytes)
    if not s.remove_bg and EXT_TO_FMT.get(Path(src).suffix.lower()) == fmt:
        est_bytes = min(est_bytes, Path(src).stat().st_size)  # engine keeps original if smaller
    elapsed = time.perf_counter() - t0
    perf = profile(s.performance)
    # encoding time grows roughly with pixels; dampen a bit since sample includes load cost
    secs = elapsed * max(1.0, ratio ** 0.8) * encode_time_factor(perf) + perf.pause
    if s.remove_bg:
        from .background import CLEANUP_SECONDS_PER_MP, MODEL_SECONDS
        secs += MODEL_SECONDS.get(s.bg_quality, 1.0) * ai_time_factor(perf)
        secs += CLEANUP_SECONDS_PER_MP.get(s.bg_quality, 0.15) * full_px / 1e6 * encode_time_factor(perf)
    return est_bytes, secs


def startup_seconds(s: Settings) -> float:
    """One-time cost per batch (loading the AI model), not included in per-image estimates."""
    if not s.remove_bg:
        return 0.0
    from .background import MODEL_LOAD_SECONDS
    return MODEL_LOAD_SECONDS.get(s.bg_quality, 2.0) * ai_time_factor(profile(s.performance)) ** 0.5


def run_batch(
    paths: list[Path],
    s: Settings,
    on_event: Callable[[dict], None],
    cancel: Optional[threading.Event] = None,
    bg_remover: Optional[BgRemover] = None,
) -> list[Result]:
    """Compress each path in order, reporting events: start / done / error / finished."""
    cancel = cancel or threading.Event()
    perf = profile(s.performance)
    own_remover = False
    if s.remove_bg and bg_remover is None:
        from .background import BackgroundRemover
        bg_remover = BackgroundRemover(s.bg_quality, s.bg_portrait, s.performance)
        own_remover = True
    results: list[Result] = []
    t0 = time.perf_counter()
    n = len(paths)
    set_priority(perf.priority)
    try:
        for i, p in enumerate(paths):
            if cancel.is_set():
                break
            on_event({"type": "start", "index": i})
            r = compress_image(Path(p), s, bg_remover)
            results.append(r)
            done = i + 1
            eta = (time.perf_counter() - t0) / done * (n - done)
            on_event({"type": "error" if r.error else "done", "index": i, "result": r, "eta": eta})
            if perf.pause and done < n and not cancel.is_set():
                cancel.wait(perf.pause)  # rest between images in low-power mode
    finally:
        set_priority("normal")
        if own_remover:
            from .background import BackgroundRemover
            BackgroundRemover.release_all()  # give the model's memory back to the PC
    on_event({"type": "finished", "results": results, "cancelled": cancel.is_set(),
              "seconds": time.perf_counter() - t0})
    return results
