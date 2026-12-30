# PrivacyGuard

PrivacyGuard is a local modular-monolith application for reviewing document text, selecting sensitive entity groups, and protecting the selected occurrences. It supports category masking, redaction, partial masking, pseudonymization, and selective authenticated encryption. Detection is heuristic: review every candidate and remember that undetected text remains unprotected.

## Requirements and setup

- Python **3.12.10** in the repository `.venv`.
- TXT, CSV, PDF, and DOCX are accepted as inputs. TXT, DOCX, and PDF are supported as protected document outputs.
- spaCy's `en_core_web_sm` model is optional. If it is absent, Regex and contextual rule detection continue to run.
- No GPU, database, hosted account, or cloud-sharing service is required.

Install dependencies and start the server bound to loopback:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Health and optional NLP status are at `/api/health`. Keep this unauthenticated local development app on loopback; do not expose it to a LAN or public network.

To install the optional English model into the same virtual environment:

```powershell
.\.venv\Scripts\python.exe -m spacy download en_core_web_sm
```

The application loads the model once during startup and continues without it if loading fails.

## Document workflow

1. Choose or drop a TXT, CSV, PDF, or DOCX file and scan it.
2. Review grouped candidates. Checkboxes start unchecked. Select groups directly, use **Select all groups**, or click and drag across rows. A selected group applies to all distinct occurrences.
3. Choose a protection method:
   - **Category mask** writes placeholders such as `[PERSON]` and remains the default method.
   - **Full redaction** writes `[REDACTED]`.
   - **Partial masking** keeps up to two leading characters per word and masks the rest; punctuation and line breaks remain.
   - **Pseudonymization** assigns stable category tokens such as `PERSON_001` within one request/document. The reverse map is not returned or persisted. Context may still identify a person, so this is not an anonymity guarantee.
   - **Selective encryption** produces a `.pgenc` package with selected values encrypted and surrounding unselected text readable.
4. For the first four methods choose TXT, DOCX, or PDF output. The protected text is generated once and passed to the selected writer. Input and output formats are independent.

## Selective encryption and offline sharing

PrivacyGuard derives a per-document key from a random document ID and the user's 32-byte AES key, then encrypts each selected occurrence with AES-256-GCM and unique nonces. Package metadata, placeholders, offsets, categories, and protected text are authenticated. Decryption authenticates every record before returning reconstructed text.

The browser can generate an AES key and export/import it as a passphrase-protected `.pgkey` file. It can also create RSA recipient keys and save the private key only in a passphrase-protected `.pgpriv` file. An encrypted package can be shared as a password-wrapped `.pgshare` file or as an RSA recipient-wrapped `.pgshare` file. PrivacyGuard does not send files or passphrases to another person; the user transfers them separately. Verify a recipient key fingerprint over a trusted channel.

The AES key remains in browser-session memory until the user chooses **Forget key** or closes/reloads the page. Passphrase fields are cleared after successful key/share operations. The local API process handles submitted key material during requests. The app does not save keys to local storage or a database. Python/browser memory is not guaranteed to be securely erased. Losing the only key/passphrase prevents recovery. The encrypted package still exposes unselected text, selected categories, occurrence counts and offsets. Review [the security and threat-model notes](docs/security.md) before using real sensitive documents.

## Tests and verification

Run the complete automated suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Verified with Python 3.12.10 and pytest 9.2.0: **73 passed in 21.15s**. Tests include existing upload/extraction/detection/grouping behavior, the four text protection methods, selected group and overlap offsets, encrypted package authentication, wrong keys, tampering and unreferenced placeholders, key backup, password and recipient sharing, UTF-8 request limits, and protected content through TXT/DOCX/PDF outputs.

Run the Chrome workflow check against installed Google Chrome:

```powershell
.\.venv\Scripts\python.exe scripts\verify_chrome_ui.py
```

Verified using Google Chrome 159.0.8154.113: **PASS** for dashboard/health/evaluation display; upload and detection; unchecked defaults, Select all and drag selection; redacted TXT/DOCX/PDF downloads; encrypted package generation; protected key export/import; AES decryption; password and RSA recipient share/recovery; clearing the active key reference; and a mobile-width layout without page-level horizontal overflow. It uses synthetic documents and a temporary browser profile.

Dependency audit:

```powershell
.\.venv\Scripts\python.exe -m pip_audit
```

Verified: **No known vulnerabilities found** for auditable installed packages. `pip-audit` reported `en-core-web-sm 3.8.0` as not found on PyPI and therefore skipped it; this is the separately installed spaCy model package. `pip-audit` is a development verification tool and is not in `requirements.txt`. The managed Codex Security scan tools were not available in this environment; the code received a local security review and the dependency audit above, which are not a substitute for an independent security audit.

## Detection evaluation

The exact category/span evaluator and small synthetic corpus are separate from functional tests. Run:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_detection
```

The version 2 corpus contains **12 synthetic documents and 25 labeled entities**: 8 development documents and 4 heldout documents. The executed result is TP=24, FP=1, FN=1, precision=0.96, recall=0.96, F1=0.96 overall. Heldout metrics are TP=7, FP=1, FN=1, P/R/F1=0.875. Development metrics are TP=17, FP=0, FN=0, P/R/F1=1.0. In the heldout overlap example, a PERSON mention is predicted as LOCATION at one span and the expected PERSON span is missed. These are exact results on a very small synthetic smoke corpus; they do **not** estimate general detection accuracy or establish an accuracy improvement. See [`docs/detection_eval_results.json`](docs/detection_eval_results.json) and [testing notes](docs/testing.md).

## Architecture and limitations

See [architecture](docs/architecture.md) and [API reference](docs/api.md). The modular monolith separates extraction, detection, grouping, selection, protection, encryption, and output generation. TXT and CSV input are converted to readable text. PDF/DOCX output is newly generated from protected text and does not preserve source tables, geometry, images, headers, footers, or exact layout. PDF text wrapping and pagination are implemented; font glyph coverage depends on the available font.

Protection only applies to selected detected spans. The detector can miss sensitive information or include non-sensitive text. Partial masking intentionally reveals characters. Pseudonymization is not guaranteed anonymity. No database, user authentication, cloud transfer, hardware-backed key storage, malware scanner, or secure key erasure is implemented. The application is a local MVP, not a production security service.
