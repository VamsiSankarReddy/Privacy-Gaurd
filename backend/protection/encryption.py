from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from backend.detection.pipeline import Entity
from backend.protection.anonymization import selected_segments
from backend.protection.crypto_utils import (
    CryptoPackageError,
    AuthenticationFailure,
    b64decode,
    b64encode,
    canonical_json,
    validate_data_key,
    validate_package_identifier,
)

DOCUMENT_FORMAT = "privacyguard-encrypted-document"
DOCUMENT_VERSION = 1
DOCUMENT_ALGORITHM = "AES-256-GCM"
KEY_DERIVATION = {
    "name": "HKDF-SHA256",
    "salt_source": "document_id",
    "info": "PrivacyGuard selective document encryption v1",
}
MAX_SOURCE_BYTES = 5 * 1024 * 1024
MAX_PROTECTED_TEXT_BYTES = 16 * 1024 * 1024
MAX_RECORDS = 10000
RECORD_FIELDS = {"id", "entity_type", "start", "end", "placeholder", "nonce", "ciphertext"}
PACKAGE_FIELDS = {
    "format", "version", "algorithm", "document_id", "key_derivation",
    "protected_text", "protected_text_sha256", "records",
}


def _document_key(master_key: bytes, document_id: str) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=bytes.fromhex(document_id),
        info=KEY_DERIVATION["info"].encode("utf-8"),
    ).derive(validate_data_key(master_key))


def _entity_type(value: str) -> str:
    if not isinstance(value, str):
        raise CryptoPackageError("Encrypted entity category is invalid.")
    category = value.upper()
    if re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", category) is None:
        raise CryptoPackageError("Encrypted entity category is invalid.")
    return category


def _record_aad(package: dict[str, Any], record: dict[str, Any]) -> bytes:
    return canonical_json({
        "format": package["format"],
        "version": package["version"],
        "algorithm": package["algorithm"],
        "document_id": package["document_id"],
        "key_derivation": package["key_derivation"],
        "protected_text_sha256": package["protected_text_sha256"],
        "record_id": record["id"],
        "entity_type": record["entity_type"],
        "start": record["start"],
        "end": record["end"],
        "placeholder": record["placeholder"],
    })


def encrypt_selected(
    text: str,
    entities: list[Entity],
    selected: list[int],
    master_key: bytes,
) -> dict[str, Any]:
    """Encrypt selected source segments into an authenticated offline package."""
    validate_data_key(master_key)
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise CryptoPackageError("Document exceeds the supported encryption size.")
    spans = selected_segments(text, entities, selected)
    if not spans:
        raise CryptoPackageError("Select at least one detected entity to encrypt.")
    if len(spans) > MAX_RECORDS:
        raise CryptoPackageError("Document contains too many selected entity occurrences.")

    document_id = secrets.token_hex(16)
    package: dict[str, Any] = {
        "format": DOCUMENT_FORMAT,
        "version": DOCUMENT_VERSION,
        "algorithm": DOCUMENT_ALGORITHM,
        "document_id": document_id,
        "key_derivation": KEY_DERIVATION.copy(),
    }
    prefix = secrets.token_bytes(4)
    records: list[dict[str, Any]] = []
    edits: list[tuple[int, int, str]] = []
    for sequence, (start, end, entity_type) in enumerate(spans, start=1):
        record_id = f"r{sequence:06d}"
        placeholder = f"[[PG-ENC:v1:{document_id}:{record_id}]]"
        edits.append((start, end, placeholder))
        records.append({
            "id": record_id,
            "entity_type": _entity_type(entity_type),
            "start": start,
            "end": end,
            "placeholder": placeholder,
            # A random per-document prefix and monotonic counter guarantee that
            # every nonce under the derived per-document AES key is distinct.
            "nonce": b64encode(prefix + sequence.to_bytes(8, "big")),
        })

    protected_text = text
    for start, end, placeholder in reversed(edits):
        protected_text = protected_text[:start] + placeholder + protected_text[end:]
    if len(protected_text.encode("utf-8")) > MAX_PROTECTED_TEXT_BYTES:
        raise CryptoPackageError("Encrypted document package exceeds the supported size.")
    package["protected_text"] = protected_text
    package["protected_text_sha256"] = hashlib.sha256(protected_text.encode("utf-8")).hexdigest()

    aes = AESGCM(_document_key(master_key, document_id))
    nonce_values: set[bytes] = set()
    for record, (start, end, _) in zip(records, spans, strict=True):
        nonce = b64decode(record["nonce"], max_bytes=12)
        if nonce in nonce_values:
            raise CryptoPackageError("Nonce collision detected; encryption was stopped.")
        nonce_values.add(nonce)
        ciphertext = aes.encrypt(nonce, text[start:end].encode("utf-8"), _record_aad(package, record))
        record["ciphertext"] = b64encode(ciphertext)
    package["records"] = records
    return package


def decrypt_package(package: dict[str, Any], master_key: bytes) -> str:
    """Authenticate every record before returning any reconstructed plaintext."""
    validate_data_key(master_key)
    if not isinstance(package, dict) or set(package) != PACKAGE_FIELDS:
        raise CryptoPackageError("Encrypted document package is malformed.")
    if package.get("format") != DOCUMENT_FORMAT:
        raise CryptoPackageError("Unsupported encrypted document package.")
    if type(package.get("version")) is not int or package["version"] != DOCUMENT_VERSION:
        raise CryptoPackageError("Unsupported encrypted document version.")
    if package.get("algorithm") != DOCUMENT_ALGORITHM or package.get("key_derivation") != KEY_DERIVATION:
        raise CryptoPackageError("Unsupported encrypted document algorithms.")
    document_id = validate_package_identifier(package.get("document_id"))
    protected_text = package.get("protected_text")
    records = package.get("records")
    if (not isinstance(protected_text, str)
            or len(protected_text.encode("utf-8")) > MAX_PROTECTED_TEXT_BYTES
            or not isinstance(records, list) or not 1 <= len(records) <= MAX_RECORDS):
        raise CryptoPackageError("Encrypted document package is incomplete or too large.")
    digest = hashlib.sha256(protected_text.encode("utf-8")).hexdigest()
    claimed_digest = package.get("protected_text_sha256")
    if (not isinstance(claimed_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", claimed_digest)
            or not hmac.compare_digest(digest, claimed_digest)):
        raise AuthenticationFailure("Encrypted document content was modified.")

    aes = AESGCM(_document_key(master_key, document_id))
    nonce_values: set[bytes] = set()
    restored: list[tuple[int, int, str]] = []
    seen_ids: set[str] = set()
    marker_prefix = f"[[PG-ENC:v1:{document_id}:"
    marker_pattern = re.compile(re.escape(marker_prefix) + r"(r\d{6})\]\]")
    marker_matches = list(marker_pattern.finditer(protected_text))
    markers_by_id = {match.group(1): match for match in marker_matches}
    if len(marker_matches) != len(records) or len(markers_by_id) != len(marker_matches):
        raise AuthenticationFailure("Encrypted document placeholders were changed.")
    for record in records:
        if not isinstance(record, dict) or set(record) != RECORD_FIELDS:
            raise CryptoPackageError("Encrypted document record is malformed.")
        record_id = record.get("id")
        entity_type = record.get("entity_type")
        start, end = record.get("start"), record.get("end")
        placeholder = record.get("placeholder")
        if (not isinstance(record_id, str) or re.fullmatch(r"r\d{6}", record_id) is None
                or record_id in seen_ids or _entity_type(entity_type) != entity_type
                or type(start) is not int or type(end) is not int or start < 0 or end <= start
                or placeholder != f"{marker_prefix}{record_id}]]"):
            raise CryptoPackageError("Encrypted document record metadata is invalid.")
        seen_ids.add(record_id)
        marker_match = markers_by_id.get(record_id)
        if marker_match is None or marker_match.group(0) != placeholder:
            raise AuthenticationFailure("Encrypted document placeholders were changed.")
        nonce = b64decode(record.get("nonce", ""), max_bytes=12)
        ciphertext = b64decode(record.get("ciphertext", ""), max_bytes=MAX_SOURCE_BYTES + 16)
        if len(nonce) != 12 or len(ciphertext) < 16 or nonce in nonce_values:
            raise CryptoPackageError("Encrypted document nonce or ciphertext is invalid.")
        nonce_values.add(nonce)
        try:
            plaintext = aes.decrypt(nonce, ciphertext, _record_aad(package, record))
            value = plaintext.decode("utf-8")
        except (InvalidTag, UnicodeDecodeError, KeyError, TypeError, ValueError) as exc:
            raise AuthenticationFailure(
                "The key is incorrect or encrypted document authentication failed."
            ) from exc
        position = marker_match.start()
        restored.append((position, position + len(placeholder), value))

    result = protected_text
    for start, end, value in sorted(restored, reverse=True):
        result = result[:start] + value + result[end:]
    if marker_prefix in result:
        raise AuthenticationFailure("Encrypted document contains unmatched placeholders.")
    return result
