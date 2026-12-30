"""Realistic freshwater paludarium in pygame-ce."""
import os

# Corals are modelled on several threads. The OpenBLAS inside numpy's pip wheels returns wrong
# products when threads share its own pool, so it gets one thread. Must run before numpy loads.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
