# PrivacyGuard API reference

The API is served by the local FastAPI process. Start it bound to loopback as described in the README. Request validation responses are intentionally generic so invalid request values are not copied into the response.

## Document workflow

### `GET /api/health`

Returns service status and whether the optional spaCy model loaded.

### `POST /api/analyze`

Multipart form field `file`; accepted extensions are TXT, CSV, PDF, and DOCX, up to 5 MiB. Returns extracted `text`, flat `entities`, and grouped `groups`. The groups include all occurrence offsets and methods. Detection output is a set of candidates, not a guarantee of complete or correct coverage.

### `POST /api/protect`

Accepts:

```json
{
  "text": "Name: Mira Patel",
  "groups": [],
  "selected": [0],
  "protection_method": "redact"
}
```

`selected` contains indexes into `groups`. Supported methods are `mask`, `redact`, `partial`, and `pseudonymize`. Source text is bounded to 5 MiB in UTF-8. Returns `{ "text": "..." }`. The legacy `/api/mask` alias remains available.

### `POST /api/download`

Accepts protected text up to 16 MiB in UTF-8, `output_format` (`txt`, `docx`, or `pdf`) and `protection_method` for filename labeling. Returns a generated document attachment. Output format is independent of input format. Original PDF/DOCX layout is not reconstructed.

## Security and key management

All security endpoints use JSON and return user-facing error details without echoing submitted request fields.

| Endpoint | Input | Result |
|---|---|---|
| `POST /api/security/keys/generate` | Empty JSON object | Random AES-256 key as base64; returned only to caller. |
| `POST /api/security/keys/export` | `key_b64`, `passphrase` | Argon2id/AES-GCM protected-key package. |
| `POST /api/security/keys/import` | protected `package`, `passphrase` | AES key as base64 after authentication. |
| `POST /api/security/recipients/generate` | `passphrase` | RSA public PEM, protected private-key package, SHA-256 fingerprint. |
| `POST /api/security/encrypt` | `text`, `groups`, `selected`, `key_b64` | Selectively encrypted document package. |
| `POST /api/security/decrypt/key` | encrypted `package`, `key_b64` | Recovered text after all records authenticate. |
| `POST /api/security/share/password` | encrypted `package`, `key_b64`, `password` | Password-wrapped offline share package. |
| `POST /api/security/decrypt/password` | share `package`, `password` | Recovered text after key envelope and document authenticate. |
| `POST /api/security/share/recipient` | encrypted `package`, `key_b64`, recipient public PEM | RSA-wrapped offline share package. |
| `POST /api/security/decrypt/recipient` | share `package`, protected `private_key_package`, `private_key_passphrase` | Recovered text after recipient and document authentication. |

The full field models and bounds are in `backend/api/security.py`. Packages use versioned JSON formats. `privacyguard-encrypted-document` is saved with `.pgenc`; protected key and recipient/private share packages are JSON files with `.pgkey`, `.pgpriv`, or `.pgshare` extensions. Filenames are a convenience and do not replace package format/version validation.

## Evaluation

### `GET /api/evaluation`

Runs exact entity category and source-span comparison against `docs/detection_eval_synthetic.json`, returning overall, per-category, per-split, and per-document counts and metrics. It reports the spaCy availability and labels the results as a synthetic smoke evaluation. It is not a general accuracy estimate.
