"""Narrow provider-neutral boundary: sanitized report in, untrusted JSON out."""

from typing import Protocol


class LLMError(Exception):
    """Public-safe provider or validation error; never include secrets or upstream body."""


class LLMProvider(Protocol):
    def generate_json(self, *, system_prompt: str, report: dict) -> object:
        """Return parsed, untrusted JSON without tools, file access or execution."""
        ...
