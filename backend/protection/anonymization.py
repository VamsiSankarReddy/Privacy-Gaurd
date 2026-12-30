from __future__ import annotations

import re
from dataclasses import dataclass

from backend.detection.pipeline import Entity

PROTECTION_METHODS = frozenset({"mask", "redact", "partial", "pseudonymize"})


@dataclass(frozen=True)
class _Replacement:
    start: int
    end: int
    value: str
    entity_type: str
    identity: tuple[str, str] | None = None


def selected_segments(
    text: str,
    entities: list[Entity],
    selected: list[int],
) -> list[tuple[int, int, str]]:
    """Return validated, non-overlapping selected source spans in text order."""
    candidates: list[_Replacement] = []
    for index in sorted(set(selected)):
        if index < 0 or index >= len(entities):
            raise ValueError("A selected entity index is invalid.")
        entity = entities[index]
        segments = entity.segments or ((entity.start, entity.end),)
        for start, end in segments:
            if start < 0 or end > len(text) or start >= end:
                raise ValueError("An entity offset is invalid.")
            candidates.append(_Replacement(start, end, "", entity.entity_type))
    accepted = _resolve_overlaps(candidates)
    return [(item.start, item.end, item.entity_type)
            for item in sorted(accepted, key=lambda item: (item.start, item.end))]


def protect_selected(
    text: str,
    entities: list[Entity],
    selected: list[int],
    method: str = "mask",
) -> str:
    """Transform selected entity segments while retaining original text offsets.

    Pseudonym assignments exist only for this call. They are never returned or
    persisted, and are keyed by category plus normalized entity text.
    """
    method = method.lower()
    if method not in PROTECTION_METHODS:
        raise ValueError("Protection method must be mask, redact, partial, or pseudonymize.")

    selected_indices = set(selected)
    chosen: list[tuple[Entity, tuple[tuple[int, int], ...], tuple[str, str]]] = []
    for index in sorted(selected_indices):
        if index < 0 or index >= len(entities):
            raise ValueError("A selected entity index is invalid.")
        entity = entities[index]
        segments = entity.segments or ((entity.start, entity.end),)
        for start, end in segments:
            if start < 0 or end > len(text) or start >= end:
                raise ValueError("An entity offset is invalid.")
        identity = (
            entity.entity_type.upper(),
            _normalize_value(" ".join(text[start:end] for start, end in segments)),
        )
        chosen.append((entity, tuple(segments), identity))

    pseudonyms: dict[tuple[str, str], str] = {}
    if method == "pseudonymize":
        candidates = [
            _Replacement(start, end, "", entity.entity_type, identity)
            for entity, segments, identity in chosen
            for start, end in segments
        ]
        surviving = _resolve_overlaps(candidates)
        active_identities = {item.identity for item in surviving if item.identity is not None}
        first_positions: dict[tuple[str, str], tuple[int, int]] = {}
        for entity, segments, identity in chosen:
            if identity not in active_identities:
                continue
            priority = (min(start for start, _ in segments), -(entity.end - entity.start))
            first_positions[identity] = min(first_positions.get(identity, (len(text), 0)), priority)
        counters: dict[str, int] = {}
        for key in sorted(first_positions, key=lambda item: (first_positions[item], item[0], item[1])):
            category = _safe_category(key[0])
            counters[category] = counters.get(category, 0) + 1
            pseudonyms[key] = f"{category}_{counters[category]:03d}"

    replacements: list[_Replacement] = []
    for entity, segments, identity in chosen:
        if method == "pseudonymize":
            replacement = pseudonyms.get(identity)
            if replacement is None:
                continue
        for start, end in segments:
            if method == "mask":
                value = f"[{entity.entity_type}]"
            elif method == "redact":
                value = "[REDACTED]"
            elif method == "partial":
                value = _partially_mask(text[start:end])
            else:
                value = replacement
            replacements.append(_Replacement(start, end, value, entity.entity_type, identity))

    accepted = _resolve_overlaps(replacements)
    output = text
    for replacement in sorted(accepted, key=lambda item: (item.start, item.end), reverse=True):
        output = output[:replacement.start] + replacement.value + output[replacement.end:]
    return output


def _normalize_value(value: str) -> str:
    return " ".join(value.casefold().split())


def _safe_category(category: str) -> str:
    safe = re.sub(r"[^A-Z0-9_]+", "_", category.upper()).strip("_")
    return safe or "ENTITY"


def _partially_mask(value: str) -> str:
    def mask_word(match: re.Match[str]) -> str:
        word = match.group()
        if len(word) == 1:
            return "*"
        visible = 2 if len(word) >= 4 else 1
        return word[:visible] + "*" * (len(word) - visible)

    return re.sub(r"\w+", mask_word, value, flags=re.UNICODE)


def _resolve_overlaps(replacements: list[_Replacement]) -> list[_Replacement]:
    # Longest source span wins; stable tie-breaking makes cross-category
    # overlaps deterministic. Repeated identical spans collapse to one edit.
    accepted: list[_Replacement] = []
    for candidate in sorted(
        replacements,
        key=lambda item: (-(item.end - item.start), item.start, item.entity_type, item.value),
    ):
        if not any(candidate.start < item.end and item.start < candidate.end for item in accepted):
            accepted.append(candidate)
    return accepted
