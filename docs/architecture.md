# PrivacyGuard architecture and API (implementation draft)

## High-level design

The application is a local modular monolith. A browser frontend calls a FastAPI process over same-origin HTTP. The API validates an uploaded file, an extractor converts it to text, the detection pipeline returns candidate categories and character offsets, and the protection module transforms selected spans. The same protected text representation is passed to one of the output adapters. No database is needed for this in-memory MVP.

```mermaid
flowchart LR
  U[User] --> F[HTML / CSS / JavaScript]
  F -->|multipart upload| A[FastAPI API]
  A --> X[Format extractors]
  X --> D[Regex and labelled rules]
  D --> C[Overlap consolidation]
  C --> F
  F -->|selected groups and method| P[Protection transformations]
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
- `backend/protection/anonymization.py`: applies category masking, full redaction, partial masking, or pseudonymization to selected occurrence segments. It validates offsets, resolves overlap by retaining the widest span, and applies accepted edits from right to left.
- `backend/protection/masking.py`: preserves the existing `mask_selected` interface as a wrapper for category masking.
- `backend/output/generate.py`: validates output format and dispatches the already-protected text to one writer.
- `backend/output/txt_writer.py`: UTF-8 plain-text output.
- `backend/output/docx_writer.py`: new DOCX with readable paragraphs, margins, and base font styling.
- `backend/output/pdf_writer.py`: new paginated PDF with line wrapping and platform-font selection.
- `frontend/`: upload, review, selection, preview and download. Selection supports individual groups, a Select all control, and click-drag selection across group rows; group checkboxes start unchecked.

Exact same-span detections merge their method lists, with Rule > Regex > NLP source precedence and PERSON > LOCATION tie resolution. Partial LOCATION spans overlapping PERSON are suppressed; contained partial PERSON detections fold into a containing full-name record while retaining methods and offsets. NER spans are clipped at source-line boundaries so adjacent labels are not absorbed. Grouping counts distinct offsets once and keeps identical values under different categories separate. Selected groups expand into individual occurrences and component segments before protection. Identical and overlapping spans are resolved before edits; the widest span wins, and accepted edits are applied right-to-left against original offsets. Disjoint components are transformed separately, preserving labels and line/paragraph breaks. The model loads once at application startup; if unavailable, Regex and rules continue. spaCy original labels are retained. Adapter validation filters date-shaped values, standalone generic headings, academic disciplines, degree names and file-format tokens, and remaps state/country names to LOCATION while retaining named departments, institutions and companies.

## Protection methods

`protect_selected` accepts the extracted text, occurrence records, selected indexes, and one method:

| Method | Output behavior |
|---|---|
| `mask` | Replaces a selected value segment with its category, such as `[PERSON]`. This is the default and preserves the prior selective masking behavior. |
| `redact` | Replaces each selected value segment with `[REDACTED]`. |
| `partial` | For each Unicode word run, preserves two leading characters when the run has four or more characters, preserves one when it has two or three, and replaces the remainder with `*`. Single-character runs become `*`; punctuation and whitespace remain as-is. |
| `pseudonymize` | Assigns tokens such as `PERSON_001`, using category plus case/whitespace-normalized entity text as the document-local identity. Repeated values share a token; different identities and categories receive different tokens. Counters follow first occurrence order within each category. |

The pseudonym lookup exists only in memory for one protection request. It is not returned by the API, embedded in the protected document, or persisted. The output therefore has no reverse lookup available from this application. Stable pseudonyms are still pseudonyms, not an anonymity guarantee; remaining context and external information can identify a person. This implementation has no formal threat-model assessment.

For a consolidated person formed from separate First Name and Last Name fields, each component is transformed independently with the same person token where relevant. The field labels, whitespace, and line breaks remain in the text. Overlap resolution prevents a shorter contained candidate from causing a second edit inside a larger selected span.

## API contract

- `GET /api/health` returns status/service plus `nlp` availability.
- `POST /api/analyze` accepts multipart field `file` (TXT/CSV/PDF/DOCX, at most 5 MiB) and returns text, consolidated flat occurrences in `entities`, and compact `groups`. Each group has category, representative value, occurrence count, unique methods, and occurrence offsets/segments used for masking.
- `POST /api/protect` accepts text, `groups`, selected group indexes, and optional `protection_method` (`mask`, `redact`, `partial`, or `pseudonymize`; default `mask`). Every selected group protects all its distinct occurrences. It returns only `{ "text": "..." }`; pseudonym mappings are not returned. `/api/mask` remains a compatibility alias and also accepts the optional method field.
- `POST /api/download` accepts `{ "text": "...", "output_format": "txt|docx|pdf", "protection_method": "..." }`. The method is used only to label the generated attachment (`privacyguard-masked`, `privacyguard-redacted`, `privacyguard-partially-masked`, or `privacyguard-pseudonymized`). The route does not transform text. Unknown formats/methods return HTTP 422; writer failures return a user-facing HTTP 500 detail.

The frontend calls protection once and passes the resulting protected text to the selected output adapter. The adapters do not detect, select, or transform entities and do not alter selection offsets. Output format is independent of input format. All exchange is request/response HTTP on localhost. Uploaded bytes, extracted content, and the temporary pseudonym lookup are handled in process memory. No database schema exists.

CSV input is flattened to readable row text, so CSV cell structure is not reconstructed. PDF/DOCX output is regenerated from the extracted/protected text representation. It does not preserve original tables, page geometry, images, headers, footers, fonts, or other source layout. DOCX creates a paragraph for each text line. PDF wraps text and paginates a newly generated document; font glyph coverage and extraction details can vary by platform and PDF reader.

## Output generation tests

The functional suite exercises all four protection methods and passes each resulting text through TXT, DOCX, and PDF writers. It reopens DOCX and PDF output, checks MIME types and attachment names, and covers Unicode punctuation/currency, blank documents, multi-page PDF wrapping, invalid requests, and writer errors. It also checks repeated normalized values, different categories, disjoint name segments, overlap handling, selected group behavior, and preserved offsets. Cross-format checks cover TXT, CSV, PDF, and DOCX inputs. Latest executed result: **55 passed** with `.venv\Scripts\python.exe -m pytest -q`. A live Uvicorn check confirmed health `ok`, NLP enabled, static page/script delivery, TXT upload and analysis, selection of two PERSON groups, all four protection methods, and all 12 method/output-format combinations. TXT content matched exactly; DOCX was reopened and compared; PDF text was extracted and compared after whitespace normalization.

## Known risks and next steps

Detection is heuristic and not a guarantee of PII discovery. Grouping is for presentation and does not remove occurrence offsets. Classification rules include positional PERSON-over-LOCATION suppression, nested PERSON span consolidation, standalone academic-discipline filtering, and city/state/country normalization. Explicit department entities remain eligible as ORG. These rules have not been evaluated on representative real-world ground truth. Partial masking intentionally leaves part of each word visible. Pseudonymization does not prevent identification from surrounding text and has no separately retained mapping for restoration.

## Detection evaluation

The synthetic labelled corpus and exact-span evaluator are separate from the ordinary functional suite. Run `python -m scripts.evaluate_detection` from the repository root. The evaluator matches document ID, category, and half-open start/end offsets exactly, and reports TP/FP/FN, precision, recall and F1. The current 4-document, 8-entity synthetic smoke set produced TP=8, FP=0, FN=0, precision=1.0, recall=1.0 and F1=1.0. See `docs/detection_eval_results.json`. This small synthetic result is not representative of expected deployment performance. Tighten CSV source mapping before claiming source-format output. Encryption remains outside this phase.
