"""Clean Mic: only your voice, at your normal volume."""
import os

__version__ = "1.0.1"

# numpy's own threads compete with the speech models for the processor and make live sound late
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
