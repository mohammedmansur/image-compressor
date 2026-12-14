"""Image Compressor package."""
import os

# numpy/scipy (used by background removal) can fail with OpenBLAS memory errors on
# PCs with little free RAM when they start many threads; one thread is plenty here.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
