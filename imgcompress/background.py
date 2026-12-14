"""AI background removal using rembg (each model downloads once on first use)."""
from __future__ import annotations

import os
import threading

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # avoids OpenBLAS memory errors on low-RAM PCs

import numpy as np
from PIL import Image

QUALITIES = ("fast", "better", "best")

# quality -> (general model, portrait model)
MODELS = {
    "fast": ("u2net", "u2net_human_seg"),
    "better": ("isnet-general-use", "u2net_human_seg"),
    "best": ("birefnet-general", "birefnet-portrait"),
}

# approximate first-time download sizes (MB) and CPU seconds per image, used for notes and estimates
MODEL_MB = {"u2net": 170, "u2net_human_seg": 170, "isnet-general-use": 170,
            "birefnet-general": 930, "birefnet-portrait": 930}
SECONDS_PER_IMAGE = {"fast": 3.0, "better": 4.0, "best": 15.0}

# parts smaller than this fraction of the main subject are treated as leftover specks
MIN_PART_FRACTION = 0.03


def model_for(quality: str, portrait: bool = False) -> str:
    general, person = MODELS.get(quality, MODELS["fast"])
    return person if portrait else general


def is_memory_error(e: BaseException) -> bool:
    text = str(e).lower()
    return isinstance(e, MemoryError) or "bad allocation" in text or "failed to allocate" in text


def keep_main_subject(alpha: np.ndarray, min_fraction: float = MIN_PART_FRACTION) -> np.ndarray:
    """Remove small disconnected blobs from an alpha mask, keeping the subject (and any big parts)."""
    from scipy import ndimage

    solid = alpha > 127
    labels, n = ndimage.label(solid)
    if n <= 1:
        return alpha
    areas = ndimage.sum(solid, labels, index=range(1, n + 1))
    keep = np.zeros(n + 1, dtype=bool)
    keep[1:] = areas >= areas.max() * min_fraction
    # grow the kept region slightly so soft edges around it survive
    kept = ndimage.binary_dilation(keep[labels], iterations=3)
    return np.where(kept, alpha, 0).astype(alpha.dtype)


class BackgroundRemover:
    """Callable returning an RGBA image with the background made transparent."""

    _sessions: dict = {}
    _lock = threading.Lock()

    def __init__(self, quality: str = "fast", portrait: bool = False):
        self.quality = quality if quality in QUALITIES else "fast"
        self.model = model_for(self.quality, portrait)

    def _session(self):
        with self._lock:
            if self.model not in self._sessions:
                from rembg import new_session  # heavy import, load lazily

                try:
                    self._sessions[self.model] = new_session(self.model)
                except Exception as e:  # noqa: BLE001
                    if is_memory_error(e):
                        raise MemoryError(
                            f"Not enough free memory to load the AI model “{self.model}”. "
                            "Close some programs (or restart the PC) and try again, or pick a lower quality."
                        ) from e
                    raise
            return self._sessions[self.model]

    def __call__(self, img: Image.Image) -> Image.Image:
        from rembg import remove

        src = img if img.mode in ("RGB", "RGBA") else img.convert("RGB")
        refine = self.quality != "fast"
        out = remove(src, session=self._session(), post_process_mask=refine, decontaminate=refine)
        out = out.convert("RGBA")
        if refine:
            arr = np.array(out)
            arr[..., 3] = keep_main_subject(arr[..., 3])
            out = Image.fromarray(arr, "RGBA")
        return out

    @staticmethod
    def available() -> bool:
        try:
            import rembg  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False
