from __future__ import annotations

from collections import defaultdict
from typing import Any

from backend.detection.pipeline import detect


def _metrics(tp: int, fp: int, fn: int) -> dict[str, float | int]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"true_positives": tp, "false_positives": fp, "false_negatives": fn,
            "precision": precision, "recall": recall, "f1": f1}


def _expected_key(text: str, entity: dict[str, Any], doc_id: str) -> tuple:
    if not isinstance(entity.get("entity_type"), str) or not isinstance(entity.get("text"), str):
        raise ValueError(f"Invalid ground-truth entity in {doc_id}.")
    start, end = entity.get("start"), entity.get("end")
    if type(start) is not int or type(end) is not int or start < 0 or end <= start or end > len(text):
        raise ValueError(f"Invalid ground-truth span in {doc_id}.")
    raw_segments = entity.get("segments", [[start, end]])
    if (not isinstance(raw_segments, list) or not raw_segments
            or any(not isinstance(s, list) or len(s) != 2
                   or type(s[0]) is not int or type(s[1]) is not int
                   or s[0] < 0 or s[1] <= s[0] or s[1] > len(text) for s in raw_segments)):
        raise ValueError(f"Invalid ground-truth component spans in {doc_id}.")
    segments = tuple((segment[0], segment[1]) for segment in raw_segments)
    if start != min(s for s, _ in segments) or end != max(e for _, e in segments):
        raise ValueError(f"Ground-truth bounds do not match components in {doc_id}.")
    value = " ".join(text[s:e] for s, e in segments)
    if value != entity["text"]:
        raise ValueError(f"Bad ground-truth text or offset in {doc_id}: {entity['text']!r}")
    return entity["entity_type"], start, end, segments


def _predicted_key(entity) -> tuple:
    segments = entity.segments or ((entity.start, entity.end),)
    return entity.entity_type, entity.start, entity.end, tuple(segments)


def evaluate(dataset: dict[str, Any], detector) -> dict[str, Any]:
    totals = [0, 0, 0]
    categories: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    splits: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    documents: list[dict[str, Any]] = []
    for document in dataset["documents"]:
        doc_id, text = document["doc_id"], document["text"]
        split = document.get("split", "unspecified")
        if not isinstance(split, str):
            raise ValueError(f"Invalid evaluation split in {doc_id}.")
        expected = {_expected_key(text, entity, doc_id) for entity in document["entities"]}
        predicted = {_predicted_key(entity) for entity in detect(text, detector)}
        true = expected & predicted
        false = predicted - expected
        missed = expected - predicted
        counts = [len(true), len(false), len(missed)]
        totals = [prior + current for prior, current in zip(totals, counts, strict=True)]
        splits[split] = [prior + current for prior, current in zip(splits[split], counts, strict=True)]
        for category in {key[0] for key in expected | predicted}:
            category_true = sum(key[0] == category for key in true)
            category_false = sum(key[0] == category for key in false)
            category_missed = sum(key[0] == category for key in missed)
            categories[category] = [prior + current for prior, current in zip(
                categories[category], [category_true, category_false, category_missed], strict=True)]
        documents.append({"doc_id": doc_id, "split": split, "expected": len(expected),
                          "predicted": len(predicted), **_metrics(*counts)})
    return {
        "dataset_name": dataset.get("dataset_name", "unnamed"),
        "dataset_version": dataset.get("dataset_version", 1),
        "document_count": len(dataset["documents"]),
        "ground_truth_entity_count": totals[0] + totals[2],
        "matching": "exact category, [start, end) span, and component spans when disjoint",
        **_metrics(*totals),
        "per_category": {category: _metrics(*counts)
                         for category, counts in sorted(categories.items())},
        "per_split": {split: _metrics(*counts)
                      for split, counts in sorted(splits.items())},
        "documents": documents,
    }
