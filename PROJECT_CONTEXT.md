# PrivacyGuard — Project Context for Codex

> This file summarizes the project background, current decisions and Review 1 requirements.
> It describes the plan, not proof that features have already been implemented. Update status only after inspecting the repository and running tests.

## 1. Project overview

**Project:** PrivacyGuard  
**Type:** Product-oriented major project  
**Purpose:** Accept user-provided text documents, detect personally identifiable or otherwise sensitive information (PII), classify detected entities, and let users protect selected information.

A key planned capability is **selective, reversible encryption**: selected sensitive values are encrypted while the rest of the document remains readable. An authorized recipient can later decrypt those values using the required key or password.

## 2. Review 1 requirements

The uploaded SRM Institute document, *Instructions to Students for the First Review (Review 1) — Product-oriented Projects*, states:

- Review date: **9 January 2027**.
- Stage: End of Sprint 1.
- Weightage: 10% of the Continuous Learning Assessment.
- Presentation: 20 minutes, including a live Sprint 1 MVP demonstration and panel questions.
- Evaluation is individual, even though students work as a team.
- Expected readiness target: **TRL 2–3**.

### TRL expectations

- **TRL 2 — Concept Formulation:** The concept is formulated and supported by design and analysis. Evidence includes refined product backlog, architecture HLD and LLD, functional document, UI design and feasibility.
- **TRL 3 — Proof of Concept:** Critical features are demonstrated working in a laboratory setting. Evidence includes a live Sprint 1 MVP demonstration and passing functional test cases for Sprint 1 user stories.

Do not claim TRL 3 based only on designs, mockups or an interface. Critical features must work and relevant functional tests must pass.

### Review 1 deliverables

1. Refined product backlog in MS Planner, with complete user stories, acceptance criteria, priorities and estimates.
2. Sprint backlog with committed Sprint 1 stories, acceptance criteria, tasks and task owners.
3. Daily scrum reports for each working day in MS Planner/OneNote.
4. Architecture document containing HLD and LLD with descriptions and diagram legends.
5. Functional document containing functional and non-functional requirements traced to user stories.
6. UI screens or wireframes consistent with the architecture.
7. Live MVP demonstration.
8. Functional test-case document with expected and actual results and pass/fail status.
9. Sprint retrospective: what went well, what did not, and Sprint 2 actions.
10. TRL declaration with evidence.
11. Initial IEEE-format research article draft or patent document.
12. Sustainability setup: chosen carbon-measurement tool installed and one test run logged; baseline measurement due at Review 2.

The suggested presentation covers project vision, backlog, sprint backlog, scrum updates, architecture, functional document/UI, MVP demo, test results, retrospective, TRL, research article/patent progress and sustainability setup.

### Review rubric

The uploaded common Review 1 rubric allocates 10 marks across:
- PO2 problem analysis: 1
- PO3 requirements/design: 2
- PO4 investigation/MVP: 2
- PO9 individual and team work: 1
- PO10 communication/documentation: 1
- PO10 oral presentation: 2
- PO11 project management: 1

The panel evaluates each student individually. Each person should explain their own contribution accurately. Do not fabricate task ownership, attendance, implementation or test results. The team has two members, but currently only one member is doing the technical implementation. Represent actual responsibilities honestly in records.

## 3. Agreed technology choices

These are planned choices, not evidence of completed implementation.

| Layer / concern | Current choice |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python with FastAPI |
| Database | SQLite initially |
| Pattern detection | Python regular expressions (Regex) |
| Rule-based detection | Custom Python rules and recognizers |
| NLP / NER | spaCy initially |
| Initial spaCy model candidate | `en_core_web_sm` |
| TXT extraction | Python text/file handling |
| CSV extraction | Python CSV module or Pandas |
| PDF extraction | PyMuPDF (candidate) |
| DOCX extraction | python-docx |
| Encryption | AES-256-GCM |
| Architecture style | Modular monolith |
| API communication | REST APIs |

Hardware is limited. Prefer CPU-friendly, small models and avoid requiring a GPU. Load the NLP model once at application startup rather than once per request. Avoid unnecessarily large transformer models in the initial implementation.

## 4. Detection approach

The intended system is a **hybrid detection pipeline**. Pattern-based and rule-based detection are related: pattern matching (such as Regex) is one technique within rule-based detection, but the project may describe them as separate stages because they have distinct responsibilities.

### 4.1 Pattern-based detection

Use Regex and structured patterns to identify values with recognizable formats, for example:
- Email addresses.
- Phone numbers.
- Other structured identifiers where appropriate and supported by carefully designed patterns.

Regex is predictable for structured formats but does not understand language context and may produce false positives.

### 4.2 Rule-based detection

Use explicit rules, keywords, labels and validation conditions. Examples:
- A value after `Name:` may be a PERSON candidate.
- A value after `Address:` may be an ADDRESS candidate.
- Context keywords can help identify likely sensitive fields.
- Custom recognizers can be added for project-relevant identifiers.

Rules can catch cases not covered by a simple format pattern, but may miss unusual wording or unlabelled entities.

### 4.3 NLP-based detection

Use spaCy Named Entity Recognition (NER) to identify contextual entities such as PERSON, ORG and location entities. NER predictions are not automatically PII and must be mapped to the project's own sensitive-information categories. Pretrained models can miss unusual names, local entities, domain-specific terms and some Indian personal-data formats. Do not claim perfect detection.

### 4.4 Consolidation and classification

Combine results from Regex, custom rules and spaCy. Normalize entity labels into the project's own categories, resolve duplicate or overlapping detections, and preserve character offsets (start/end positions) so selected values can be replaced or encrypted accurately.

A common internal detection record should ideally contain:
- `entity_text` (handle carefully; avoid unnecessary logging)
- `entity_type`
- `start`
- `end`
- `source` (regex, rule or NLP)
- `score` / confidence if available
- Any validation or metadata required by the protection layer

Avoid storing or logging raw sensitive values unnecessarily.

## 5. NLP abstraction and future replaceability

The current choice is spaCy, but the architecture must make it possible to switch to Stanza later without rewriting the rest of the application.

Use a common NLP interface/adapter contract. Every NLP adapter should accept text and return a normalized list of entities with common fields such as entity type and character offsets.

Potential design:
- `nlp_interface.py` — common interface / contract.
- `spacy_detector.py` — initial spaCy implementation.
- A future `stanza_detector.py` — optional future implementation.

Other modules should call the interface, not import spaCy directly. Keep model-specific labels and offsets normalized in the adapter.

spaCy was selected initially because it has a straightforward Python API, useful NER support, rule-matching facilities and a small English model option. Stanza remains a possible future alternative, especially if multilingual requirements become important. This was a theoretical choice based on constraints; no comparative benchmark has been conducted or claimed.

## 6. File formats and extraction

Planned input formats:
- TXT
- CSV
- PDF
- DOCX

Each extractor should return a predictable text representation for downstream detection. Keep extraction separate from detection.

Implementation considerations:
- Validate file type and size.
- Handle malformed or empty files gracefully.
- Preserve document/row/paragraph context where feasible.
- Preserve offsets or a mapping between extracted text and source content if needed for accurate selective replacement.
- PDF and DOCX layout/formatting may not be perfectly preserved by simple text extraction and regeneration. Be explicit about supported output behavior and test it.
- For CSV, consider cell-level positions and reconstruct the CSV carefully rather than flattening everything without a mapping.

Do not claim all four formats work until each is implemented and tested.

## 7. Privacy protection features

### 7.1 Masking

Replace selected sensitive values with readable placeholders, for example:
- `Rahul Kumar` → `[PERSON]`
- `rahul@example.com` → `[EMAIL]`

Masking is not reversible from the output alone unless a separate mapping is deliberately retained. Do not retain such a mapping by default.

### 7.2 Anonymization

Provide privacy-preserving transformations such as removal, generalization or pseudonymization where appropriate. Be precise: replacing a value with a stable token may be pseudonymization, not necessarily irreversible anonymization. Avoid claiming that data is anonymous without assessing re-identification risk.

### 7.3 Selective encryption

The agreed direction is **selective encryption only**: the user chooses detected sensitive entities to encrypt; the rest of the document remains readable.

Use authenticated encryption such as AES-256-GCM. For each encrypted value, store the ciphertext and required nonce and authentication tag, together with a safe placeholder/reference and entity metadata needed to restore the value to the correct location. Use a fresh unique nonce for each encryption under a given key. Never reuse nonces with the same AES-GCM key.

The encryption key must not be stored alongside the encrypted document in a way that gives an attacker both. Never log keys or plaintext sensitive values. Design key handling carefully and document the threat model.

### 7.4 Decryption and sharing

The user selected **both sharing options**:

1. **Recipient-based sharing:** The sender shares the protected document and grants a specific recipient access to the decryption key. A sound future design is envelope encryption: encrypt selected values with a random data-encryption key (DEK), then wrap the DEK for the recipient using public-key cryptography.
2. **Password-based sharing:** The sender protects access to the decryption key using a password-derived key. Use a suitable password-based key derivation function such as Argon2id or scrypt, with a unique salt and appropriate parameters. Do not use a raw password directly as an AES key.

The recipient must be able to decrypt only with the required key/password. Share the encrypted document and key through appropriately separate/secure channels. Authentication tags must be verified before accepting decrypted plaintext.

These are planned later-sprint features, not necessarily Review 1 MVP features.

## 8. Proposed high-level system workflow

1. User enters text or uploads TXT, CSV, PDF or DOCX.
2. Input validation checks file type and basic constraints.
3. Format-specific extractor obtains text and relevant source-position mapping.
4. Preprocessing normalizes text without losing offsets needed for protection.
5. Pattern detector finds structured values using Regex.
6. Rule detector applies keywords, labels, custom patterns and validation rules.
7. spaCy NER identifies contextual entities.
8. Detection results are consolidated, deduplicated and classified.
9. User reviews detected entities and selects which values to protect.
10. Protection module applies the selected operation: masking, anonymization or selective encryption.
11. Output generator produces a protected document/file.
12. In a later sprint, authorized decryption restores selected encrypted values.
13. Evaluation tooling compares predictions with labelled ground truth.

Detection evaluation is primarily a development/research evaluation activity, not necessarily a step every end user must execute.

## 9. Review 1 MVP scope

Prioritize a small, reliable, demonstrable end-to-end workflow:

1. Set up FastAPI and the HTML/CSS/JavaScript frontend.
2. Implement file upload and validation.
3. Implement TXT, CSV, PDF and DOCX extraction if feasible within the sprint; clearly disclose any unsupported or incomplete format.
4. Implement Regex-based detection for common structured PII.
5. Implement custom rule-based detection.
6. Integrate spaCy NER if feasible for the sprint and available hardware.
7. Consolidate and classify detected entities.
8. Allow the user to review/select detected entities.
9. Implement masking for selected entities.
10. Generate/download protected output.
11. Write and run functional tests with truthful actual results.

Do not let advanced encryption/sharing or extensive NLP experimentation delay the core MVP. They remain part of the broader project plan. Do not mark a feature complete or a test as PASS until it has actually been implemented and executed.

## 10. Suggested modular project structure

This is a proposal. Inspect the actual repository before creating, moving or overwriting files.

```text
PrivacyGuard/
├── PROJECT_CONTEXT.md
├── README.md
├── requirements.txt
├── .gitignore
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── script.js
├── backend/
│   ├── main.py
│   ├── api/
│   │   ├── upload.py
│   │   ├── detection.py
│   │   └── protection.py
│   ├── extraction/
│   │   ├── txt_reader.py
│   │   ├── csv_reader.py
│   │   ├── pdf_reader.py
│   │   └── docx_reader.py
│   ├── detection/
│   │   ├── regex_detector.py
│   │   ├── rule_detector.py
│   │   ├── nlp_interface.py
│   │   ├── spacy_detector.py
│   │   └── classifier.py
│   ├── protection/
│   │   ├── masking.py
│   │   ├── anonymization.py
│   │   └── encryption.py
│   ├── database/
│   │   └── db.py
└── tests/
```

Add key-management and sharing modules in a later sprint when encryption is implemented. Keep modules cohesive and avoid unnecessary abstractions or files.

## 11. Team and contribution context

There are two students on the project team. At present, only one student is handling the technical implementation. Project records and review presentations should accurately describe each member's real responsibilities and contributions. Do not fabricate coding tasks, test execution, attendance or ownership for either member. If the other student contributes to research, testing, planning, UI, documentation or review preparation, describe those actual contributions accurately.

## 12. Literature survey context

The team's existing literature-survey notes list these papers/topics:

1. **TABOO: Detecting Unstructured Sensitive Information Using Recursive Neural Networks (2017)** — context-based detection in unstructured text.
2. **Sensitive Information Detection Based on Convolution Neural Network and Bi-Directional LSTM (2020)** — ML-based identification in electronic documents.
3. **PIDS: An Essential Personal Information Detection System for Small Business Enterprise (2021)** — pattern-based personal-information detection in enterprise files/folders.
4. **Is Your Model Sensitive? SPEDAC: A New Resource for the Automatic Classification of Sensitive Personal Data (2023)** — sensitive personal-data classification.
5. **Exploring the Application of Large Language Models in Detecting and Protecting Personally Identifiable Information in Archival Data: A Comprehensive Study (2023)** — ML and LLM approaches to PII detection.
6. **Privacy Leak Detection in LLM Interactions with a User-Centric Approach (2024)** — contextual PII detection; the notes identify PA-BERT-BiLSTM-CRF.
7. **Securing Data at Rest: Using ML-Driven Personally Identifiable Information (PII) Detection and Privacy-Preserving Techniques (2024)** — PII detection across structured, semi-structured and unstructured data.
8. **Optimal Data Privacy Protection: K-Anonymity Approach (2024)** — anonymization and information-loss considerations.
9. **PriSM: Privacy-Preserving Social Media Text Processing and Analytics Framework (2024)** — anonymization/de-identification pipeline.
10. **Approaches for Anonymization Methods in IoT Preservation Privacy (2025)** — masking, pseudonymization, differential privacy and encryption.
11. **System and Method for Automated Redaction of Personal Identifiable Information Using Responsible AI and Computer Vision (2026)** — image/OCR-based PII redaction.
12. **Privacy-Preserving Deep Learning NLP Models for Cancer Registries (2021)** — privacy-preserving NLP for clinical text.
13. **Ensuring Privacy in the Labour Market: Towards Full Compliance with LGPD and GDPR (2025)** — anonymization, pseudonymization and privacy-risk assessment.
14. **Privacy-Preserving Artificial Intelligence: Challenges, Techniques, and Trade-offs (2026)** — privacy techniques and trade-offs.

These titles and descriptions come from the team's literature-survey notes and have not been independently verified here. Verify bibliographic details and paper contents before using them as authoritative citations in the final research article.

## 13. College templates and reference documents

The team has uploaded these documents in the ChatGPT project. If copies are available locally, place them in a `docs/` folder and inspect them before drafting deliverables.

- **Architecture Document template:** asks for an application architecture choice (microservices, event-driven, serverless or monolithic), supporting diagrams, database ER diagram/schema design, and a data exchange contract (frequency, datasets and exchange modes).
- **Functional Document template:** Introduction, Product Goal, Demography (Users, Location), Business Processes, Features with Description and User Story, Authorization Matrix and Assumptions.
- **Functional Test Case Excel template:** Feature, Test Case, Steps to execute test case, Expected Output, Actual Output, Status and More Information.
- **Sample product-oriented project PDF:** an example report with sprint planning, functional/architecture documentation, UI, test cases and sprint evidence. Treat it as an example, not PrivacyGuard's actual implementation.
- **Sprint Retrospective Excel template.**
- **Compiled Keywords of SDG Mapping for publications Excel file.**
- **Review 1 instructions for product-oriented projects.**
- **Review 1 common rubrics for product and research projects.**
- **Literature survey notes.**

## 14. Instructions for Codex

When working in this repository:

1. **Inspect before editing.** First list current files and read existing code. Do not assume the folder is empty or that this proposed structure already exists.
2. Do not delete or overwrite existing work without explaining why and asking first.
3. Keep implementation appropriate for limited CPU/RAM resources.
4. Prefer simple, maintainable Python code and small dependencies.
5. Keep file extraction, detection, classification, protection and API routes separate.
6. Keep spaCy behind the NLP adapter interface so Stanza can be introduced later.
7. Preserve character offsets or a reliable mapping so selected entities can be protected accurately.
8. Treat uploaded files and contents as untrusted input. Validate file types, sizes and parsing errors.
9. Do not expose sensitive document contents in logs, debug output, analytics or exception messages.
10. Never hard-code cryptographic keys, passwords or secrets. Never commit `.env` files or secret material.
11. Use authenticated encryption correctly; never reuse an AES-GCM nonce with the same key.
12. Add tests for normal cases, edge cases, overlapping detections, invalid files and protection/decryption behavior.
13. Run tests and report actual outcomes. Never invent passing results.
14. Explain important design choices and commands so the student can understand and defend the implementation in the review.
15. Work incrementally. Before major changes, state the files to be changed and the expected result.
16. Keep a concise implementation-status section up to date, distinguishing `planned`, `in progress`, `implemented` and `tested`.

## 15. Current implementation status

**Hybrid detection, grouping, masking, evaluation smoke baseline, and protected-document generation implemented.** Python 3.12.10 is at `.venv\Scripts\python.exe`; spaCy 3.8.21 and `en_core_web_sm` 3.8.0 are installed there. Current full functional suite: **46 passed** using `.venv\Scripts\python.exe -m pytest -q`. The latest work adds independent TXT, DOCX, and PDF output adapters over the same protected text. All 12 input/output format pairings are covered by an end-to-end API test; DOCX/PDF outputs are reopened and checked. MIME types, download names, Unicode punctuation/currency, multiline content, empty documents, multi-page PDF wrapping, invalid formats, and generation errors are covered. No dependency or Python-version change was made. A live Uvicorn smoke check reported health `ok` and NLP enabled, served the page and script, and passed TXT upload → analyze → select → mask → TXT/DOCX/PDF generation; each download returned HTTP 200 with checked MIME type, filename, and masked content. Partial LOCATION spans overlapping PERSON are suppressed; nested partial PERSON spans fold into the containing full-name record at matching positions; distinct offsets remain separate. NER entities are clipped at extracted-text line boundaries to prevent following labels from being included in values. Standalone academic disciplines/headings are filtered while explicitly named departments, companies, and institutions remain eligible. Live current-app scan of the synthetic check returned Ananya Sharma as full PERSON (2 occurrences), Rahul Verma as full PERSON (2 occurrences), no separate Ananya/Verma detections, no standalone Computer Science and Engineering ORG, and both named departments as ORG. Repeated email grouping and masking also passed live. Separate evaluation: **4 synthetic documents / 8 labelled entities**, TP=8, FP=0, FN=0, precision=1.0, recall=1.0, F1=1.0; smoke baseline only, not general accuracy evidence. `PrivacyGuard4.pdf` and the exact earlier long source document were not found in the repository/attachments, so current scan uses a documented synthetic fixture based on the reported examples. The uploaded `privacyguard-masked.txt` regression sample was not present in the available attachment directory. An interactive browser click/download has not been manually verified.

| Feature | Status |
|---|---|
| Frontend | Compact group rows with unchecked-by-default checkboxes, count/method badges, and TXT/DOCX/PDF output selection; static assets tested; interactive browser click/download not manually verified |
| FastAPI backend | Live health, grouped analyze, all-occurrence masking, and output-generation routes tested |
| TXT extraction | Implemented; covered by upload workflow tests and live HTTP check |
| CSV extraction | Implemented; automated extraction/masking test passed; source structure not preserved |
| PDF extraction | Implemented via PyMuPDF; automated extraction test passed; layout not preserved |
| DOCX extraction | Implemented via python-docx; automated extraction test passed; layout not preserved |
| Regex detection | Email and phone implemented; Indian mobile forms validated; tests passed |
| Custom rule detection | Adjacent first/last name consolidation with component offsets; validated DOB dates; tests passed |
| spaCy NER | Implemented using `en_core_web_sm` 3.8.0 and spaCy 3.8.21; CPU path tested; optional fallback tested |
| Classification/result merging | Partial PERSON/LOCATION containment resolved by offsets; nested partial PERSON folded into full-name occurrence; line boundary clipping; department/org handling covered; tests passed |
| Grouped presentation | Category/value grouping with count, all methods and per-occurrence offsets implemented; tests passed |
| Masking | Group selection masks all distinct occurrences; duplicate/overlap safe; tests and live API checks passed |
| Protected output generation | TXT, DOCX, and PDF adapters accept the shared protected text; input/output formats are independent; MIME types, filenames, content, empty input, errors, and multi-page PDF tested |
| Detection evaluation | Separate exact-category-and-span evaluator; 4 synthetic docs / 8 labels; TP 8, FP 0, FN 0, precision 1.0, recall 1.0, F1 1.0; limited smoke baseline only |
| Anonymization | Planned; implementation not verified |
| Selective AES-256-GCM encryption | Planned; implementation not verified |
| Recipient-based sharing | Planned; implementation not verified |
| Password-based sharing | Planned; implementation not verified |
| Functional tests | 46 passed using `.venv` Python 3.12.10; full suite executed after output-generation changes |

---

## First task for Codex

Read this file and inspect the actual repository. Summarize the current project state, identify existing code and missing components, point out inconsistencies between this plan and the repository, and propose a small, ordered implementation plan for the Review 1 MVP. **Do not modify files until the user approves the plan.**
