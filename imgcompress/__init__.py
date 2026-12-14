"""Image Compressor package."""
import os

__version__ = "1.0.0"

# numpy/scipy (used by background removal) can fail with OpenBLAS memory errors on
# PCs with little free RAM when they start many threads; one thread is plenty here.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
