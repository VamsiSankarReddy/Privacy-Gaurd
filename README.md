# PrivacyGuard

PrivacyGuard is a local modular-monolith MVP for reviewing document text, selecting sensitive entities, applying a protection method, and downloading the result as TXT, DOCX, or PDF. Detection is heuristic; users should review every candidate.

## Requirements and setup

Use the repository's Python 3.12.10 virtual environment at `.venv`.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

To enable the optional spaCy adapter in a new environment, install `en_core_web_sm` into the same virtual environment with `.\.venv\Scripts\python.exe -m spacy download en_core_web_sm`. The app can still run without the model; Regex and rule-based detection remain available.

Open http://127.0.0.1:8000. Health/status is available at `/api/health`. The upload limit is 5 MiB. TXT, CSV, PDF, and DOCX inputs are supported. spaCy loads `en_core_web_sm` once at startup when available; if it is unavailable, Regex and rule-based detection remain available.

## Use

1. Upload a TXT, CSV, PDF, or DOCX document and scan it.
2. Review the grouped candidates and select the groups to protect. Use **Select all detected groups** for every candidate, or click and drag across group rows to select or clear several at once. Each selected group applies to all its distinct occurrences.
3. Choose a **Protection method**:
   - **Category mask** replaces each value with its category, such as `[PERSON]` (the existing default behavior).
   - **Full redaction** replaces each value with `[REDACTED]`.
   - **Partial masking** keeps up to the first two characters of each word and replaces the rest with `*`; punctuation, spaces, and line breaks are retained. One-character words are fully masked.
   - **Pseudonymization** assigns stable document-local tokens such as `PERSON_001`. Repeated values with the same normalized category/value share a token; distinct values and categories get different tokens.
4. Choose TXT, DOCX, or PDF under **Protected document format**.
5. Select **Protect selected and download**. One transformation produces the protected text, which is then sent unchanged to the selected output writer.

Input and output formats are independent. For example, a PDF can be downloaded as DOCX, and a CSV can be downloaded as PDF. Download names indicate the selected method, for example `privacyguard-redacted.pdf` or `privacyguard-pseudonymized.docx`.

Pseudonym assignments are held only during a protection request. The application does not return or persist a reverse lookup map, so its generated output cannot be reversed by PrivacyGuard. Pseudonymization is not a guarantee of anonymity: surrounding document context may still identify a person. Disjoint fields such as First Name and Last Name are transformed as separate value segments so their labels and line breaks remain in place.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Verified result: **55 passed** with `.venv\Scripts\python.exe -m pytest -q`. Coverage includes the existing input/output format coverage plus category masking, redaction, partial masking, pseudonym stability and category separation, repeated occurrences, disjoint name segments, overlap resolution, invalid protection methods, output filenames, and equivalent protected content in TXT, DOCX, and PDF. A live Uvicorn smoke check also passed TXT upload/analyze, selection, all four protection methods, and all three output formats (12 combinations); health and frontend assets returned successfully.

The latest verification used the project-local Python 3.12.10 interpreter. It did not change the Python version or add dependencies; the existing PyMuPDF and python-docx dependencies provide PDF and DOCX generation.

## Detection evaluation

The labelled synthetic corpus is [`docs/detection_eval_synthetic.json`](docs/detection_eval_synthetic.json). It contains document IDs, exact text/category labels, and half-open character offsets. Run the separate exact-span evaluator with:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_detection
```

The current synthetic set has 4 documents and 8 labelled entities. Its recorded TP=8, FP=0, FN=0, precision=1.0, recall=1.0, and F1=1.0 are a small smoke baseline, not general detection accuracy. Results are recorded in [`docs/detection_eval_results.json`](docs/detection_eval_results.json).

## Architecture and limitations

The modular monolith separates extraction, detection/consolidation, grouping, protection transformations, and output generation. The output adapters accept only the shared protected text representation; output format does not change the selected transformation or its offsets. See [`docs/architecture.md`](docs/architecture.md).

CSV is converted to readable row text. PDF and DOCX downloads are newly generated documents from extracted/protected text, so original tables, page layout, fonts, images, headers, footers, and other source formatting are not preserved. DOCX creates readable paragraphs and line breaks from the text representation. PDF applies text wrapping and pagination with readable margins; available font glyph coverage can vary across platforms and PDF readers.

Detection can miss sensitive data or produce false positives. The small synthetic evaluation is not representative. Files are handled in process memory and are not deliberately persisted. Category masking and full redaction omit source values from the protected output; partial masking intentionally leaves some characters visible. Pseudonyms are consistent within a document but may remain linkable through context. Encryption, database persistence, and recipient/password sharing are outside this phase.
