"""ClipForge automated YouTube clipping and publishing pipeline."""

import os

# Guard Windows OpenBLAS / OpenMP thread-pool memory allocation before numpy/ctranslate2 import
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
os.environ.setdefault("OMP_NUM_THREADS", "2")

__version__ = "0.1.0"
