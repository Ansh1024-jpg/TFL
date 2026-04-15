# LARA – Complete Application Architecture & Process Flow

> **LARA** = Licence Application Review Assistant  
> Automatically ingests a PHV/Taxi driver application form and its supporting documents, then produces a reviewer-ready validation report.

---

## Table of Contents

1. [Big Picture](#1-big-picture)
2. [Technology Stack](#2-technology-stack)
3. [File & Folder Map](#3-file--folder-map)
4. [Database Layer](#4-database-layer)
5. [Step-by-Step Process Flow](#5-step-by-step-process-flow)
   - [Step 0 – App Startup](#step-0--app-startup)
   - [Step 1 – User Opens the Dashboard](#step-1--user-opens-the-dashboard)
   - [Step 2 – User Uploads Documents](#step-2--user-uploads-documents)
   - [Step 3 – Backend Receives the Submission](#step-3--backend-receives-the-submission)
   - [Step 4 – Adobe OCR Extraction](#step-4--adobe-ocr-extraction)
   - [Step 5 – Gemini AI Analysis](#step-5--gemini-ai-analysis)
   - [Step 6 – Python Deterministic Rule Engine](#step-6--python-deterministic-rule-engine)
   - [Step 7 – PDF Report Generation](#step-7--pdf-report-generation)
   - [Step 8 – Frontend Polls for Status](#step-8--frontend-polls-for-status)
   - [Step 9 – Review Screen](#step-9--review-screen)
   - [Step 10 – Officer Override](#step-10--officer-override)
   - [Step 11 – Download PDF Report](#step-11--download-pdf-report)
6. [The 24 Validation Rules](#6-the-24-validation-rules)
7. [Decision Logic](#7-decision-logic)
8. [API Reference](#8-api-reference)
9. [Data Flow Diagram (Text)](#9-data-flow-diagram-text)
10. [Key Design Decisions](#10-key-design-decisions)

---

## 1. Big Picture

```
User Browser (React)
      │
      │  multipart/form-data POST
      ▼
FastAPI Backend  ──────────────────────────────────────────────────────────────
      │                                                                        │
      │ saves files to disk                                                    │
      │ creates DB record (status = Pending)                                  │
      │ kicks off background task                                              │
      │                                                                        │
      ▼ (background)                                                           │
 LaraEngine                                                                    │
      │                                                                        │
      ├─1─► Adobe PDF Services API ──► OCR text per document                  │
      │                                                                        │
      ├─2─► Gemini AI (google-generativeai) ──► structured JSON               │
      │      extracted_data + rules_check (semantic evaluation)               │
      │                                                                        │
      ├─3─► Python Rule Engine ──► 24 deterministic rule evaluations          │
      │      overrides Gemini's decision                                       │
      │                                                                        │
      └─4─► ReportLab ──► PDF validation report saved to disk                 │
                                                                               │
      DB updated with decision + full JSON report                              │
                                                                               │
      ◄────────────────────────────────── Browser polls GET /status/ ─────────┘
```

---

## 2. Technology Stack

| Layer | Technology | Version | Purpose |
|---|---|---|---|
| Frontend | React + Vite + Axios | React 19.2, Vite 8 | Single-page UI (plain JSX — no TypeScript) |
| Frontend routing | React Router | v7 | Page navigation |
| Frontend state | Zustand | 5 | In-session override state |
| Frontend animation | Framer Motion | 12 | Page transitions & progress |
| Frontend icons | Lucide React | 1.8 | Icon library |
| Frontend markdown | React Markdown + Rehype Sanitize | 10 / 6 | AI summary rendering |
| Backend | Python + FastAPI | 3.11+, 0.135.3 | REST API |
| Database | SQLite (default) / PostgreSQL (prod) | — | Persists applications & results |
| ORM | SQLAlchemy | 2.0 (sync session) | DB models & sessions |
| OCR | Adobe PDF Services SDK | — | Extracts text from PDFs |
| AI extraction | Google Gemini | `gemini-2.5-flash-lite` | Field extraction + advisory rules |
| PDF generation | ReportLab | 4.1 | Produces the validation report PDF |
| Env config | python-dotenv | 1.2 | Loads `.env` at runtime |
| Package manager | uv | — | Python dependency management |

---

## 3. File & Folder Map

```
TFL_GIT/
├── backend/
│   ├── main.py                  # FastAPI app, all routes, background task orchestrator
│   ├── models.py                # SQLAlchemy ORM models (Application, Document, ValidationResult, OfficerOverride)
│   ├── schemas.py               # Pydantic request/response schemas
│   ├── database.py              # DB engine, session factory, get_db dependency
│   ├── services/
│   │   ├── adobe_ocr.py         # Adobe PDF Services SDK wrapper — extracts raw text from PDFs
│   │   ├── gemini_service.py    # Gemini AI wrapper — field extraction from document text
│   │   ├── lara_engine.py       # Core pipeline — orchestrates OCR → Gemini → Rules → PDF
│   │   └── validation_service.py# 24-rule deterministic engine — the authoritative decision maker
│   └── uploads/                 # Uploaded PDFs + .ocr.txt logs + generated report PDFs
│
├── frontend/src/
│   ├── main.jsx                 # React entry point (mounts <App>)
│   ├── App.jsx                  # Router shell — Sidebar + TopNav + page routes
│   ├── api/
│   │   └── client.js            # Exports API_BASE URL constant
│   ├── components/
│   │   ├── Sidebar.jsx          # Left navigation sidebar
│   │   ├── TopNav.jsx           # Top navigation bar
│   │   └── ErrorBoundary.jsx    # React error boundary wrapper
│   ├── pages/
│   │   ├── DashboardPage.jsx    # Lists all applications, stat cards, delete, navigation
│   │   ├── UploadPage.jsx       # File upload UI (drag-and-drop), submits to /submit-lara/
│   │   ├── ProcessingPage.jsx   # Polls /status/ every 1.5s, shows live pipeline steps
│   │   ├── ReviewPage.jsx       # Full rule-by-rule breakdown, score bar, officer overrides
│   │   └── ResultsPage.jsx      # Simple results view with download button
│   └── stores/
│       └── overrideStore.js     # Zustand store: in-session override scores & statuses
│
├── scripts/
│   └── submit_sample.py         # CLI tool for testing end-to-end submissions
├── samples/                     # Sample PDFs: correct / incorrect / partial correct
├── test_data/                   # Additional test PDFs
├── taxi_validator.db            # SQLite database (auto-created on startup)
├── .env                         # API keys (never committed)
├── .env.example                 # Template for required env vars
├── ARCHITECTURE.md              # This file
├── VALIDATION_PIPELINE.md       # Stage-by-stage pipeline documentation
├── lara_document_validator_prd.md # Product requirements
└── README.md                    # Quick-start guide
```

---

## 4. Database Layer

**File:** `backend/database.py`

Sets up SQLAlchemy (sync session) with SQLite (or PostgreSQL via `DATABASE_URL` env var). Provides `get_db()` as a FastAPI dependency that yields a session and closes it when the request finishes. Tables are auto-created on startup via `models.Base.metadata.create_all()` unless `LARA_SKIP_CREATE_TABLES=1`.

---

**File:** `backend/models.py`

Four tables:

### `applications`
| Column | Type | Description |
|---|---|---|
| `id` | Integer PK | Auto-increment application ID |
| `applicant_name` | String | Set from OCR; initially `"Pending OCR..."` |
| `status` | String | `Pending` → `Processing` → `Approved` / `Review` / `Rejected` / `Error` |
| `created_at` | DateTime | UTC timestamp of creation |

### `documents`
| Column | Type | Description |
|---|---|---|
| `id` | Integer PK | |
| `application_id` | FK → applications | Cascade delete |
| `document_type` | String | `License`, `Passport`, `AddressProof`, `ApplicationForm` |
| `file_path` | String | Server-side path — never exposed to clients |
| `extracted_data` | JSON | Gemini-extracted fields for this document |
| `uploaded_at` | DateTime | UTC timestamp |

### `validation_results`
| Column | Type | Description |
|---|---|---|
| `id` | Integer PK | |
| `application_id` | FK → applications | Cascade delete |
| `decision` | String | `Approved` / `Review` / `Rejected` |
| `detailed_report` | JSON | Full list of 24 rule results |
| `sections_report` | JSON | Section label map (section number → name) |
| `extracted_data` | JSON | Full Gemini field extraction output |
| `markdown_summary` | String | Gemini-generated markdown narrative |
| `report_pdf_path` | String | Path to generated PDF on disk |
| `validated_at` | DateTime | UTC timestamp |

### `officer_overrides`
| Column | Type | Description |
|---|---|---|
| `id` | Integer PK | |
| `application_id` | FK → applications (indexed) | Cascade delete |
| `rule_id` | Integer | The rule being overridden (1–24) |
| `override_status` | String | `PASS` or `FAIL` |
| `remark` | String (nullable) | Officer's free-text note |
| `overridden_at` | DateTime | UTC timestamp |
| **Constraint** | Unique(application_id, rule_id) | One override per rule per application |

---

## 5. Step-by-Step Process Flow

### Step 0 – App Startup

**File:** `backend/main.py` (module level)

1. `dotenv` loads `.env` — reads `GOOGLE_API_KEY`, `PDF_SERVICES_CLIENT_ID`, `PDF_SERVICES_CLIENT_SECRET`, `DATABASE_URL`, `GEMINI_MODEL`.
2. `models.Base.metadata.create_all(bind=engine)` creates all four tables if they don't exist (skipped if `LARA_SKIP_CREATE_TABLES=1`).
3. FastAPI app is created with CORS middleware allowing `http://localhost:5173` (the Vite dev server).
4. The `uploads/` directory is created if it doesn't exist.
5. `gemini_service.py` configures the Gemini SDK with the API key and instantiates the model.
6. `adobe_ocr.py` is initialised lazily via `get_ocr_service()` — connects to Adobe PDF Services on first use.

---

### Step 1 – User Opens the Dashboard

**File:** `frontend/src/pages/DashboardPage.jsx`  
**API call:** `GET /applications/` → `backend/main.py:list_applications()`

- On mount, `DashboardPage` calls `GET /applications/?skip=0&limit=20`.
- The backend queries all `Application` rows and returns a list of `schemas.Application` objects.
- The page renders three stat cards (Total, Pending, Approved) and a table of all submissions.
- Each row shows applicant name, APP-ID, submitted date, and a status badge.
- Clicking a row navigates to `/review/:id` (if complete) or `/processing/:id` (if still running).
- In-session override scores from Zustand are overlaid on the dashboard status column.

---

### Step 2 – User Uploads Documents

**File:** `frontend/src/pages/UploadPage.jsx`

The user sees two drag-and-drop upload zones:
- **Main Application Form** — PDF only, max 25 MB.
- **Supporting Documents** — PDF/PNG/JPG, max 25 MB per file, multiple allowed.

Validation happens client-side before any network call:
- File type checked by extension (`/\.(pdf|png|jpg|jpeg)$/i`)
- Size checked against the 25 MB byte limit
- At least one supporting document required

On "Start AI Verification":
1. A `FormData` object is built: `application_form` field + one `supporting_docs` entry per file.
2. `POST /applications/submit-lara/` is called with `Content-Type: multipart/form-data`.
3. On success, the browser navigates to `/processing/{application_id}`.

---

### Step 3 – Backend Receives the Submission

**File:** `backend/main.py:submit_lara_application()`  
**Endpoint:** `POST /applications/submit-lara/`

1. **Create DB record** — an `Application` row is created with `applicant_name = "Pending OCR..."` and `status = "Pending"`. The auto-generated ID becomes the application ID returned to the frontend.

2. **Save files to disk** — the uploaded bytes are written to `backend/uploads/` using a safe filename:
   ```
   {app_id}_app_form_{uuid4}.pdf
   {app_id}_proof_{uuid4}.pdf   (one per supporting doc)
   ```
   Only the file extension is taken from the user-supplied filename — the name itself is discarded to prevent path traversal attacks.

3. **Register background task** — `background_tasks.add_task(run_lara_background, ...)` schedules the heavy pipeline to run after the HTTP response is sent.

4. **Return immediately** — `{"application_id": <id>, "message": "Submission received and processing started."}` is returned at once (HTTP 200). The browser doesn't wait for validation to finish.

---

### Step 4 – Adobe OCR Extraction

**File:** `backend/services/adobe_ocr.py` (called from `lara_engine.py`)  
**External API:** Adobe PDF Services

For **each** uploaded file (application form first, then each proof), sequentially:

1. `AdobeOCRService.extract_text(path)` opens the PDF and uploads it to Adobe's cloud.
2. An `ExtractPDFJob` is submitted requesting `TEXT` element extraction only.
3. Adobe processes it and returns a ZIP archive.
4. The ZIP contains `structuredData.json` — a list of elements, each with a `"Text"` field.
5. All text strings are joined with newlines and returned as a plain string.
6. The OCR text is saved alongside the original file as `{filename}.ocr.txt` for debugging.

**Status broadcast:** `lara_statuses[app_id]` is updated to e.g. `"Extracting text from Application Form..."` — this is what the frontend polling sees.

OCR runs **sequentially** (not in parallel) using `asyncio.to_thread()` to avoid threading bugs in the Adobe SDK.

After all files are extracted:
- `app_text` = OCR text of the application form
- `proofs_text` = OCR texts of all supporting docs joined by `"--- NEXT DOCUMENT ---"`

---

### Step 5 – Gemini AI Analysis

**File:** `backend/services/lara_engine.py:LaraEngine.analyze_with_gemini()`  
**Model:** `gemini-2.5-flash-lite` (configurable via `GEMINI_MODEL` env var)

**Status:** `"Performing AI field extraction and semantic validation..."`

A single large prompt is sent to Gemini containing all OCR text (app form + all proofs).

The prompt instructs Gemini to do two things simultaneously:

#### A. Field Extraction (`extracted_data`)

Extract a comprehensive set of fields into `extracted_data.application`:
```
full_name, date_of_birth, address, nationality,
area_applied_for, submitted_date, mandatory_questions_met,
supporting_docs_list, photo_provided,
driving_licence_type (DVLA / EEA / other),
passport_nationality, passport_type (UK / EEA / other),
lived_abroad_3months_10yrs, tph205_declared,
certificate_good_conduct, dbs_application_method,
dbs_exempt, hmrc_applicable, hmrc_tax_code_provided,
hmrc_tax_code_value, medical_exempt, medical_exemption_reason,
study_option_area, license_number, license_issue_date,
license_expiry_date, passport_number, passport_expiry_date,
address_proof_date, address_proof_issuer
```

Also extract `extracted_data.evidence` — an array of one object per physical document found:
```json
{ "type": "passport", "fields": { "full_name": "...", "date_of_birth": "..." } }
```

#### B. Semantic Rule Evaluation (`rules_check`)

Gemini evaluates all 24 rules and returns a `rules_check` array. **This is a first-pass advisory evaluation only** — the Python rule engine in Step 6 completely overrides every rule deterministically. Gemini's results are used as a fallback only for rules the Python engine cannot resolve from structured data alone (e.g. R14 cross-document name/DOB match when no structured fields exist).

#### JSON Parsing & Fallback

Three layers of protection against malformed responses:
1. `response_mime_type="application/json"` tells Gemini to output raw JSON.
2. Markdown fence stripping (`` ```json ``` `` or `` ``` ``).
3. Regex fallback: `re.search(r"\{.*\}", text, re.DOTALL)` extracts the first `{...}` block.

If all parsing fails, a safe fallback is returned:
```python
{
    "decision": "Review",
    "markdown_summary": "AI returned malformed response...",
    "extracted_data": {},
    "rules_check": []
}
```
The Python engine still runs and produces `MANUAL` outcomes for most rules rather than crashing.

---

### Step 6 – Python Deterministic Rule Engine

**File:** `backend/services/validation_service.py:validate_application()`

This is the **authoritative decision maker**. It completely replaces Gemini's decision.

Takes `extracted_data` (Gemini's output) and `gemini_rules_check` (used only as semantic fallbacks for rules where structured data is insufficient).

Runs 9 section validators in sequence, each returning a list of `RuleResult` objects.

Each `RuleResult` has:
- `section` (int 1–9)
- `rule_id` (int 1–24)
- `rule` (the question text)
- `status` (`PASS` | `FAIL` | `MANUAL` | `NA`)
- `message` (detailed finding explanation)
- `document_reference` (applied centrally from `RULE_DOCUMENT_REFERENCES`)

#### Helper functions used across all sections:

| Function | What it does |
|---|---|
| `parse_date(str)` | Parses date strings in `YYYY-MM-DD`, `DD/MM/YYYY`, `MM/DD/YYYY`, `DD-MM-YYYY` |
| `normalize_text(str)` | Strips and lowercases a string |
| `_names_match(n1, n2)` | Token-set match — handles surname-first formats like `"O'NEILL ALISTAIR DAVID"` vs `"Alistair David O'Neill"` |
| `_is_hmrc_code_valid(code)` | Regex check: exactly 9 alphanumeric characters `[A-Z0-9]{9}` |
| `_check_doc_present(evidence, keyword)` | Fuzzy alias-based search in Gemini's evidence array using `_DOC_ALIASES` dict (~20 variants per document type) |

---

### Step 7 – PDF Report Generation

**File:** `backend/services/lara_engine.py:LaraEngine.generate_pdf_report()`  
**Library:** ReportLab

**Status:** `"Generating final PDF validation report..."`

The PDF is saved as `{app_form_path}_validation_report.pdf` in the `uploads/` folder.

Structure of the generated PDF:
1. **Header banner** — TFL navy blue, applicant name, generation timestamp.
2. **Decision banner** — green (Approved), red (Rejected), or amber (Review).
3. **Extracted Applicant Details** — 4-column grid of key fields (name, DOB, nationality, licence type, etc.).
4. **Section-grouped rules** — one navy section header per section, then a table with coloured status badge (green/red/amber/grey), rule question text, and detailed finding message.
5. **Summary statistics table** — Total Rules / PASS / FAIL / MANUAL / N/A counts.
6. **Page footer** — "TFL LARA Validation Report — CONFIDENTIAL" + page number on every page.

---

### Step 8 – Frontend Polls for Status

**File:** `frontend/src/pages/ProcessingPage.jsx`  
**API call:** `GET /applications/{id}/status/` every **1,500 ms**

The polling loop:
- Has a 5-minute timeout guard
- Stops after 3 consecutive errors
- Stops immediately on HTTP 400/401/403/404

The status endpoint (`backend/main.py:get_lara_status()`) reads from the in-memory `lara_statuses` dict, updated by the background task at each stage.

The UI derives which of 3 steps is "active" from the status message text:
- Contains `"ocr"` / `"extracting"` → Step 1 (OCR Extraction)
- Contains `"gemini"` / `"ai"` / `"validat"` → Step 2 (AI Analysis)
- Contains `"validation complete"` → Step 3 complete (Validation & Report)

When `status == "Validation complete!"`, the response includes the full `result` object:
```json
{
  "status": "Validation complete!",
  "result": {
    "application_id": 1,
    "summary": "..markdown string..",
    "decision": "Approved",
    "report_url": "/applications/1/download-report/"
  }
}
```
The browser immediately navigates to `/review/{id}`.

---

### Step 9 – Review Screen

**File:** `frontend/src/pages/ReviewPage.jsx`  
**API call:** `GET /applications/{id}/review/`

Loads the full structured result, which returns:
```json
{
  "application_id": 1,
  "applicant_name": "John Smith",
  "decision": "Review",
  "rules_check": [ { "section": 1, "rule_id": 1, ... }, ... ],
  "sections": { "1": "Application Received", "2": "Photograph", ... },
  "markdown_summary": "## Key Findings\n...",
  "validated_at": "2026-04-13T10:30:00"
}
```

The page renders:
1. **Header card** — applicant name, decision, APP-ID, download button.
2. **Verification Integrity Score** — computed as:
   ```
   score = ((PASS_count + MANUAL_count × 0.5) / applicable_rules) × 100
   ```
   Animated score bar: green ≥80, amber ≥50, red <50.
3. **Count chips** — Passed / Failed / Manual / N/A.
4. **AI Validation Summary** — Gemini's markdown narrative rendered via `react-markdown` with `rehype-sanitize`.
5. **Rule sections** — each section is a card, each rule is a row with status pill, rule question, and finding message.
6. **Officer override panel** — for `MANUAL` rules, officers can set status to `PASS` or `FAIL` and add a remark. See Step 10.

---

### Step 10 – Officer Override

**File:** `frontend/src/pages/ReviewPage.jsx` (override panel)  
**API call:** `PATCH /applications/{id}/rules/{rule_id}/override/`

For any rule with status `MANUAL`, the reviewing officer can:
1. Select `PASS` or `FAIL` from the override panel.
2. Optionally add a remark.
3. Submit the override.

The backend:
1. Creates or updates an `OfficerOverride` row (unique per application + rule).
2. Re-fetches all rules, merges in all overrides, recomputes the score and overall decision.
3. Returns the updated score and decision.

The frontend Zustand store (`overrideStore.js`) caches the updated score and decision in-session, so the `DashboardPage` reflects the override without a full page refresh.

---

### Step 11 – Download PDF Report

**File:** `frontend/src/pages/ReviewPage.jsx:downloadReport()`  
**File:** `backend/main.py:download_report()`

- Browser sends `GET /applications/{id}/download-report/` with `responseType: 'blob'`.
- Backend looks up the `report_pdf_path` in the `ValidationResult` row, verifies the file exists on disk, and streams it as `application/pdf`.
- Browser creates a temporary object URL, clicks a hidden `<a>` element to trigger the download, then revokes the URL.
- Downloaded file is named `LARA_Report_APP-{0001}.pdf`.

---

## 6. The 24 Validation Rules

| Section | Rule ID | Rule Question | How Evaluated |
|---|---|---|---|
| S1 – Application Received | R1 | Has the Customer selected All London or Suburban? | Python: checks `area_applied_for` |
| S1 | R2 | Has the application fee been paid? | Always **MANUAL** (cannot be determined from documents) |
| S1 | R3 | Application Status | Always **NA** (system-managed field) |
| S1 | R4 | Date of Licence Application | Always **PASS** (today's date, auto-populated) |
| S1 | R5 | Application Received Date | Python: parses `submitted_date` |
| S1 | R6 | Have all supporting documents been provided? | Python: cross-checks `supporting_docs_list` against evidence array |
| S1 | R7 | Does the customer meet the mandatory requirements? | Python: checks `mandatory_questions_met` |
| S2 – Photograph | R8 | Do photo details match submitted docs? | Always **MANUAL** (requires human visual check) |
| S3 – Driver Licence | R9 | Customer at least 18 (Suburban) or 21 (All London)? | Python: `relativedelta(today, dob).years` vs threshold |
| S3 | R10 | Does customer have a DVLA or EEA Licence? | Python: checks `driving_licence_type` |
| S3 | R11 | Has the Customer held a full DVLA or EEA Licence for at least 3 years? | Python: `relativedelta(today, issue_date).years >= 3` |
| S4 – Leave Status Check | R12 | Is the Customer from a UK/EEA country? | Python: checks `passport_type`, fallback to nationality keywords |
| S4 | R13 | Has a suitable UK/EEA passport been provided? | Python: `_check_doc_present()` + `passport_type` resolved |
| S4 | R14 | Do details match across all relevant documents? | Python: token-set name match + DOB equality across evidence; Gemini fallback if no structured fields |
| S5 – Living & Working Check | R15 | Has customer lived abroad ≥3 months in last 10 years? | Python: checks `lived_abroad_3months_10yrs` |
| S5 | R16 | Has customer provided a TPH/205 form? | Python: `_check_doc_present()` for tph205 variants |
| S5 | R17 | Has customer provided a certificate of good conduct? | Python: checks `certificate_good_conduct` |
| S6 – DBS Check | R18 | What was the result from the DBS? | Python: `_check_doc_present("dbs certificate")` + method field |
| S6 | R19 | Is customer exempt from providing a DBS check? | Python: checks `dbs_exempt` |
| S7 – HMRC | R20 | Was application received on or after 4th April 2022? | Python: `submitted_date >= date(2022, 4, 4)` |
| S7 | R21 | Has the 9-character HMRC tax check code been provided? | Python: `_is_hmrc_code_valid()` on `hmrc_tax_code_value` |
| S8 – Medical Declaration | R22 | Is customer exempt from providing a medical form? | Python: checks `medical_exempt` |
| S8 | R23 | Please select reason for exemption | Python: checks `medical_exemption_reason` if exempt |
| S9 – Knowledge | R24 | Please select the Study Options | Python: checks `study_option_area` |

---

## 7. Decision Logic

**File:** `backend/services/validation_service.py:derive_decision()`

```
Any FAIL         →  "Rejected"
Any MANUAL (and no FAIL)  →  "Review"
All PASS or NA   →  "Approved"
```

This is a strict priority: a single FAIL rule rejects the whole application regardless of how many rules passed.

Officer overrides can change a `MANUAL` to `PASS` or `FAIL`, which can promote a `Review` decision to `Approved` or `Rejected`.

### Verification Integrity Score

Displayed on the ReviewPage as a percentage:
```
score = ((PASS_count + MANUAL_count × 0.5) / applicable_rules) × 100
```
where `applicable_rules` = all rules with status ≠ `NA`.

Score bar colour: green ≥ 80, amber ≥ 50, red < 50.

---

## 8. API Reference

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Health check |
| `GET` | `/applications/` | List all applications (paginated) |
| `POST` | `/applications/` | Create a blank application |
| `GET` | `/applications/{id}` | Get a single application |
| `DELETE` | `/applications/{id}` | Delete an application and cascade (documents, results, overrides) |
| `POST` | `/applications/submit-lara/` | **Main entry point** — submit form + proofs, triggers full pipeline |
| `GET` | `/applications/{id}/status/` | Poll pipeline status; returns result when complete |
| `GET` | `/applications/{id}/review/` | Full rule-by-rule validation breakdown |
| `PATCH` | `/applications/{id}/rules/{rule_id}/override/` | Officer override for a MANUAL rule |
| `GET` | `/applications/{id}/download-report/` | Stream the generated PDF report |

---

## 9. Data Flow Diagram (Text)

```
[Browser: UploadPage]
  │  POST /submit-lara/ (multipart: app_form + supporting_docs[])
  ▼
[FastAPI: submit_lara_application]
  │  1. INSERT Application (status=Pending)
  │  2. Write files to /uploads/{id}_app_form_{uuid}.pdf
  │                     /uploads/{id}_proof_{uuid}.pdf ...
  │  3. add_task(run_lara_background)
  │  4. Return {application_id, message}  ◄── HTTP response sent here
  ▼
[Background: run_lara_background]
  │
  ├─► [lara_engine.process_full_validation]
  │     │
  │     ├─► STATUS: "Extracting text from Application Form..."
  │     │   [adobe_ocr.extract_text(app_form_path)]  — asyncio.to_thread (sequential)
  │     │     → uploads PDF to Adobe API
  │     │     → receives ZIP with structuredData.json
  │     │     → returns plain text string
  │     │     → saves .ocr.txt log
  │     │
  │     ├─► STATUS: "Extracting text from Supporting Document 1..."
  │     │   [adobe_ocr.extract_text(proof_path_1)]
  │     │   ... (repeat for each proof, sequentially)
  │     │
  │     ├─► STATUS: "Performing AI field extraction and semantic validation..."
  │     │   [lara_engine.analyze_with_gemini(app_text, proofs_text)]
  │     │     → builds large prompt with all OCR text
  │     │     → sends to Gemini API (gemini-2.5-flash-lite)
  │     │     → receives JSON: {decision, markdown_summary, extracted_data, rules_check}
  │     │     → strips markdown fences / regex-extracts JSON if needed
  │     │
  │     ├─► [validation_service.validate_application(extracted_data, gemini_rules_check)]
  │     │     → runs 9 section validators (S1–S9)
  │     │     → produces 24 RuleResult objects
  │     │     → derives final decision (FAIL > MANUAL > PASS)
  │     │     → overrides Gemini's decision
  │     │
  │     ├─► STATUS: "Generating final PDF validation report..."
  │     │   [lara_engine.generate_pdf_report(data, output_path)]
  │     │     → creates ReportLab PDF with header, decision banner,
  │     │        extracted fields, section-grouped rules, summary stats
  │     │     → saves to /uploads/{id}_app_form_{uuid}_validation_report.pdf
  │     │
  │     └─► STATUS: "Validation complete!"
  │
  ├─► UPDATE Application: status = decision, applicant_name = extracted name
  └─► INSERT ValidationResult: decision, detailed_report, markdown_summary, report_pdf_path

[Browser: ProcessingPage]
  │  GET /applications/{id}/status/ every 1500ms
  │  reads lara_statuses[id] (in-memory dict updated by background task)
  │  when result present → navigate to /review/{id}
  ▼
[Browser: ReviewPage]
  │  GET /applications/{id}/review/
  │  renders decision, score bar, AI summary, 24 rules grouped by section
  │
  │  [Officer Override — for MANUAL rules]
  │  PATCH /applications/{id}/rules/{rule_id}/override/
  │  → DB: INSERT/UPDATE OfficerOverride
  │  → recompute score + decision
  │  → Zustand store updated in-session
  ▼
[Browser: Download]
  GET /applications/{id}/download-report/
  → streams PDF from /uploads/...pdf
```

---

## 10. Key Design Decisions

### Why two AI systems (Gemini + Python rules)?

Gemini extracts fields and gives a first-pass semantic evaluation. However, LLMs are non-deterministic and sometimes produce incorrect judgements. The Python rule engine re-evaluates every rule using the structured data Gemini extracted, producing a fully auditable and reproducible decision. **Gemini's rule evaluations are only used as fallbacks** for rules the Python engine cannot resolve on its own (e.g. R14, where Gemini may have cross-document context the Python engine doesn't when no structured fields exist in evidence).

### Why Adobe OCR instead of calling Gemini directly on the PDFs?

Adobe's structured extraction produces clean, positional text that is much more reliable than asking a vision model to read a scanned document. The structured text is also logged (`.ocr.txt`) for debugging and audit purposes.

### Why background tasks?

OCR + Gemini + PDF generation takes 30–120 seconds. Returning immediately and letting the frontend poll avoids HTTP timeouts and keeps the API responsive.

### Why in-memory `lara_statuses` dict?

Simple and fast for a single-server deployment. For multi-process/multi-server production, replace with Redis pub/sub or a dedicated `processing_status` column on the `Application` table.

### Why is the file path never returned to the frontend?

Path traversal prevention. The server-side file path is stored in the DB but excluded from all Pydantic schemas. Downloads are mediated through the `/download-report/` endpoint, which resolves the path server-side.

### Why sequential OCR?

The Adobe PDF Services SDK has threading issues that cause crashes when multiple extraction jobs run concurrently. `asyncio.to_thread()` is used to avoid blocking FastAPI's event loop while still running one Adobe job at a time.

### Document fuzzy matching (`_check_doc_present`)

Gemini labels evidence documents inconsistently (e.g. "DBS Certificate", "Disclosure & Barring Service Certificate", "Enhanced DBS"). The `_DOC_ALIASES` dictionary and 3-strategy matching (exact key → substring → token overlap) ensures these all resolve correctly when checking whether a required document is present.

### Why allow officer overrides?

Some rules (particularly R2 fee confirmation and R8 photo match) genuinely cannot be determined from document text alone. The `MANUAL` status exists precisely for these cases. Officer overrides provide a structured audit trail (stored in `OfficerOverride` table with timestamps) while allowing the system to reach a final `Approved` or `Rejected` decision on every application.
