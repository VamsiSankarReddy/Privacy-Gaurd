from __future__ import annotations

from contextlib import asynccontextmanager
from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.detection.pipeline import detect
from backend.detection.grouping import group_entities
from backend.detection.spacy_detector import load_spacy_detector
from backend.extraction.readers import ExtractionError, extract_text
from backend.protection.anonymization import PROTECTION_METHODS, protect_selected
from backend.output.generate import UnsupportedOutputFormat, generate_output
from backend.api.security import router as security_router
from backend.api.selection import selection_from_payload
from backend.api.evaluation import router as evaluation_router

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_OUTPUT_TEXT_BYTES = 16 * 1024 * 1024
SUPPORTED = {"txt", "csv", "pdf", "docx"}
@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.nlp_detector = load_spacy_detector()
    yield


app = FastAPI(title="PrivacyGuard", version="0.1.0", lifespan=lifespan)
app.include_router(security_router)
app.include_router(evaluation_router)


@app.exception_handler(RequestValidationError)
async def request_validation_error(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    # Pydantic's default error body can echo invalid input values. Keep request
    # bodies (which may contain plaintext or keys) out of validation responses.
    return JSONResponse(status_code=422, content={"detail": "Request fields are invalid."})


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
    text: str = Field(max_length=MAX_UPLOAD_BYTES)
    selected: list[int]
    protection_method: str = "mask"
    entities: list[dict] = Field(default_factory=list)
    groups: list[dict] = Field(default_factory=list)


class DownloadRequest(BaseModel):
    text: str = Field(max_length=MAX_OUTPUT_TEXT_BYTES)
    output_format: str
    protection_method: str = "mask"


def _text_byte_length(text: str, subject: str) -> int:
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise HTTPException(400, f"{subject} must be valid Unicode text.") from exc


@app.post("/api/download")
def download(request: DownloadRequest) -> Response:
    if _text_byte_length(request.text, "Protected text") > MAX_OUTPUT_TEXT_BYTES:
        raise HTTPException(413, "Protected text exceeds the 16 MiB output limit.")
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
    if _text_byte_length(request.text, "Document text") > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Document exceeds the 5 MiB text limit.")
    protection_method = request.protection_method.lower()
    if protection_method not in PROTECTION_METHODS:
        raise HTTPException(422, "Protection method must be mask, redact, partial, or pseudonymize.")
    try:
        entities, selected = selection_from_payload(
            request.text, request.selected, request.entities, request.groups,
        )
        return {"text": protect_selected(request.text, entities, selected, protection_method)}
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(400, "Invalid selection or entity data.") from exc


app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")
