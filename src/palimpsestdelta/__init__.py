"""Offline, deterministic record revision comparisons."""
from .core import CompareError, Limits, compare_bytes, compare_files

__all__ = ["CompareError", "Limits", "compare_bytes", "compare_files"]
__version__ = "0.1.0"
