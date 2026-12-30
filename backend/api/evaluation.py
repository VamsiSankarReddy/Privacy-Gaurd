from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from backend.evaluation.evaluator import evaluate

router = APIRouter(prefix="/api", tags=["detection evaluation"])
DATASET_PATH = Path(__file__).resolve().parents[2] / "docs" / "detection_eval_synthetic.json"


@router.get("/evaluation")
def evaluation_summary(request: Request) -> dict:
    try:
        dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
        result = evaluate(dataset, request.app.state.nlp_detector)
    except Exception as exc:
        raise HTTPException(500, "The synthetic evaluation could not be calculated.") from exc
    result["nlp_available"] = request.app.state.nlp_detector is not None
    result["limitation"] = (
        "Synthetic smoke evaluation only; not a general detection-accuracy estimate."
    )
    return result
