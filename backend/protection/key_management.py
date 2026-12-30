from __future__ import annotations

import hashlib

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from backend.protection.crypto_utils import (
    CryptoPackageError,
    protect_secret,
    unprotect_secret,
    validate_data_key,
)

KEY_CONTEXT = "privacyguard-aes-256-gcm-key-v1"
PRIVATE_KEY_CONTEXT = "privacyguard-recipient-private-key-v1"
RSA_MIN_BITS = 3072
RSA_MAX_BITS = 8192


def generate_data_key() -> bytes:
    return AESGCM.generate_key(bit_length=256)


def export_data_key(key: bytes, passphrase: str) -> dict:
    return protect_secret(validate_data_key(key), "aes-256-gcm-key", passphrase, KEY_CONTEXT)


def import_data_key(package: dict, passphrase: str) -> bytes:
    return validate_data_key(unprotect_secret(
        package, passphrase, "aes-256-gcm-key", KEY_CONTEXT,
    ))


def generate_recipient_keypair(passphrase: str) -> tuple[str, dict, str]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=RSA_MIN_BITS)
    public_key = private_key.public_key()
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    private_der = private_key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    private_package = protect_secret(
        private_der, "rsa-private-key-pkcs8-der", passphrase, PRIVATE_KEY_CONTEXT,
    )
    return public_pem, private_package, recipient_fingerprint(public_key)


def load_recipient_public_key(pem: str) -> rsa.RSAPublicKey:
    if not isinstance(pem, str) or len(pem.encode("utf-8")) > 16384:
        raise CryptoPackageError("Recipient public key is invalid or too large.")
    try:
        key = serialization.load_pem_public_key(pem.encode("ascii"))
    except (UnicodeEncodeError, ValueError, TypeError) as exc:
        raise CryptoPackageError("Recipient public key could not be read.") from exc
    if not isinstance(key, rsa.RSAPublicKey) or not RSA_MIN_BITS <= key.key_size <= RSA_MAX_BITS:
        raise CryptoPackageError("Recipient public key must be an RSA key of at least 3072 bits.")
    return key


def load_recipient_private_key(package: dict, passphrase: str) -> rsa.RSAPrivateKey:
    private_der = unprotect_secret(
        package, passphrase, "rsa-private-key-pkcs8-der", PRIVATE_KEY_CONTEXT,
    )
    try:
        key = serialization.load_der_private_key(private_der, password=None)
    except (ValueError, TypeError) as exc:
        raise CryptoPackageError("Protected recipient private key is malformed.") from exc
    if not isinstance(key, rsa.RSAPrivateKey) or not RSA_MIN_BITS <= key.key_size <= RSA_MAX_BITS:
        raise CryptoPackageError("Protected recipient private key uses an unsupported algorithm.")
    return key


def recipient_fingerprint(key: rsa.RSAPublicKey) -> str:
    public_der = key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return hashlib.sha256(public_der).hexdigest()
