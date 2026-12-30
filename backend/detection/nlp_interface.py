from __future__ import annotations

from typing import Protocol

from backend.detection.pipeline import Entity


class NLPDetector(Protocol):
    """Provider-neutral contract; Stanza can implement this without pipeline changes."""

    def detect(self, text: str) -> list[Entity]: ...
