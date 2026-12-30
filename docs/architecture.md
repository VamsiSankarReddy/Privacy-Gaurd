# PrivacyGuard architecture

## System shape

PrivacyGuard is a local modular monolith. A static HTML/CSS/JavaScript dashboard calls a FastAPI application. File extraction, hybrid detection, grouping, selection, protection, cryptographic packaging, document generation, and evaluation remain separate modules.

```mermaid
flowchart LR
  U[Browser dashboard] -->|upload / JSON| A[FastAPI API]
  A --> X[TXT CSV PDF DOCX extraction]
  X --> D[Regex and contextual rules]
  D --> N[Optional spaCy adapter]
  N --> G[Consolidation and entity grouping]
  G --> S[User-selected group indexes and occurrence offsets]
  S --> P[Mask redact partial pseudonymize]
  S --> E[Selective AES-256-GCM package]
  P --> O[TXT DOCX PDF output adapters]
  E --> K[Protected key and offline share adapters]
  A --> V[Exact-span synthetic evaluation]
  O --> U
  K --> U
```

## Components and responsibilities

- `backend/main.py`: FastAPI app, startup loading of optional spaCy, health, analyze, protection, download, and static frontend routes.
- `backend/extraction/readers.py`: TXT/CSV/PDF/DOCX extraction into a text representation.
- `backend/detection/pipeline.py`: Regex patterns, contextual label rules, and deterministic detection consolidation.
- `backend/detection/spacy_detector.py`: optional `en_core_web_sm` adapter. It returns normalized entities with original extracted-text offsets; Regex and rules still run when the model is unavailable.
- `backend/detection/grouping.py`: groups identical normalized category/value occurrences while retaining occurrence spans and methods.
- `backend/api/selection.py`: validates and maps browser group indexes to occurrence records without changing the stored offsets.
- `backend/protection/anonymization.py`: category masking, full redaction, partial masking, and document-local pseudonymization over selected occurrence segments. Overlap resolution retains the widest non-overlapping span, and edits apply right-to-left.
- `backend/protection/encryption.py`: selective authenticated encryption over the same selected segments, with package-scoped placeholders and per-occurrence ciphertext.
- `backend/protection/crypto_utils.py`: strict versioned protected-secret format, Argon2id derivation, AES-GCM utility validation and shared encoding.
- `backend/protection/key_management.py`: AES key generation and password-protected key import/export; RSA recipient key creation and protected private-key packaging.
- `backend/protection/sharing.py`: password-wrapped or RSA-OAEP-wrapped offline packages.
- `backend/output/`: TXT, DOCX, and PDF adapters that receive the same already protected text representation.
- `backend/evaluation/` and `scripts/evaluate_detection.py`: exact category/span metrics for a separately maintained synthetic corpus.
- `frontend/index.html`, `frontend/style.css`, `frontend/script.js`: responsive local workspace UI with upload, selection, protection, package/key operations, and synthetic evaluation display.

## Protection and encryption boundaries

Detection has no access to keys or protection policy. The user chooses group indexes. Group selection expands to all group occurrences; the shared selection validator checks the supplied offsets. Regular protection and encryption consume these offsets independently. Output writers do not perform detection or masking.

The four non-encryption methods produce protected text in a single pass over validated offsets. Pseudonym assignments are local to one request and keyed by normalized category/value; no reverse mapping is returned or written. Stable pseudonyms and partial masking do not guarantee anonymity.

Selective encryption creates a versioned `.pgenc` JSON package. It uses a random document identifier, HKDF-SHA256 to derive a per-document AES-256-GCM key from a 32-byte master key, and per-record unique 96-bit nonces composed from a random prefix and counter. Record AAD binds category, source offsets, placeholder, document ID, and the protected-text digest. Decryption validates the package and authenticates every record before exposing any recovered text. The package reveals entity categories, offsets, occurrence counts, placeholders, and all unselected text.

AES keys and recipient private keys can be exported only in passphrase-protected packages using Argon2id and AES-GCM. Password sharing wraps the AES key in the same protected-secret format. Recipient sharing wraps it with RSA-OAEP/SHA-256 and includes the recipient public-key fingerprint. The app does not transfer a file or passphrase to a recipient. Review [the threat model](security.md) for trust boundaries and limitations.

## API contracts

Detailed routes and payloads are documented in [API reference](api.md). Main endpoints:

- `GET /api/health`
- `POST /api/analyze`
- `POST /api/protect` and backward-compatible `/api/mask`
- `POST /api/download`
- `GET /api/evaluation`
- `POST /api/security/keys/generate|export|import`
- `POST /api/security/recipients/generate`
- `POST /api/security/encrypt`, `/decrypt/key`
- `POST /api/security/share/password`, `/decrypt/password`
- `POST /api/security/share/recipient`, `/decrypt/recipient`

Request validation errors avoid reflecting raw values. The app has no user authentication, database, cloud transfer, or server-side key retention. It is intended to be bound to `127.0.0.1` only.

## Extraction and generated document limitations

TXT and CSV are converted to extracted text; CSV row values are rendered as readable lines rather than reconstructed cells. PDF and DOCX extraction supply a plain text representation. Generated DOCX and PDF files are newly created from protected text. They do not retain original tables, page layout, fonts, images, headers, footers, or other source formatting. The PDF writer wraps and paginates text; installed font glyph coverage can vary.

## Evaluation and verification

The evaluation dataset has 12 synthetic documents and 25 entity labels, split into 8 development and 4 heldout documents. It is deliberately small and not representative. Metrics are exact category and source-span/component-span counts. See [testing notes](testing.md) for commands and limits.

No test result is recorded here as a pass until the command has been executed for the current implementation. Current test and browser verification outcomes are maintained in the README and PROJECT_CONTEXT.
