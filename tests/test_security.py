from __future__ import annotations

import base64
import copy
import hashlib
import io
import json

import fitz
import pytest
from docx import Document
from fastapi.testclient import TestClient

from backend.detection.grouping import group_entities
from backend.detection.pipeline import Entity, detect
from backend.main import app
from backend.protection.crypto_utils import AuthenticationFailure, CryptoPackageError
from backend.protection.encryption import decrypt_package, encrypt_selected
from backend.protection.key_management import (
    export_data_key,
    generate_data_key,
    generate_recipient_keypair,
    import_data_key,
    load_recipient_public_key,
)
from backend.output.generate import generate_output
from backend.protection.sharing import (
    open_password_share,
    open_recipient_share,
    share_with_password,
    share_with_recipient,
)

TEST_PASSPHRASE = "correct horse battery staple is a phrase"
client_for_test = TestClient(app)
client_for_test.__enter__()


def _person_selection(text: str):
    groups = group_entities(text, detect(text))
    selected = [index for index, group in enumerate(groups) if group.entity_type == "PERSON"]
    return groups, selected


def _package_for(text: str, key: bytes | None = None) -> tuple[dict, bytes]:
    groups, selected = _person_selection(text)
    flattened = [occurrence for index in selected for occurrence in groups[index].occurrences]
    chosen = list(range(len(flattened)))
    master_key = key or generate_data_key()
    return encrypt_selected(text, flattened, chosen, master_key), master_key


def test_key_generation_and_password_protected_key_export_import():
    key = generate_data_key()
    assert len(key) == 32
    bundle = export_data_key(key, TEST_PASSPHRASE)
    assert bundle["format"] == "privacyguard-protected-secret"
    assert "Argon2id" == bundle["kdf"]["name"]
    assert base64.b64encode(key).decode("ascii") not in json.dumps(bundle)
    assert import_data_key(bundle, TEST_PASSPHRASE) == key
    with pytest.raises(AuthenticationFailure):
        import_data_key(bundle, "a completely wrong passphrase")


def test_key_validation_and_protected_key_tampering_are_rejected():
    with pytest.raises(CryptoPackageError):
        import_data_key({"format": "unknown"}, TEST_PASSPHRASE)
    key = generate_data_key()
    bundle = export_data_key(key, TEST_PASSPHRASE)
    changed = copy.deepcopy(bundle)
    changed["ciphertext"] = base64.b64encode(b"tampered ciphertext" * 2).decode("ascii")
    with pytest.raises(AuthenticationFailure):
        import_data_key(changed, TEST_PASSPHRASE)
    changed = copy.deepcopy(bundle)
    changed["unexpected"] = "ignored data must not be accepted"
    with pytest.raises(CryptoPackageError):
        import_data_key(changed, TEST_PASSPHRASE)


def test_encrypts_repeated_selected_entities_and_restores_unselected_text():
    text = "Name: Alex Morgan\nEmail: alex@example.test\nName: Alex Morgan\nNotes: keep this visible"
    groups, selected_groups = _person_selection(text)
    selected_entities = [occurrence for index in selected_groups for occurrence in groups[index].occurrences]
    key = generate_data_key()
    package = encrypt_selected(text, selected_entities, list(range(len(selected_entities))), key)
    assert package["format"] == "privacyguard-encrypted-document"
    assert package["algorithm"] == "AES-256-GCM"
    assert len(package["records"]) == 2
    assert "Alex Morgan" not in package["protected_text"]
    assert "alex@example.test" in package["protected_text"]
    nonces = [record["nonce"] for record in package["records"]]
    assert len(nonces) == len(set(nonces))
    assert decrypt_package(package, key) == text


def test_encryption_uses_non_overlapping_segments_and_preserves_field_lines():
    text = "First Name: Meera\nLast Name: Iyer\nCourse: Physics"
    first = text.index("Meera")
    last = text.index("Iyer")
    full_name = Entity("PERSON", first, last + len("Iyer"), "rule",
                       ((first, first + len("Meera")), (last, last + len("Iyer"))))
    partial = Entity("PERSON", first, first + len("Meera"), "nlp")
    key = generate_data_key()
    package = encrypt_selected(text, [full_name, partial], [0, 1], key)
    assert len(package["records"]) == 2
    assert "First Name: " in package["protected_text"]
    assert "\nLast Name: " in package["protected_text"]
    assert "\nCourse: Physics" in package["protected_text"]
    assert decrypt_package(package, key) == text


def test_encrypted_document_wrong_key_tampering_and_unknown_version_fail_closed():
    text = "Name: Alex Morgan\nEmail: private@example.test"
    package, key = _package_for(text)
    wrong_key = generate_data_key()
    with pytest.raises(AuthenticationFailure):
        decrypt_package(package, wrong_key)

    tampered_text = copy.deepcopy(package)
    tampered_text["protected_text"] += " edited"
    with pytest.raises(AuthenticationFailure):
        decrypt_package(tampered_text, key)

    tampered_record = copy.deepcopy(package)
    ciphertext = base64.b64decode(tampered_record["records"][0]["ciphertext"])
    tampered_record["records"][0]["ciphertext"] = base64.b64encode(
        ciphertext[:-1] + bytes([ciphertext[-1] ^ 1])
    ).decode("ascii")
    with pytest.raises(AuthenticationFailure):
        decrypt_package(tampered_record, key)

    changed_version = copy.deepcopy(package)
    changed_version["version"] = 2
    with pytest.raises(CryptoPackageError, match="version"):
        decrypt_package(changed_version, key)


def test_encrypted_record_offsets_and_categories_are_authenticated():
    text = "Name: Alex Morgan"
    package, key = _package_for(text)
    changed = copy.deepcopy(package)
    changed["records"][0]["entity_type"] = "ORG"
    with pytest.raises(AuthenticationFailure):
        decrypt_package(changed, key)


def test_unreferenced_encrypted_placeholders_fail_closed():
    package, key = _package_for("Name: Alex Morgan")
    package["protected_text"] += f" [[PG-ENC:v1:{package['document_id']}:r999999]]"
    package["protected_text_sha256"] = hashlib.sha256(
        package["protected_text"].encode("utf-8")
    ).hexdigest()
    with pytest.raises(AuthenticationFailure, match="placeholders"):
        decrypt_package(package, key)
    changed = copy.deepcopy(package)
    changed["records"][0]["start"] += 1
    with pytest.raises(AuthenticationFailure):
        decrypt_package(changed, key)


def test_password_sharing_wraps_key_and_rejects_wrong_password_or_tampering():
    text = "Name: Alex Morgan\nNote: visible text"
    package, key = _package_for(text)
    share = share_with_password(package, key, TEST_PASSPHRASE)
    assert share["format"] == "privacyguard-password-share"
    assert base64.b64encode(key).decode("ascii") not in json.dumps(share)
    assert open_password_share(share, TEST_PASSPHRASE) == text
    with pytest.raises(AuthenticationFailure):
        open_password_share(share, "wrong password entirely")
    changed = copy.deepcopy(share)
    changed["document"]["protected_text"] += " altered"
    with pytest.raises(AuthenticationFailure):
        open_password_share(changed, TEST_PASSPHRASE)


def test_recipient_key_sharing_round_trip_and_wrong_key_rejection():
    text = "Name: Alex Morgan\nEmail: open@example.test"
    package, key = _package_for(text)
    public_pem, private_package, fingerprint = generate_recipient_keypair(TEST_PASSPHRASE)
    assert load_recipient_public_key(public_pem).key_size >= 3072
    share = share_with_recipient(package, key, public_pem)
    assert share["recipient_fingerprint"] == fingerprint
    assert open_recipient_share(share, private_package, TEST_PASSPHRASE) == text

    other_public, other_private, _ = generate_recipient_keypair(TEST_PASSPHRASE)
    del other_public
    with pytest.raises(AuthenticationFailure):
        open_recipient_share(share, other_private, TEST_PASSPHRASE)
    with pytest.raises(AuthenticationFailure):
        open_recipient_share(share, private_package, "wrong recipient key password")


def test_invalid_or_undersized_recipient_public_keys_are_rejected():
    with pytest.raises(CryptoPackageError):
        load_recipient_public_key("not a PEM key")


@pytest.mark.parametrize("output_format", ["txt", "docx", "pdf"])
def test_encrypted_document_protected_text_generates_all_output_formats(output_format):
    text = "Name: Zoë Ångström\n\nNotes: café stays readable\nCity: Bengaluru"
    groups, selected = _person_selection(text)
    key = generate_data_key()
    entities = [occurrence for index in selected for occurrence in groups[index].occurrences]
    package = encrypt_selected(text, entities, list(range(len(entities))), key)
    protected = package["protected_text"]
    assert "Zoë Ångström" not in protected
    assert "café stays readable" in protected
    generated = generate_output(protected, output_format)
    assert generated.extension == output_format
    if output_format == "txt":
        rendered = generated.content.decode("utf-8")
        assert rendered == protected
    elif output_format == "docx":
        document = Document(io.BytesIO(generated.content))
        rendered = "\n".join(paragraph.text for paragraph in document.paragraphs)
        assert rendered == protected
    else:
        with fitz.open(stream=generated.content, filetype="pdf") as document:
            rendered = "\n".join(page.get_text() for page in document)
        assert "Zoë Ångström" not in rendered
        assert "café stays readable" in rendered
        assert "PG-ENC" in rendered


def test_encrypted_package_round_trip_preserves_unicode_and_line_breaks():
    text = "First Name: Zoë\nLast Name: Ångström\n\nNotes: café and 東京"
    groups = group_entities(text, detect(text))
    selected = [index for index, group in enumerate(groups) if group.entity_type == "PERSON"]
    key = generate_data_key()
    entities = [occurrence for index in selected for occurrence in groups[index].occurrences]
    package = encrypt_selected(text, entities, list(range(len(entities))), key)
    assert "\n\nNotes:" in package["protected_text"]
    assert decrypt_package(package, key) == text


def test_security_api_encrypt_decrypt_and_share_workflows():
    text = "Name: Alex Morgan\nName: Alex Morgan\nEmail: visible@example.test"
    analyzed = client_for_test.post(
        "/api/analyze", files={"file": ("security.txt", text.encode(), "text/plain")},
    )
    assert analyzed.status_code == 200
    key = client_for_test.post("/api/security/keys/generate", json={})
    assert key.status_code == 200
    key_b64 = key.json()["key_b64"]
    groups = analyzed.json()["groups"]
    selected = [index for index, group in enumerate(groups) if group["entity_type"] == "PERSON"]
    payload = {"text": text, "groups": groups, "selected": selected, "key_b64": key_b64}

    encrypted = client_for_test.post("/api/security/encrypt", json=payload)
    assert encrypted.status_code == 200
    package = encrypted.json()["package"]
    assert "Alex Morgan" not in json.dumps(package)
    decrypted = client_for_test.post("/api/security/decrypt/key", json={
        "package": package, "key_b64": key_b64,
    })
    assert decrypted.status_code == 200 and decrypted.json()["text"] == text

    password_share = client_for_test.post("/api/security/share/password", json={
        "package": package, "key_b64": key_b64, "password": TEST_PASSPHRASE,
    })
    assert password_share.status_code == 200
    password_open = client_for_test.post("/api/security/decrypt/password", json={
        "package": password_share.json()["package"], "password": TEST_PASSPHRASE,
    })
    assert password_open.status_code == 200 and password_open.json()["text"] == text

    key_export = client_for_test.post("/api/security/keys/export", json={
        "key_b64": key_b64, "passphrase": TEST_PASSPHRASE,
    })
    assert key_export.status_code == 200
    key_import = client_for_test.post("/api/security/keys/import", json={
        "package": key_export.json()["package"], "passphrase": TEST_PASSPHRASE,
    })
    assert key_import.status_code == 200 and key_import.json()["key_b64"] == key_b64


def test_request_validation_errors_do_not_echo_key_or_password_values():
    secret = "do-not-echo-this-private-passphrase"
    response = client_for_test.post("/api/security/keys/export", json={
        "key_b64": "not-a-key", "passphrase": [secret],
    })
    assert response.status_code == 422
    assert secret not in response.text
    malformed = client_for_test.post("/api/security/keys/import", json={
        "package": {"format": "invalid"}, "passphrase": TEST_PASSPHRASE,
    })
    assert malformed.status_code == 400
    assert TEST_PASSPHRASE not in malformed.text
