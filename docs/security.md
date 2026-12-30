# PrivacyGuard security and threat model

**Status:** Initial design and implementation review for the local Review 1 application. This is not an independent penetration test or a formal security certification. It records the implemented controls and residual risks known at the time of this change.

## Scope and trust boundaries

PrivacyGuard is a single-user modular monolith. A browser page calls a FastAPI process on the same workstation. The process extracts text, detects candidates, protects selected spans, and generates new output documents. There is no account service, database, cloud share service, or remote key store. Uploads and request bodies are handled in memory; the application does not intentionally write uploaded originals or keys to disk. The user may save explicitly downloaded packages and outputs.

Run the service on loopback only:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Do not expose this unauthenticated development service to a LAN or public network. The UI makes no claim that data is hidden from the local application process: keys, passphrases, source text, and recovered text reach that process over loopback during their operation.

### Assets

- Source and extracted document text, including sensitive values that detection may miss.
- The AES-256 data key and derived per-document keys.
- Passwords/passphrases and recipient private keys.
- Encrypted document records and the metadata needed to place decrypted values.
- Protected output files, key backups, and share packages saved by the user.

### Threats and implemented mitigations

| Threat | Implemented mitigation | Remaining limitation |
|---|---|---|
| Accidental exposure of a selected value in an encrypted document package | Selected values are individually AES-256-GCM encrypted; the package stores an opaque placeholder and ciphertext rather than the selected plaintext. | Unselected text remains readable and may itself contain sensitive data. A detector can miss entities. |
| Ciphertext, placeholder, or authenticated metadata modification | GCM authenticates each record with package ID, entity category, source offsets, placeholder, and protected-text digest as associated data. Decryption authenticates all records before returning reconstructed text. | A party with the key can create a new valid package. This is not a signature or proof of who created it. |
| AES-GCM nonce reuse | A random document ID derives a document-specific AES key using HKDF-SHA256. Each record under that key uses a random four-byte prefix and a monotonically increasing 64-bit counter. Duplicate nonces are checked during creation and import. | Correctness depends on the package format and key derivation remaining unchanged; future format versions require review. |
| Theft of a downloaded key backup | Key backup bytes are encrypted with AES-256-GCM under an Argon2id-derived key, using a random salt and nonce. The fixed profile is version 19, 3 iterations, 65,536 KiB, parallelism 1, 32-byte output. A minimum 12-character passphrase is enforced. | Passphrase entropy is not measured. A weak passphrase can be guessed offline. Losing the passphrase or AES key makes recovery unavailable. |
| Password share package disclosure | A share package carries the encrypted document and a separately authenticated, password-protected AES-key envelope. | The passphrase must be transferred separately. Anyone with both package and passphrase can decrypt it. |
| Recipient share disclosure | A recipient key wraps the AES data key with RSA-OAEP and SHA-256. Private RSA material is saved only in a passphrase-protected package. | Public-key authenticity is not established by a server. Verify the displayed SHA-256 fingerprint with the recipient through a trusted channel. |
| Malformed uploads and package input | Input extension validation, a 5 MiB upload limit, parser error handling, a package import limit, strict package fields, and bounded KDF parameters are used. Validation responses avoid echoing request values. | No malware scanning or comprehensive parser sandbox is implemented. Crafted parser inputs remain a local resource risk. |
| Sensitive values in logs or errors | Application handlers do not deliberately log document bodies, keys, or passphrases. Unexpected security-operation exceptions return generic text. | Host-level process inspection, crash dumps, debugger access, browser extensions, and operating-system compromise are outside this app's control. |
| Unintended selection or masking offset corruption | The existing validated occurrence spans and deterministic overlap resolution are reused. Text substitutions are applied from right to left. | Selection uses heuristic detection candidates and requires user review. Extracted text offsets do not preserve the original PDF or DOCX layout. |
| Malicious local browser script or cross-site request | The frontend has no third-party scripts or font dependencies. No permissive CORS middleware is enabled. | There is no authentication or CSRF token. Keep the app on loopback and do not browse untrusted pages in a compromised browser profile while using sensitive files. |

## Encryption package v1

`backend/protection/encryption.py` receives the same normalized selected occurrence offsets used by protection. It replaces selected source segments in the readable text with package-scoped placeholders and encrypts each selected segment separately. The package records category, source offsets, placeholder, nonce, and ciphertext; selected plaintext and a reversible plaintext mapping are absent. AES-GCM associated data binds each record to its package metadata. Decryption fails as a whole if a record or package text fails authentication.

The package intentionally reveals selected categories, the count and positions of selected values, and the surrounding unselected document text. Its offset metadata is relative to the extracted text, not the source document layout. Encryption does not conceal values that were not selected or detected.

## Key and sharing lifecycle

- A generated data key is held in browser JavaScript memory until the user forgets it or closes/reloads the page, and is sent to the local API for cryptographic operations. It is not written to local storage or a database. Dropping the JavaScript reference does not guarantee memory erasure.
- A `.pgkey` export contains an Argon2id/AES-GCM protected key package, not a plaintext AES key.
- A recipient private key is returned only in a password-protected `.pgpriv` package. The recipient public key is a plain PEM file.
- `.pgshare` packages contain the encrypted document and either an Argon2id/AES-GCM protected key envelope or an RSA-OAEP wrapped key.
- The application does not transmit packages or passphrases to another user. The user must transfer share files and passphrases themselves.
- Python and browser runtimes do not guarantee secure erasure of in-memory strings or bytes. Clearing a UI field does not prove that all copies have been erased from process memory.

## Residual risks and non-goals

This phase does not add authentication, a database, cloud sharing, key revocation, hardware-backed key storage, key rotation, secure deletion, non-repudiation, malware scanning, or original-layout PDF/DOCX preservation. Pseudonymization and masking are not anonymity guarantees. No claim is made that the detection engine finds all sensitive data. An independent cryptographic and application security review is still appropriate before using this for high-impact or production data.

## Design references

- [cryptography AES-GCM documentation](https://cryptography.io/en/latest/hazmat/primitives/aead/) — 96-bit nonce guidance and authenticated decryption behavior.
- [cryptography RSA documentation](https://cryptography.io/en/stable/hazmat/primitives/asymmetric/rsa/) — OAEP recommendations for new encryption protocols.
- [argon2-cffi guidance](https://argon2-cffi.readthedocs.io/en/stable/howto.html) — Argon2id password-derived key usage and parameter guidance.
