# PrivacyGuard architecture and API (implementation draft)

## High-level design

The application is a local modular monolith. A browser frontend calls a FastAPI process over same-origin HTTP. The API validates an uploaded file, an extractor converts it to text, the detection pipeline returns candidate categories and character offsets, and the protection module masks selected spans. No database is needed for this in-memory MVP.

```mermaid
flowchart LR
  U[User] --> F[HTML / CSS / JavaScript]
  F -->|multipart upload| A[FastAPI API]
  A --> X[Format extractors]
  X --> D[Regex and labelled rules]
  D --> C[Overlap consolidation]
  C --> F
  F -->|selected group indexes| P[Masking]
  P -->|one protected text representation| O[Output adapter]
  F -->|TXT / DOCX / PDF choice| O
  O -->|attachment download| F
```

## Components

- `backend/main.py`: REST endpoints, input limits and static frontend hosting.
- `backend/extraction/readers.py`: TXT, CSV, PDF and DOCX to text.
- `backend/detection/pipeline.py`: Regex/rules/NLP integration and occurrence-level normalized records with half-open offsets, source methods and original NLP label.
- `backend/detection/grouping.py`: groups occurrence records by category and case/whitespace-normalized value without discarding occurrence offsets.
- `backend/detection/nlp_interface.py`: provider-neutral NLP adapter contract.
- `backend/detection/spacy_detector.py`: CPU-capable `en_core_web_sm` adapter; a future Stanza adapter can implement the same protocol.
- `backend/protection/masking.py`: applies selected spans from right to left to preserve original offsets.
- `backend/output/generate.py`: validates output format and dispatches the already-protected text to one writer.
- `backend/output/txt_writer.py`: UTF-8 plain-text output.
- `backend/output/docx_writer.py`: new DOCX with readable paragraphs, margins, and base font styling.
- `backend/output/pdf_writer.py`: new paginated PDF with line wrapping and platform-font selection.
- `frontend/`: upload, review, selection, preview and download.

Exact same-span detections merge their method lists, with Rule > Regex > NLP source precedence and PERSON > LOCATION tie resolution. Partial LOCATION spans overlapping PERSON are suppressed; contained partial PERSON detections fold into a containing full-name record while retaining methods and offsets. NER spans are clipped at source-line boundaries so adjacent labels are not absorbed. Grouping counts distinct offsets once and keeps identical values under different categories separate. Selected groups expand into individual occurrences and component segments before masking; identical and overlapping spans are deduplicated before right-to-left replacement. Group checkboxes start unchecked. The model loads once at application startup; if unavailable, Regex and rules continue. spaCy original labels are retained. Adapter validation filters date-shaped values, standalone generic headings, academic disciplines, degree names and file-format tokens, and remaps state/country names to LOCATION while retaining named departments, institutions and companies.

## API contract

- `GET /api/health` returns status/service plus `nlp` availability.
- `POST /api/analyze` accepts multipart field `file` (TXT/CSV/PDF/DOCX, at most 5 MiB) and returns text, consolidated flat occurrences in `entities`, and compact `groups`. Each group has category, representative value, occurrence count, unique methods, and occurrence offsets/segments used for masking.
- `POST /api/mask` accepts text, `groups`, and selected group indexes; each selected group masks all unique occurrences. The legacy flat-entity selection form remains supported.
- `POST /api/download` accepts `{ "text": "...", "output_format": "txt|docx|pdf" }` and returns a generated attachment with the matching MIME type and `privacyguard-masked.{extension}` filename. Unknown formats return HTTP 422; writer failures return a user-facing HTTP 500 detail.

The frontend calls masking once and passes the resulting protected text to the selected output adapter. The adapters do not detect or mask entities and do not alter selection offsets. Output format is independent of input format. All exchange is request/response HTTP on localhost. Uploaded bytes and extracted content are handled in process memory. No database schema exists.

CSV input is flattened to readable row text, so CSV cell structure is not reconstructed. PDF/DOCX output is regenerated from the extracted/protected text representation. It does not preserve original tables, page geometry, images, headers, footers, fonts, or other source layout. DOCX creates a paragraph for each text line. PDF wraps text and paginates a newly generated document; font glyph coverage and extraction details can vary by platform and PDF reader.

## Output generation tests

The functional suite exercises the same protected text through TXT, DOCX, and PDF writers, reopens DOCX and PDF output, checks MIME types and attachment names, and covers Unicode punctuation/currency, blank documents, multi-page PDF wrapping, invalid formats, and writer errors. Cross-format checks cover TXT, CSV, PDF, and DOCX inputs. Latest executed result: **46 passed** with `.venv\Scripts\python.exe -m pytest -q`.

## Known risks and next steps

Detection is heuristic and not a guarantee of PII discovery. Grouping is for presentation and does not remove occurrence offsets. Classification rules include positional PERSON-over-LOCATION suppression, nested PERSON span consolidation, standalone academic-discipline filtering, and city/state/country normalization. Explicit department entities remain eligible as ORG. These rules have not been evaluated on representative real-world ground truth.

## Detection evaluation

The synthetic labelled corpus and exact-span evaluator are separate from the ordinary functional suite. Run `python -m scripts.evaluate_detection` from the repository root. The evaluator matches document ID, category, and half-open start/end offsets exactly, and reports TP/FP/FN, precision, recall and F1. The current 4-document, 8-entity synthetic smoke set produced TP=8, FP=0, FN=0, precision=1.0, recall=1.0 and F1=1.0. See `docs/detection_eval_results.json`. This small synthetic result is not representative of expected deployment performance. Tighten CSV source mapping before claiming source-format output. Encryption remains outside this phase.
