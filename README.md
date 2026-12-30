# PrivacyGuard

PrivacyGuard is a local modular-monolith MVP for reviewing document text, selecting sensitive entities, masking those selections, and downloading the protected result as TXT, DOCX, or PDF. Detection is heuristic; users should review every candidate.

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
2. Review the grouped candidates and select the groups to mask. Each selected group masks all its distinct occurrences.
3. Choose TXT, DOCX, or PDF under **Protected document format**.
4. Select **Mask selected and download**. The backend masks once, then sends the same protected text to the selected output writer.

Input and output formats are independent. For example, a PDF can be downloaded as DOCX, and a CSV can be downloaded as PDF. Download names are `privacyguard-masked.txt`, `privacyguard-masked.docx`, and `privacyguard-masked.pdf`.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Verified result: **46 passed**. Coverage includes all four input formats and all three output formats, writer reopening and text extraction, Unicode punctuation/currency, line breaks, multi-page PDF wrapping, empty documents, invalid format requests, generation failures, MIME types, filenames, and masked-content equivalence across output formats.

The latest verification used the project-local Python 3.12.10 interpreter. It did not change the Python version or add dependencies; the existing PyMuPDF and python-docx dependencies provide PDF and DOCX generation.

## Detection evaluation

The labelled synthetic corpus is [`docs/detection_eval_synthetic.json`](docs/detection_eval_synthetic.json). It contains document IDs, exact text/category labels, and half-open character offsets. Run the separate exact-span evaluator with:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_detection
```

The current synthetic set has 4 documents and 8 labelled entities. Its recorded TP=8, FP=0, FN=0, precision=1.0, recall=1.0, and F1=1.0 are a small smoke baseline, not general detection accuracy. Results are recorded in [`docs/detection_eval_results.json`](docs/detection_eval_results.json).

## Architecture and limitations

The modular monolith separates extraction, detection/consolidation, grouping, masking, and output generation. The output adapters accept only the shared protected text representation; output format does not change masking or offsets. See [`docs/architecture.md`](docs/architecture.md).

CSV is converted to readable row text. PDF and DOCX downloads are newly generated documents from extracted/protected text, so original tables, page layout, fonts, images, headers, footers, and other source formatting are not preserved. DOCX creates readable paragraphs and line breaks from the text representation. PDF applies text wrapping and pagination with readable margins; available font glyph coverage can vary across platforms and PDF readers.

Detection can miss sensitive data or produce false positives. The small synthetic evaluation is not representative. Files are handled in process memory and are not deliberately persisted. Masking output is not reversible. Encryption, database persistence, and recipient/password sharing are outside this phase.
