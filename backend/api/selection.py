from __future__ import annotations

from typing import Any

from backend.detection.pipeline import Entity


def selection_from_payload(
    text: str,
    selected: list[int],
    entities_payload: list[dict[str, Any]],
    groups_payload: list[dict[str, Any]],
) -> tuple[list[Entity], list[int]]:
    """Deserialize existing flat-entity and grouped selection API shapes."""
    if groups_payload:
        if any(type(index) is not int or index < 0 or index >= len(groups_payload) for index in selected):
            raise ValueError("A selected group index is invalid.")
        items = [occurrence for index in selected
                 for occurrence in groups_payload[index].get("occurrences", [])]
        selected_entities = list(range(len(items)))
    else:
        items = entities_payload
        selected_entities = selected

    entities: list[Entity] = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Entity data is invalid.")
        entity_type, source = item.get("entity_type"), item.get("source")
        start, end = item.get("start"), item.get("end")
        if (not isinstance(entity_type, str) or not isinstance(source, str)
                or type(start) is not int or type(end) is not int):
            raise ValueError("Entity fields are invalid.")
        raw_segments = item.get("segments", [])
        if not isinstance(raw_segments, list):
            raise ValueError("Entity segments are invalid.")
        segments: list[tuple[int, int]] = []
        for segment in raw_segments:
            if (not isinstance(segment, (list, tuple)) or len(segment) != 2
                    or type(segment[0]) is not int or type(segment[1]) is not int):
                raise ValueError("Entity segment offsets are invalid.")
            segments.append((segment[0], segment[1]))
        methods = item.get("methods", [])
        if not isinstance(methods, (list, tuple)) or any(not isinstance(value, str) for value in methods):
            raise ValueError("Entity methods are invalid.")
        original_label = item.get("original_label")
        if original_label is not None and not isinstance(original_label, str):
            raise ValueError("Entity label is invalid.")
        entities.append(Entity(entity_type, start, end, source, tuple(segments),
                               tuple(methods), original_label))
    if any(type(index) is not int or index < 0 or index >= len(entities) for index in selected_entities):
        raise ValueError("A selected entity index is invalid.")
    return entities, selected_entities
