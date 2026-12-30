from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = os.environ.get("PRIVACYGUARD_BASE_URL", "http://127.0.0.1:8000")
PASSPHRASE = "Synthetic Review One secure passphrase 2027!"
SAMPLE = (
    "Name: Mira Patel\n"
    "Name: Niko Das\n"
    "Email: mira.patel@example.test\n"
    "Phone: +91 98765 43210\n"
    "Notes: café, 東京, and this unselected line stay visible.\n"
)


def chrome_path() -> Path:
    configured = os.environ.get("PRIVACYGUARD_CHROME_PATH")
    candidates = [Path(configured)] if configured else []
    candidates.extend(
        [
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Google/Chrome/Application/chrome.exe",
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise RuntimeError(
        "Google Chrome was not found. Set PRIVACYGUARD_CHROME_PATH to the installed chrome.exe."
    )


def healthy() -> bool:
    try:
        with urllib.request.urlopen(f"{BASE_URL}/api/health", timeout=1) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def start_server() -> subprocess.Popen | None:
    if healthy():
        return None
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    for _ in range(100):
        if healthy():
            return process
        if process.poll() is not None:
            raise RuntimeError(f"Uvicorn exited with code {process.returncode} before health became ready.")
        time.sleep(0.25)
    process.terminate()
    raise RuntimeError("Timed out waiting for the local health endpoint.")


def expect_download(page, click, directory: Path, expected_suffix: str) -> Path:
    with page.expect_download(timeout=20_000) as result:
        click()
    download = result.value
    target = directory / download.suggested_filename
    download.save_as(target)
    assert target.suffix == expected_suffix, target.name
    assert target.stat().st_size > 0, target.name
    return target


def set_json_file(locator, filename: str, value: dict) -> None:
    locator.set_input_files(
        {
            "name": filename,
            "mimeType": "application/json",
            "buffer": json.dumps(value).encode("utf-8"),
        }
    )


def open_package(page) -> str:
    page.locator("#decrypt-button").click()
    page.wait_for_function(
        "document.querySelector('#decrypt-status').textContent !== 'Checking package authentication…'",
        timeout=30_000,
    )
    if page.locator("#decrypted-preview").is_hidden():
        raise AssertionError(f"Package opening failed: {page.locator('#decrypt-status').inner_text()}")
    return page.locator("#decrypted-preview").inner_text()


def main() -> None:
    chrome = chrome_path()
    server = start_server()
    failures: list[str] = []
    page_errors: list[str] = []
    checks: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="privacyguard-chrome-") as temp:
            output_dir = Path(temp)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(
                    executable_path=str(chrome), headless=True,
                    args=["--disable-background-networking", "--no-first-run"],
                )
                context = browser.new_context(accept_downloads=True, viewport={"width": 1440, "height": 1000})
                page = context.new_page()
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.on("console", lambda message: page_errors.append(message.text) if message.type == "error" else None)
                page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)
                assert page.title().startswith("PrivacyGuard"), page.title()
                assert page.locator("#evaluation-content").is_visible(timeout=20_000)
                assert page.locator("#evaluation-rows tr").count() > 0
                checks.append("dashboard, health, and evaluation render")

                page.locator("#document-file").set_input_files(
                    {"name": "synthetic-scorecard.txt", "mimeType": "text/plain", "buffer": SAMPLE.encode("utf-8")}
                )
                page.locator("#scan-button").click()
                page.locator("#results").wait_for(state="visible", timeout=20_000)
                rows = page.locator("#entities .entity.group")
                assert rows.count() >= 3, f"Expected several synthetic groups, found {rows.count()}"
                assert page.locator("#entities input:checked").count() == 0
                page.locator("label.select-all").click()
                assert page.locator("#entities input:checked").count() == rows.count()
                page.locator("label.select-all").click()

                first = rows.nth(0).locator("input")
                second = rows.nth(1).locator("input")
                first_box = first.bounding_box()
                second_box = second.bounding_box()
                assert first_box and second_box
                page.mouse.move(first_box["x"] + first_box["width"] / 2, first_box["y"] + first_box["height"] / 2)
                page.mouse.down()
                page.mouse.move(second_box["x"] + second_box["width"] / 2, second_box["y"] + second_box["height"] / 2, steps=5)
                page.mouse.up()
                assert page.locator("#entities input:checked").count() >= 2, "Drag selection did not select multiple groups"
                page.locator("label.select-all").click()
                checks.append("upload, detection, unchecked defaults, select-all, and drag selection")

                for output_format in ("txt", "docx", "pdf"):
                    page.locator('label.method-option:has(input[value="redact"])').click()
                    page.locator(f'label:has(input[name="output-format"][value="{output_format}"])').click()
                    file = expect_download(page, lambda: page.locator("#protect-button").click(), output_dir, f".{output_format}")
                    if output_format == "txt":
                        rendered = file.read_text(encoding="utf-8")
                    elif output_format == "docx":
                        from docx import Document
                        rendered = "\n".join(paragraph.text for paragraph in Document(file).paragraphs)
                    else:
                        import pymupdf
                        with pymupdf.open(file) as pdf:
                            rendered = "\n".join(pdf_page.get_text() for pdf_page in pdf)
                    assert "Mira Patel" not in rendered and "Niko Das" not in rendered
                    assert "[REDACTED]" in rendered
                checks.append("selective redaction and TXT/DOCX/PDF downloads")

                page.locator('label.method-option:has(input[value="encrypt"])').click()
                encrypted_path = expect_download(page, lambda: page.locator("#protect-button").click(), output_dir, ".pgenc")
                encrypted_package = json.loads(encrypted_path.read_text(encoding="utf-8"))
                encoded_package = json.dumps(encrypted_package, ensure_ascii=False)
                assert "Mira Patel" not in encoded_package and "Niko Das" not in encoded_package
                assert encrypted_package["records"]
                checks.append("selective AES-GCM package generation without selected plaintext")

                page.locator("#key-passphrase").fill(PASSPHRASE)
                key_path = expect_download(page, lambda: page.locator("#export-key").click(), output_dir, ".pgkey")
                key_package = json.loads(key_path.read_text(encoding="utf-8"))
                page.locator("#generate-key").click()
                try:
                    page.wait_for_function("!document.querySelector('#generate-key').disabled")
                except PlaywrightTimeoutError as exc:
                    raise AssertionError("Key generation remained disabled after click.") from exc
                page.locator("#key-passphrase").fill(PASSPHRASE)
                page.locator("#key-file").set_input_files(str(key_path))
                try:
                    page.wait_for_function("document.querySelector('#decrypt-status').textContent.includes('Protected key imported')")
                except PlaywrightTimeoutError as exc:
                    raise AssertionError(
                        "Protected-key import did not complete: "
                        + page.locator("#decrypt-status").inner_text()
                    ) from exc
                checks.append("protected key export and import")

                page.locator("#package-file").set_input_files(str(encrypted_path))
                page.locator("#decrypt-mode").select_option("key")
                assert open_package(page) == SAMPLE
                checks.append("encrypted document authentication and decryption")

                page.locator("#share-password").fill(PASSPHRASE)
                password_share_path = expect_download(
                    page, lambda: page.locator("#share-password-button").click(), output_dir, ".pgshare"
                )
                page.locator("#package-file").set_input_files(str(password_share_path))
                page.locator("#decrypt-mode").select_option("password")
                page.locator("#open-password").fill(PASSPHRASE)
                assert open_package(page) == SAMPLE
                checks.append("password share and recovery")

                page.locator("#recipient-passphrase").fill(PASSPHRASE)
                page.locator("#generate-recipient").click()
                page.locator("#recipient-output").wait_for(state="visible", timeout=30_000)
                public_pem = page.locator("#public-key-output").input_value()
                private_package = json.loads(
                    expect_download(page, lambda: page.locator("#download-private-key").click(), output_dir, ".pgpriv").read_text(encoding="utf-8")
                )
                page.locator("#recipient-public-key").fill(public_pem)
                recipient_share_path = expect_download(
                    page, lambda: page.locator("#share-recipient-button").click(), output_dir, ".pgshare"
                )
                page.locator("#package-file").set_input_files(str(recipient_share_path))
                page.locator("#decrypt-mode").select_option("recipient")
                set_json_file(page.locator("#private-key-file"), "recipient.pgpriv", private_package)
                page.locator("#private-key-passphrase").fill(PASSPHRASE)
                assert open_package(page) == SAMPLE
                checks.append("recipient key generation, RSA-OAEP share, and recovery")

                page.locator("#forget-key").click()
                assert "reference cleared" in page.locator("#key-status").inner_text()
                assert page.locator("#share-password-button").is_disabled()
                checks.append("key reference can be cleared from the active page")

                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(250)
                dimensions = page.evaluate("({width: innerWidth, scroll: document.documentElement.scrollWidth})")
                assert dimensions["scroll"] <= dimensions["width"] + 1, dimensions
                checks.append("mobile viewport has no page-level horizontal overflow")
                if page_errors:
                    failures.extend(page_errors)
                context.close()
                browser.close()
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
    if failures:
        raise RuntimeError("Chrome console/page errors: " + "; ".join(failures))
    print(json.dumps({"chrome": str(chrome), "checks": checks, "result": "PASS"}, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, RuntimeError, PlaywrightTimeoutError) as error:
        print(f"Chrome UI verification FAILED: {error}", file=sys.stderr)
        raise SystemExit(1) from error
