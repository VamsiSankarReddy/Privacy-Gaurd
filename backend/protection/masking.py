from __future__ import annotations

from backend.detection.pipeline import Entity


def mask_selected(text: str, entities: list[Entity], selected: list[int]) -> str:
    chosen = set(selected)
    replacements: dict[tuple[int, int], str] = {}
    for index in sorted(chosen, reverse=True):
        if index < 0 or index >= len(entities):
            raise ValueError("A selected entity index is invalid.")
        entity = entities[index]
        segments = entity.segments or ((entity.start, entity.end),)
        for start, end in segments:
            if start < 0 or end > len(text) or start >= end:
                raise ValueError("An entity offset is invalid.")
            replacements[(start, end)] = f"[{entity.entity_type}]"

    # Deduplicate identical spans and let the widest selected interval own overlaps.
    accepted: list[tuple[int, int, str]] = []
    for (start, end), replacement in sorted(
        replacements.items(), key=lambda item: (-(item[0][1] - item[0][0]), item[0][0])
    ):
        if not any(start < old_end and old_start < end for old_start, old_end, _ in accepted):
            accepted.append((start, end, replacement))
    output = text
    for start, end, replacement in sorted(accepted, reverse=True):
        output = output[:start] + replacement + output[end:]
    return output
