from __future__ import annotations

import argparse
import json
from pathlib import Path

from backend.detection.pipeline import detect
from backend.detection.spacy_detector import load_spacy_detector


def evaluate(dataset: dict, detector) -> dict:
    true_positives = false_positives = false_negatives = 0
    documents = []
    for document in dataset["documents"]:
        text = document["text"]
        expected = set()
        for entity in document["entities"]:
            start, end = entity["start"], entity["end"]
            if text[start:end] != entity["text"]:
                raise ValueError(f"Bad ground-truth offset in {document['doc_id']}: {entity['text']!r}")
            expected.add((entity["entity_type"], start, end))
        predicted = {(entity.entity_type, entity.start, entity.end) for entity in detect(text, detector)}
        tp = len(expected & predicted)
        fp = len(predicted - expected)
        fn = len(expected - predicted)
        true_positives += tp
        false_positives += fp
        false_negatives += fn
        documents.append({"doc_id": document["doc_id"], "expected": len(expected),
                          "predicted": len(predicted), "true_positives": tp,
                          "false_positives": fp, "false_negatives": fn})

    precision = true_positives / (true_positives + false_positives) if true_positives + false_positives else 0.0
    recall = true_positives / (true_positives + false_negatives) if true_positives + false_negatives else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "dataset_name": dataset.get("dataset_name", "unnamed"),
        "document_count": len(dataset["documents"]),
        "ground_truth_entity_count": true_positives + false_negatives,
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "matching": "exact entity category and [start, end) span",
        "documents": documents,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Exact-span PrivacyGuard detection evaluation")
    parser.add_argument("dataset", nargs="?", type=Path,
                        default=Path("docs/detection_eval_synthetic.json"))
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    detector = load_spacy_detector()
    if detector is None:
        raise SystemExit("spaCy model unavailable; install en_core_web_sm in the project .venv")
    print(json.dumps(evaluate(dataset, detector), indent=2))


if __name__ == "__main__":
    main()
