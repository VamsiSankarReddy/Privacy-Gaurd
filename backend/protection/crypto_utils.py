from __future__ import annotations

import base64
import binascii
import json
import re
import secrets
from typing import Any

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SECRET_PACKAGE_FORMAT = "privacyguard-protected-secret"
SECRET_PACKAGE_VERSION = 1
SECRET_TYPES = frozenset({"aes-256-gcm-key", "rsa-private-key-pkcs8-der"})
SECRET_PACKAGE_FIELDS = {
    "format", "version", "secret_type", "context", "kdf", "cipher", "nonce", "ciphertext",
}
PASSWORD_MIN_CHARACTERS = 12
PASSWORD_MAX_BYTES = 1024
KDF_PROFILE = {
    "name": "Argon2id",
    "version": 19,
    "time_cost": 3,
    "memory_cost_kib": 65536,
    "parallelism": 1,
    "hash_length": 32,
}


class CryptoPackageError(ValueError):
    """Raised when a key or encrypted package is malformed or unsupported."""


class AuthenticationFailure(CryptoPackageError):
    """Raised when a key, password, nonce, ciphertext, or authenticated field is wrong."""


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def b64encode(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def b64decode(value: str, *, max_bytes: int = 20 * 1024 * 1024) -> bytes:
    if not isinstance(value, str) or len(value) > ((max_bytes + 2) // 3) * 4 + 8:
        raise CryptoPackageError("Encrypted package contains invalid encoded data.")
    try:
        decoded = base64.b64decode(value.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError, ValueError) as exc:
        raise CryptoPackageError("Encrypted package contains invalid encoded data.") from exc
    if len(decoded) > max_bytes:
        raise CryptoPackageError("Encrypted package exceeds the supported size.")
    return decoded


def validate_data_key(key: bytes) -> bytes:
    if not isinstance(key, bytes) or len(key) != 32:
        raise CryptoPackageError("An AES-256 key must contain exactly 32 bytes.")
    return key


def decode_data_key(value: str) -> bytes:
    return validate_data_key(b64decode(value, max_bytes=32))


def encode_data_key(key: bytes) -> str:
    return b64encode(validate_data_key(key))


def validate_password(password: str, *, new_password: bool = True) -> bytes:
    if not isinstance(password, str):
        raise CryptoPackageError("A password or passphrase is required.")
    encoded = password.encode("utf-8")
    if new_password and len(password) < PASSWORD_MIN_CHARACTERS:
        raise CryptoPackageError(
            f"Use a passphrase with at least {PASSWORD_MIN_CHARACTERS} characters."
        )
    if not encoded or len(encoded) > PASSWORD_MAX_BYTES:
        raise CryptoPackageError("The password or passphrase has an unsupported length.")
    return encoded


def derive_password_key(password: str, salt: bytes) -> bytes:
    secret = validate_password(password)
    if len(salt) != 16:
        raise CryptoPackageError("Encrypted package has an invalid password salt.")
    return hash_secret_raw(
        secret=secret,
        salt=salt,
        time_cost=KDF_PROFILE["time_cost"],
        memory_cost=KDF_PROFILE["memory_cost_kib"],
        parallelism=KDF_PROFILE["parallelism"],
        hash_len=KDF_PROFILE["hash_length"],
        type=Type.ID,
        version=KDF_PROFILE["version"],
    )


def _secret_aad(package: dict[str, Any]) -> bytes:
    return canonical_json({
        "format": package["format"],
        "version": package["version"],
        "secret_type": package["secret_type"],
        "context": package["context"],
        "kdf": package["kdf"],
        "cipher": package["cipher"],
        "nonce": package["nonce"],
    })


def protect_secret(secret: bytes, secret_type: str, password: str, context: str) -> dict[str, Any]:
    if secret_type not in SECRET_TYPES or not isinstance(context, str) or len(context) > 256:
        raise CryptoPackageError("Unsupported protected-key purpose.")
    if not isinstance(secret, bytes) or not secret or len(secret) > 1024 * 1024:
        raise CryptoPackageError("Protected secret has an unsupported size.")
    validate_password(password)
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    package: dict[str, Any] = {
        "format": SECRET_PACKAGE_FORMAT,
        "version": SECRET_PACKAGE_VERSION,
        "secret_type": secret_type,
        "context": context,
        "kdf": {**KDF_PROFILE, "salt": b64encode(salt)},
        "cipher": "AES-256-GCM",
        "nonce": b64encode(nonce),
    }
    derived_key = derive_password_key(password, salt)
    package["ciphertext"] = b64encode(
        AESGCM(derived_key).encrypt(nonce, secret, _secret_aad(package))
    )
    return package


def unprotect_secret(
    package: dict[str, Any],
    password: str,
    expected_type: str,
    expected_context: str,
) -> bytes:
    if (not isinstance(package, dict) or set(package) != SECRET_PACKAGE_FIELDS
            or package.get("format") != SECRET_PACKAGE_FORMAT):
        raise CryptoPackageError("Unsupported protected-key package.")
    if type(package.get("version")) is not int or package["version"] != SECRET_PACKAGE_VERSION:
        raise CryptoPackageError("Unsupported protected-key package version.")
    if package.get("secret_type") != expected_type or package.get("context") != expected_context:
        raise CryptoPackageError("Protected-key package purpose does not match this operation.")
    if package.get("cipher") != "AES-256-GCM" or not isinstance(package.get("kdf"), dict):
        raise CryptoPackageError("Unsupported protected-key algorithms.")
    kdf = package["kdf"]
    if set(kdf) != {*KDF_PROFILE, "salt"}:
        raise CryptoPackageError("Unsupported password-derivation parameters.")
    if any(kdf.get(name) != expected for name, expected in KDF_PROFILE.items()):
        raise CryptoPackageError("Unsupported password-derivation parameters.")
    salt = b64decode(kdf.get("salt", ""), max_bytes=16)
    nonce = b64decode(package.get("nonce", ""), max_bytes=12)
    ciphertext = b64decode(package.get("ciphertext", ""), max_bytes=1024 * 1024)
    if len(salt) != 16 or len(nonce) != 12 or len(ciphertext) < 16:
        raise CryptoPackageError("Protected-key package is incomplete.")
    try:
        return AESGCM(derive_password_key(password, salt)).decrypt(
            nonce, ciphertext, _secret_aad(package)
        )
    except (InvalidTag, KeyError, TypeError, ValueError) as exc:
        raise AuthenticationFailure("The passphrase is incorrect or the protected package was modified.") from exc


def validate_package_identifier(value: Any) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{32}", value) is None:
        raise CryptoPackageError("Encrypted document identifier is invalid.")
    return value
