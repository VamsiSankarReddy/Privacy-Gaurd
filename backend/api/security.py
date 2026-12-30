from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.api.selection import selection_from_payload
from backend.protection.crypto_utils import (
    CryptoPackageError,
    decode_data_key,
    encode_data_key,
)
from backend.protection.encryption import encrypt_selected, decrypt_package
from backend.protection.key_management import (
    export_data_key,
    generate_data_key,
    generate_recipient_keypair,
    import_data_key,
)
from backend.protection.sharing import (
    open_password_share,
    open_recipient_share,
    share_with_password,
    share_with_recipient,
)

router = APIRouter(prefix="/api/security", tags=["security and key management"])


class KeyRequest(BaseModel):
    key_b64: str = Field(max_length=128)
    passphrase: str = Field(max_length=1024)


class KeyImportRequest(BaseModel):
    package: dict[str, Any]
    passphrase: str = Field(max_length=1024)


class KeypairRequest(BaseModel):
    passphrase: str = Field(max_length=1024)


class SelectionRequest(BaseModel):
    text: str = Field(max_length=5 * 1024 * 1024)
    selected: list[int]
    entities: list[dict[str, Any]] = Field(default_factory=list)
    groups: list[dict[str, Any]] = Field(default_factory=list)
    key_b64: str = Field(max_length=128)


class PackageKeyRequest(BaseModel):
    package: dict[str, Any]
    key_b64: str = Field(max_length=128)


class PasswordShareRequest(BaseModel):
    package: dict[str, Any]
    key_b64: str = Field(max_length=128)
    password: str = Field(max_length=1024)


class PasswordOpenRequest(BaseModel):
    package: dict[str, Any]
    password: str = Field(max_length=1024)


class RecipientShareRequest(BaseModel):
    package: dict[str, Any]
    key_b64: str = Field(max_length=128)
    recipient_public_key_pem: str = Field(max_length=16384)


class RecipientOpenRequest(BaseModel):
    package: dict[str, Any]
    private_key_package: dict[str, Any]
    private_key_passphrase: str = Field(max_length=1024)


def _package_size(package: dict[str, Any]) -> None:
    import json

    try:
        encoded = json.dumps(package, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise CryptoPackageError("Package is malformed.") from exc
    if len(encoded) > 24 * 1024 * 1024:
        raise CryptoPackageError("Package exceeds the 24 MiB import limit.")


def _run(operation):
    try:
        return operation()
    except (CryptoPackageError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        message = str(exc)
        if not message or len(message) > 180:
            message = "The security operation could not be completed."
        raise HTTPException(400, message) from exc
    except Exception as exc:
        # Never echo request objects, keys, passwords, document text, or library
        # exceptions from cryptographic operations into API responses.
        raise HTTPException(400, "The security operation could not be completed.") from exc


@router.post("/keys/generate")
def key_generate() -> dict[str, str]:
    return {"key_b64": encode_data_key(generate_data_key())}


@router.post("/keys/export")
def key_export(request: KeyRequest) -> dict[str, Any]:
    return _run(lambda: {"package": export_data_key(decode_data_key(request.key_b64), request.passphrase)})


@router.post("/keys/import")
def key_import(request: KeyImportRequest) -> dict[str, str]:
    return _run(lambda: {"key_b64": encode_data_key(import_data_key(request.package, request.passphrase))})


@router.post("/recipients/generate")
def recipient_generate(request: KeypairRequest) -> dict[str, Any]:
    def operation() -> dict[str, Any]:
        public_pem, private_package, fingerprint = generate_recipient_keypair(request.passphrase)
        return {"public_key_pem": public_pem, "private_key_package": private_package,
                "fingerprint": fingerprint}

    return _run(operation)


@router.post("/encrypt")
def encrypt(request: SelectionRequest) -> dict[str, Any]:
    def operation() -> dict[str, Any]:
        entities, selected = selection_from_payload(
            request.text, request.selected, request.entities, request.groups,
        )
        package = encrypt_selected(request.text, entities, selected, decode_data_key(request.key_b64))
        _package_size(package)
        return {"package": package}

    return _run(operation)


@router.post("/decrypt/key")
def decrypt_with_key(request: PackageKeyRequest) -> dict[str, str]:
    def operation() -> dict[str, str]:
        _package_size(request.package)
        return {"text": decrypt_package(request.package, decode_data_key(request.key_b64))}

    return _run(operation)


@router.post("/share/password")
def password_share(request: PasswordShareRequest) -> dict[str, Any]:
    def operation() -> dict[str, Any]:
        _package_size(request.package)
        package = share_with_password(
            request.package, decode_data_key(request.key_b64), request.password,
        )
        _package_size(package)
        return {"package": package}

    return _run(operation)


@router.post("/decrypt/password")
def decrypt_password_share(request: PasswordOpenRequest) -> dict[str, str]:
    def operation() -> dict[str, str]:
        _package_size(request.package)
        return {"text": open_password_share(request.package, request.password)}

    return _run(operation)


@router.post("/share/recipient")
def recipient_share(request: RecipientShareRequest) -> dict[str, Any]:
    def operation() -> dict[str, Any]:
        _package_size(request.package)
        package = share_with_recipient(
            request.package, decode_data_key(request.key_b64), request.recipient_public_key_pem,
        )
        _package_size(package)
        return {"package": package}

    return _run(operation)


@router.post("/decrypt/recipient")
def decrypt_recipient_share(request: RecipientOpenRequest) -> dict[str, str]:
    def operation() -> dict[str, str]:
        _package_size(request.package)
        _package_size(request.private_key_package)
        return {"text": open_recipient_share(
            request.package, request.private_key_package, request.private_key_passphrase,
        )}

    return _run(operation)
