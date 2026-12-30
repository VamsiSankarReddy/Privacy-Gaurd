from __future__ import annotations

from backend.detection.pipeline import Entity
from backend.protection.anonymization import protect_selected


def mask_selected(text: str, entities: list[Entity], selected: list[int]) -> str:
    return protect_selected(text, entities, selected, "mask")
