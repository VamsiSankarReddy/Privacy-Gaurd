from __future__ import annotations

import argparse
import json
from pathlib import Path

from backend.evaluation.evaluator import evaluate
from backend.detection.spacy_detector import load_spacy_detector

def main() -> None:
    parser = argparse.ArgumentParser(description="Exact-span PrivacyGuard detection evaluation")
    parser.add_argument("dataset", nargs="?", type=Path,
                        default=Path("docs/detection_eval_synthetic.json"))
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    detector = load_spacy_detector()
    result = evaluate(dataset, detector)
    result["nlp_available"] = detector is not None
    result["limitation"] = (
        "Synthetic smoke evaluation only; not a general detection-accuracy estimate."
    )
    output = json.dumps(result, indent=2)
    print(output)
    parser_path = Path("docs/detection_eval_results.json")
    if args.dataset == Path("docs/detection_eval_synthetic.json"):
        parser_path.write_text(output + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
