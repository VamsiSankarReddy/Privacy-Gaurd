from __future__ import annotations

from dataclasses import dataclass

from backend.detection.pipeline import Entity


@dataclass(frozen=True)
class DetectionGroup:
    entity_type: str
    entity_text: str
    occurrence_count: int
    methods: tuple[str, ...]
    occurrences: tuple[Entity, ...]

    def public(self, text: str) -> dict:
        return {
            "entity_type": self.entity_type,
            "entity_text": self.entity_text,
            "occurrence_count": self.occurrence_count,
            "methods": list(self.methods),
            "occurrences": [occurrence.public(text) for occurrence in self.occurrences],
        }


def group_entities(text: str, entities: list[Entity]) -> list[DetectionGroup]:
    groups: dict[tuple[str, str], list[Entity]] = {}
    display: dict[tuple[str, str], str] = {}
    seen_positions: dict[tuple[str, str], set[tuple]] = {}
    for entity in entities:
        value = entity.public(text)["entity_text"]
        key = (entity.entity_type, " ".join(value.casefold().split()))
        identity = entity.segments or ((entity.start, entity.end),)
        if identity in seen_positions.setdefault(key, set()):
            continue
        seen_positions[key].add(identity)
        groups.setdefault(key, []).append(entity)
        display.setdefault(key, value)
    result = []
    for key, occurrences in groups.items():
        methods = sorted({method for entity in occurrences for method in (entity.methods or (entity.source,))})
        result.append(DetectionGroup(key[0], display[key], len(occurrences), tuple(methods), tuple(occurrences)))
    return sorted(result, key=lambda group: min(item.start for item in group.occurrences))
