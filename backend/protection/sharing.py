from __future__ import annotations

import hmac
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from backend.protection.crypto_utils import (
    AuthenticationFailure,
    CryptoPackageError,
    b64decode,
    b64encode,
    canonical_json,
    protect_secret,
    unprotect_secret,
    validate_data_key,
    validate_package_identifier,
)
from backend.protection.encryption import DOCUMENT_FORMAT, DOCUMENT_VERSION, decrypt_package
from backend.protection.key_management import (
    load_recipient_private_key,
    load_recipient_public_key,
    recipient_fingerprint,
)

PASSWORD_SHARE_FORMAT = "privacyguard-password-share"
RECIPIENT_SHARE_FORMAT = "privacyguard-recipient-share"
SHARE_VERSION = 1
PASSWORD_SHARE_FIELDS = {"format", "version", "document_id", "document", "key_envelope"}
RECIPIENT_SHARE_FIELDS = {
    "format", "version", "document_id", "document", "recipient_fingerprint", "wrapped_key",
}


def _document_id(package: dict[str, Any]) -> str:
    if (not isinstance(package, dict) or package.get("format") != DOCUMENT_FORMAT
            or type(package.get("version")) is not int or package.get("version") != DOCUMENT_VERSION):
        raise CryptoPackageError("Unsupported encrypted document package.")
    return validate_package_identifier(package.get("document_id"))


def _oaep_label(document_id: str) -> bytes:
    return canonical_json({
        "format": RECIPIENT_SHARE_FORMAT,
        "version": SHARE_VERSION,
        "document_id": document_id,
        "purpose": "PrivacyGuard document key wrap",
    })


def share_with_password(package: dict[str, Any], master_key: bytes, password: str) -> dict[str, Any]:
    validate_data_key(master_key)
    # Refuse to wrap a key around a malformed package or one it does not open.
    decrypt_package(package, master_key)
    document_id = _document_id(package)
    envelope = protect_secret(
        master_key, "aes-256-gcm-key", password, f"password-share:{document_id}",
    )
    return {
        "format": PASSWORD_SHARE_FORMAT,
        "version": SHARE_VERSION,
        "document_id": document_id,
        "document": package,
        "key_envelope": envelope,
    }


def open_password_share(share: dict[str, Any], password: str) -> str:
    if not isinstance(share, dict) or set(share) != PASSWORD_SHARE_FIELDS:
        raise CryptoPackageError("Password-protected package is malformed.")
    if (share.get("format") != PASSWORD_SHARE_FORMAT
            or type(share.get("version")) is not int or share.get("version") != SHARE_VERSION):
        raise CryptoPackageError("Unsupported password-protected package version.")
    document_id = validate_package_identifier(share.get("document_id"))
    if _document_id(share.get("document")) != document_id:
        raise AuthenticationFailure("Password-protected package metadata does not match.")
    key = unprotect_secret(
        share.get("key_envelope"), password, "aes-256-gcm-key", f"password-share:{document_id}",
    )
    return decrypt_package(share["document"], key)


def share_with_recipient(
    package: dict[str, Any],
    master_key: bytes,
    public_key_pem: str,
) -> dict[str, Any]:
    validate_data_key(master_key)
    decrypt_package(package, master_key)
    document_id = _document_id(package)
    public_key = load_recipient_public_key(public_key_pem)
    wrapped_key = public_key.encrypt(
        master_key,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=_oaep_label(document_id),
        ),
    )
    return {
        "format": RECIPIENT_SHARE_FORMAT,
        "version": SHARE_VERSION,
        "document_id": document_id,
        "document": package,
        "recipient_fingerprint": recipient_fingerprint(public_key),
        "wrapped_key": b64encode(wrapped_key),
    }


def open_recipient_share(
    share: dict[str, Any],
    private_key_package: dict[str, Any],
    private_key_passphrase: str,
) -> str:
    if not isinstance(share, dict) or set(share) != RECIPIENT_SHARE_FIELDS:
        raise CryptoPackageError("Recipient-protected package is malformed.")
    if (share.get("format") != RECIPIENT_SHARE_FORMAT
            or type(share.get("version")) is not int or share.get("version") != SHARE_VERSION):
        raise CryptoPackageError("Unsupported recipient-protected package version.")
    document_id = validate_package_identifier(share.get("document_id"))
    package = share.get("document")
    if _document_id(package) != document_id:
        raise AuthenticationFailure("Recipient-protected package metadata does not match.")
    private_key = load_recipient_private_key(private_key_package, private_key_passphrase)
    if not isinstance(share.get("recipient_fingerprint"), str) or not hmac.compare_digest(
        share["recipient_fingerprint"], recipient_fingerprint(private_key.public_key()),
    ):
        raise AuthenticationFailure("This private key is not for the intended recipient.")
    wrapped_key = b64decode(share.get("wrapped_key", ""), max_bytes=1024)
    if len(wrapped_key) != private_key.key_size // 8:
        raise CryptoPackageError("Wrapped document key has an invalid length.")
    try:
        key = private_key.decrypt(
            wrapped_key,
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=_oaep_label(document_id),
            ),
        )
    except ValueError as exc:
        raise AuthenticationFailure("Recipient key authentication failed.") from exc
    return decrypt_package(package, validate_data_key(key))
