"""Numerical stages on channel-first RGB arrays. No file or HTTP dependencies."""

from .stages import STAGES, Stage, StageResult, process

__all__ = ["STAGES", "Stage", "StageResult", "process"]
