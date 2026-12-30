# Testing and verification

## Automated suite

Use the project interpreter:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The functional suite covers supported document inputs, detection and grouping, selection, all protection methods, shared TXT/DOCX/PDF output, crypto package round trips, tampering and wrong-key rejection, key export/import, password and recipient sharing, UI assets, and exact-span evaluation. It does not establish detection accuracy or security against a compromised host.

Latest recorded full run: **73 passed in 21.15s** using Python 3.12.10 and pytest 9.2.0.

## Synthetic detection evaluation

Run:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_detection
```

The script reads `docs/detection_eval_synthetic.json` and writes `docs/detection_eval_results.json`. It counts a match only when entity type and exact start/end/component spans match. The corpus has separate development and heldout labels, but its size and synthetic construction make both splits smoke checks only. Do not use their precision, recall, or F1 values as general performance claims.

## Chrome UI verification

The reproducible browser check is:

```powershell
.\.venv\Scripts\python.exe scripts\verify_chrome_ui.py
```

It launches the installed Google Chrome executable with a temporary Playwright profile, starts or connects to the loopback application, and uses synthetic documents and generated test keys. It checks page rendering, upload and analysis, group selection, protection downloads, encryption, protected key export/import, password and recipient packages, decrypt operations, evaluation display, and responsive sizing. It must not use a personal browser profile or real documents. If Chrome is missing, the script exits with an explicit prerequisite error; it does not silently switch to another browser.

Latest recorded run: **PASS** with Chrome 159.0.8154.113. All checks in the script's JSON output completed, including the mobile viewport check.

## Dependency vulnerability audit

`pip-audit` is a development verification tool, not an application runtime dependency. Run it against the active project environment when installed:

```powershell
.\.venv\Scripts\python.exe -m pip_audit
```

Record its actual output and the database check date. A clean advisory result does not prove that code, cryptographic design, transitive native components, or the runtime environment are secure.
