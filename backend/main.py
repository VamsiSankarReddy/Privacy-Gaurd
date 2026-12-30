from __future__ import annotations

from contextlib import asynccontextmanager
from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.detection.pipeline import detect
from backend.detection.grouping import group_entities
from backend.detection.spacy_detector import load_spacy_detector
from backend.extraction.readers import ExtractionError, extract_text
from backend.protection.anonymization import PROTECTION_METHODS, protect_selected
from backend.output.generate import UnsupportedOutputFormat, generate_output

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
SUPPORTED = {"txt", "csv", "pdf", "docx"}
@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.nlp_detector = load_spacy_detector()
    yield


app = FastAPI(title="PrivacyGuard", version="0.1.0", lifespan=lifespan)


@app.get("/api/health")
def health(request: Request) -> dict[str, str]:
    return {
        "status": "ok", "service": "PrivacyGuard",
        "nlp": "enabled" if request.app.state.nlp_detector is not None else "unavailable",
    }


@app.post("/api/analyze")
async def analyze(request: Request, file: UploadFile = File(...)) -> dict:
    suffix = (file.filename or "").rsplit(".", 1)[-1].lower()
    if suffix not in SUPPORTED:
        raise HTTPException(415, "Upload a TXT, CSV, PDF, or DOCX file.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File exceeds the 5 MiB upload limit.")
    if not content:
        raise HTTPException(400, "The uploaded file is empty.")
    try:
        text = extract_text(file.filename or "", content)
    except ExtractionError as exc:
        raise HTTPException(400, str(exc)) from exc
    entities = detect(text, request.app.state.nlp_detector)
    return {
        "text": text,
        "entities": [entity.public(text) for entity in entities],
        "groups": [group.public(text) for group in group_entities(text, entities)],
    }


class MaskRequest(BaseModel):
    text: str
    selected: list[int]
    protection_method: str = "mask"
    entities: list[dict] = Field(default_factory=list)
    groups: list[dict] = Field(default_factory=list)


class DownloadRequest(BaseModel):
    text: str
    output_format: str
    protection_method: str = "mask"


@app.post("/api/download")
def download(request: DownloadRequest) -> Response:
    output_format = request.output_format.lower()
    protection_method = request.protection_method.lower()
    if protection_method not in PROTECTION_METHODS:
        raise HTTPException(422, "Protection method must be mask, redact, partial, or pseudonymize.")
    try:
        generated = generate_output(request.text, output_format)
    except UnsupportedOutputFormat as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"Could not generate the requested {output_format.upper()} document.") from exc
    filename_suffix = {
        "mask": "masked",
        "redact": "redacted",
        "partial": "partially-masked",
        "pseudonymize": "pseudonymized",
    }[protection_method]
    filename = f"privacyguard-{filename_suffix}.{generated.extension}"
    return Response(
        content=generated.content,
        media_type=generated.media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/mask")
@app.post("/api/protect")
def protect(request: MaskRequest) -> dict[str, str]:
    from backend.detection.pipeline import Entity
    protection_method = request.protection_method.lower()
    if protection_method not in PROTECTION_METHODS:
        raise HTTPException(422, "Protection method must be mask, redact, partial, or pseudonymize.")
    try:
        grouped_request = bool(request.groups)
        if grouped_request:
            if any(index < 0 or index >= len(request.groups) for index in request.selected):
                raise ValueError("A selected group index is invalid.")
            items = [occurrence for index in request.selected
                     for occurrence in request.groups[index].get("occurrences", [])]
        else:
            items = request.entities
        entities = [Entity(
            entity_type=item["entity_type"], start=item["start"], end=item["end"], source=item["source"],
            segments=tuple(tuple(segment) for segment in item.get("segments", [])),
            methods=tuple(item.get("methods", ())), original_label=item.get("original_label"),
        ) for item in items]
        selected = list(range(len(entities))) if grouped_request else request.selected
        return {"text": protect_selected(request.text, entities, selected, protection_method)}
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(400, "Invalid selection or entity data.") from exc


app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")
