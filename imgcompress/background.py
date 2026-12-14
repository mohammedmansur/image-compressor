"""AI background removal using rembg (model downloads once on first use)."""
from __future__ import annotations

import threading

from PIL import Image

MODEL = "u2net"


class BackgroundRemover:
    """Callable that returns an RGBA image with the background made transparent."""

    _session = None
    _lock = threading.Lock()

    @classmethod
    def _get_session(cls):
        with cls._lock:
            if cls._session is None:
                from rembg import new_session  # heavy import, load lazily

                cls._session = new_session(MODEL)
            return cls._session

    def __call__(self, img: Image.Image) -> Image.Image:
        from rembg import remove

        session = self._get_session()
        out = remove(img.convert("RGB") if img.mode not in ("RGB", "RGBA") else img, session=session)
        return out.convert("RGBA")

    @staticmethod
    def available() -> bool:
        try:
            import rembg  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False
