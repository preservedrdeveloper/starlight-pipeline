"""Optional reporting on the same render used for the exported image."""

from .analysis import detect_stars, histogram
from .inspection import inspect_job

__all__ = ["detect_stars", "histogram", "inspect_job"]
