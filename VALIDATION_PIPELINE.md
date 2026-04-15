# LARA Validation Pipeline — How It Works

This document traces the complete validation flow from document upload to final decision, describing exactly what each model, framework, and layer does at every step.

---

## Overview: The Four-Layer Pipeline

```
[User / Browser]
      │ multipart/form-data (PDF + supporting docs)
      ▼
[FastAPI — backend/main.py]          ← HTTP boundary, Pydantic schema validation
      │ saves files, starts background task
      ▼
[Adobe PDF Services OCR — adobe_ocr.py]  ← converts PDFs → structured plain text
      │ raw text strings
      ▼
[Google Gemini AI — lara_engine.py]      ← field extraction + advisory rule evaluation
      │ structured JSON (fields + 24 provisional rule statuses)
      ▼
[Python Deterministic Engine — validation_service.py]  ← authoritative rule decisions
      │ final report + decision
      ▼
[ReportLab — lara_engine.py]             ← branded PDF report
      │ PDF file
      ▼
[SQLAlchemy — database.py / models.py]   ← persists everything
      │
      ▼
[React Frontend — ReviewPage.jsx]        ← displays results, officer overrides
```

---

## Stage 1 — Frontend Input Validation (React)

**File:** `frontend/src/pages/UploadPage.jsx`  
**Framework:** React 19 (no validation library; pure JavaScript)

Before anything reaches the server, the browser enforces:

| Check | Rule |
|---|---|
| Application form type | Must be `.pdf` only |
| Supporting docs types | Must match `/\.(pdf|png|jpg|jpeg)$/i` |
| File size (application form) | Max 25 MB |
| File size (each supporting doc) | Max 25 MB |
| Presence check | At least 1 application form and 1 supporting document required |

These checks run before `axios.post(...)` is called. Errors are set to local React state and displayed inline above the upload zones.

---

## Stage 2 — API Boundary Validation (FastAPI + Pydantic)

**File:** `backend/main.py`, `backend/schemas.py`  
**Framework:** FastAPI 0.135.3, Pydantic v2

### Route: `POST /applications/submit-lara/`

FastAPI validates the incoming multipart request using Python type annotations:

```python
application_form: UploadFile = File(...)        # required; one file
supporting_docs: list[UploadFile] = File(...)   # required; one or more files
```

FastAPI returns HTTP 422 automatically if these constraints are not met.

### File extension re-check (path traversal prevention)

```python
app_ext = os.path.splitext(application_form.filename or "")[1].lstrip(".") or "pdf"
```

Only the extension is taken from the user-supplied filename — the name itself is discarded and replaced with a UUID-based safe filename. This prevents path traversal attacks.

For the older single-document upload route (`POST /applications/{id}/upload/`), an explicit allowlist is enforced server-side:

```python
if file_ext not in {"pdf", "jpg", "jpeg", "png"}:
    raise HTTPException(status_code=400, detail="Unsupported file type")
```

### Response schemas (Pydantic)

All API responses are typed with Pydantic models in `schemas.py`:

| Schema | Used by |
|---|---|
| `LaraSubmitResponse` | `POST /applications/submit-lara/` |
| `LaraStatusResponse` | `GET /applications/{id}/status/` |
| `ReviewDetail` | `GET /applications/{id}/review/` |
| `Application` | `GET /applications/` |
| `OfficerOverrideRequest` | `PATCH /applications/{id}/rules/{rule_id}/override/` |
| `OfficerOverrideResponse` | Response from override endpoint |

Pydantic handles serialisation and type coercion for all outbound responses. File paths are intentionally excluded from all schemas.

---

## Stage 3 — Adobe PDF Services OCR

**File:** `backend/services/adobe_ocr.py`  
**SDK:** `adobe-pdfservices-sdk`  
**What it does:** Converts PDFs → structured plain text

### How it works

1. The `AdobeOCRService` is a singleton (lazy-initialised in `get_ocr_service()`).
2. The PDF is uploaded to Adobe's cloud via `pdf_services.upload(...)`.
3. An `ExtractPDFJob` runs with `ExtractElementType.TEXT` — extracts all text elements.
4. Adobe returns a ZIP archive containing `structuredData.json`.
5. The service parses the JSON, collects all `"Text"` fields from the `"elements"` array, and returns them joined with newlines.

The result is a single multi-line string per document — all layout/formatting is discarded; only the raw text is kept.

### Sequencing

OCR runs **sequentially** (not in parallel) to avoid threading bugs in the Adobe SDK:

```python
for i, path in enumerate(all_file_paths):
    text = await asyncio.to_thread(self.ocr_service.extract_text, path)
```

The first document is the application form; the rest are supporting evidence. After OCR:
- `app_text` = text from the application form
- `proofs_text` = all supporting document texts joined with `--- NEXT DOCUMENT ---`

Both strings are passed to Gemini for analysis.

---

## Stage 4 — Gemini AI: Field Extraction + Advisory Rule Evaluation

**File:** `backend/services/lara_engine.py` (method: `analyze_with_gemini`)  
**File:** `backend/services/gemini_service.py` (single-document extraction, used in legacy path)  
**Model:** `gemini-2.5-flash-lite` (configurable via `GEMINI_MODEL` env var)  
**SDK:** `google-generativeai`

### What Gemini is asked to do

Gemini receives a large structured prompt containing both document texts and is instructed to:

**1. Extract ~30 structured fields** from the application form into `extracted_data.application`:

```
full_name, date_of_birth, address, nationality,
area_applied_for, submitted_date, mandatory_questions_met,
supporting_docs_list, photo_provided, driving_licence_type,
passport_type, lived_abroad_3months_10yrs, tph205_declared,
dbs_application_method, dbs_exempt, hmrc_applicable,
hmrc_tax_code_provided, hmrc_tax_code_value, medical_exempt,
medical_exemption_reason, study_option_area, license_number,
license_issue_date, license_expiry_date, passport_number,
passport_expiry_date, address_proof_date, address_proof_issuer
```

**2. Extract evidence items** from supporting documents into `extracted_data.evidence` — an array of `{ type, fields }` objects using standard labels: `"passport"`, `"driving licence"`, `"dbs certificate"`, etc.

**3. Evaluate all 24 TFL LARA rules** and return `rules_check`: `section`, `rule_id`, `rule`, `status` (`PASS|FAIL|MANUAL|NA`), `message`.

### JSON output enforcement

Gemini is configured to return only JSON:

```python
JSON_GENERATION_CONFIG = genai.GenerationConfig(response_mime_type="application/json")
```

Fallback parsing strips `` ```json `` code fences and uses a regex to extract the first `{...}` block if Gemini adds prose.

### Fallback on failure

If Gemini fails (quota exhausted, model not found, malformed JSON), the engine returns a safe fallback dict:

```python
{
    "decision": "Review",
    "markdown_summary": "<failure explanation>",
    "extracted_data": {},
    "rules_check": [],
}
```

The deterministic engine (Stage 5) then runs with empty `extracted_data`, producing `MANUAL` outcomes for most rules rather than crashing.

> **Important:** Gemini's `decision` and `rules_check` are **advisory only**. The Python engine in Stage 5 has the final word.

---

## Stage 5 — Python Deterministic Rule Engine (Authority)

**File:** `backend/services/validation_service.py`  
**Framework:** Pure Python (stdlib + `dateutil`)  
**What it does:** Evaluates all 24 TFL LARA rules and produces the authoritative decision

This is the most important layer. It takes Gemini's extracted fields and runs deterministic checks. Gemini's rule outputs are used only as a semantic fallback for R14 (cross-document name/DOB match) when no structured fields can be compared.

### Entry point

```python
def validate_application(
    extracted_data: Dict[str, Any],
    gemini_rules_check: List[Dict[str, Any]],
    today: Optional[date] = None,
) -> Dict[str, Any]:
```

Returns `{ "decision": str, "report": List[RuleResult], "sections": SECTION_LABELS }`.

### The 9 sections and 24 rules

| Section | Rules | What is checked |
|---|---|---|
| S1 — Application Received | R1–R7 | Area selection (All London/Suburban), fee paid (MANUAL), application date (NA), received date, supporting documents checklist, mandatory eligibility |
| S2 — Photograph | R8 | Photo match (always MANUAL — requires human visual check) |
| S3 — Driver Licence | R9–R11 | Minimum age (21 for All London, 18 for Suburban), DVLA/EEA licence type, held licence ≥ 3 years |
| S4 — Leave Status Check | R12–R14 | UK/EEA nationality, passport present in evidence, cross-document name & DOB consistency |
| S5 — Living & Working Check | R15–R17 | Lived abroad ≥ 3 months in last 10 years, TPH/205 form provided, certificate of good conduct |
| S6 — DBS Check | R18–R19 | DBS certificate present, DBS exemption status |
| S7 — HMRC | R20–R21 | Application received on/after 4 April 2022, valid 9-character HMRC tax check code |
| S8 — Medical Declaration | R22–R23 | Medical exemption declared, exemption reason provided |
| S9 — Knowledge | R24 | Study option/knowledge test area selected |

### Rule status values

| Status | Meaning |
|---|---|
| `PASS` | Condition verifiably met from extracted data |
| `FAIL` | Condition verifiably not met — blocks approval |
| `MANUAL` | Insufficient data to decide — reviewer must assess |
| `NA` | Rule does not apply to this applicant |

### Decision derivation

```python
def derive_decision(report: List[RuleResult]) -> str:
    statuses = {r["status"] for r in report}
    if "FAIL" in statuses:
        return "Rejected"
    if "MANUAL" in statuses:
        return "Review"
    return "Approved"
```

A single `FAIL` triggers **Rejected**. Any unresolved `MANUAL` (with no `FAIL`) triggers **Review**. All `PASS`/`NA` → **Approved**.

### Key helper logic

**Name matching** (`_names_match`): Token-set matching that handles surname-first formats (`"O'NEILL ALISTAIR"` vs `"Alistair O'Neill"`), abbreviations, and reordered names. Strips punctuation, lower-cases, splits into token sets, and checks if the smaller set is a full subset of the larger.

**Document presence** (`_check_doc_present`): Checks whether a declared document type appears in Gemini's evidence array. Uses a `_DOC_ALIASES` dictionary with ~20 declared name variants (e.g. `"dbs enhanced disclosure"`, `"disclosure and barring service"`) all mapping to search terms like `["dbs", "disclosure", "barring"]`. Three-strategy matching: exact key, substring containment, token overlap.

**Date parsing** (`parse_date`): Tries four formats (`%Y-%m-%d`, `%d/%m/%Y`, `%m/%d/%Y`, `%d-%m-%Y`) to handle varied OCR date output.

**HMRC code validation** (`_is_hmrc_code_valid`): Regex `^[A-Z0-9]{9}$` — must be exactly 9 alphanumeric characters.

**Gemini fallback for R14**: If no structured name/DOB fields exist in evidence, the engine defers to Gemini's semantic assessment for rule 14 (cross-document consistency).

### Document references

After all rules are evaluated, `RULE_DOCUMENT_REFERENCES` (a dict of `rule_id → document name`) is applied centrally to every `RuleResult`, so the reviewer always sees which document each rule was assessed against.

---

## Stage 6 — PDF Report Generation (ReportLab)

**File:** `backend/services/lara_engine.py` (method: `generate_pdf_report`)  
**Library:** `reportlab`

After the Python engine completes, a TFL-branded PDF report is generated:

- **Header banner** with applicant name and generation timestamp
- **Decision banner** (green/amber/red) showing overall decision
- **Extracted fields grid** (4-column layout: 12 key fields)
- **Section-grouped rules table** per section, with coloured status badges (PASS=green, FAIL=red, MANUAL=amber, NA=grey), rule text, and finding messages
- **Summary statistics table** (Total, PASS, FAIL, MANUAL, N/A counts)

The PDF is written to disk alongside the original application form file and its path stored in the `ValidationResult` database row.

---

## Stage 7 — Persistence (SQLAlchemy + SQLite)

**File:** `backend/database.py`, `backend/models.py`  
**ORM:** SQLAlchemy 2.0 (sync session — `sqlalchemy.orm.Session`, not async)

### Tables

| Model | Stores |
|---|---|
| `Application` | `id`, `applicant_name`, `status` (`Pending`/`Approved`/`Review`/`Rejected`/`Error`), `created_at` |
| `Document` | `id`, `application_id`, `document_type`, `file_path`, `extracted_data` (JSON), `uploaded_at` |
| `ValidationResult` | `application_id`, `decision`, `detailed_report` (JSON array of 24 rule results), `sections_report` (JSON), `extracted_data` (JSON), `markdown_summary`, `report_pdf_path`, `validated_at` |
| `OfficerOverride` | `application_id`, `rule_id`, `override_status` (`PASS`/`FAIL`), `remark`, `overridden_at`; unique constraint on (application_id, rule_id) |

The application status on the `Application` row is updated to the final decision string by the background worker after `ValidationResult` is written.

---

## Stage 8 — Status Polling & Results Display (React Frontend)

**Files:** `frontend/src/pages/ProcessingPage.jsx`, `frontend/src/pages/ReviewPage.jsx`

### Processing page

Polls `GET /applications/{id}/status/` every **1,500 ms**. The backend reads from the `lara_statuses` in-memory dict (a `Dict[int, str]`) that is updated at every pipeline stage. When status becomes `"Validation complete!"`, the response includes the `LaraStatusResult` embedded object and the frontend navigates to the review page.

Polling safety guards:
- 5-minute overall timeout
- Stops after 3 consecutive network errors
- Stops immediately on HTTP 400/401/403/404

### Review page

Fetches `GET /applications/{id}/review/` which returns `ReviewDetail` (Pydantic schema):

```
application_id, applicant_name, decision,
rules_check (full 24-rule array), sections (section labels),
markdown_summary, validated_at
```

The frontend computes the **Verification Integrity Score** as:
```
score = Math.round(((passed + manual * 0.5) / effective.length) * 100)
```
where `effective` = all rules with status ≠ `NA`, and `manual` = count of MANUAL rules (weighted at 0.5 to reflect unresolved uncertainty).

Rules are grouped by `rule.section` and displayed in section cards. Each rule shows: ID badge, rule name, status pill (colour-coded), finding message, and document reference.

---

## Stage 9 — Officer Override

**Files:** `frontend/src/pages/ReviewPage.jsx`, `frontend/src/stores/overrideStore.js`  
**Endpoint:** `PATCH /applications/{id}/rules/{rule_id}/override/`

For any rule with status `MANUAL`, an officer override panel is displayed. The reviewing officer can:
1. Select `PASS` or `FAIL`.
2. Optionally add a remark.
3. Submit the override.

The backend:
1. Creates or updates an `OfficerOverride` row (unique per application_id + rule_id).
2. Re-fetches the `ValidationResult`, merges all overrides, recomputes score and derives new decision.
3. Returns the updated score and decision.

The frontend Zustand store (`overrideStore.js`) caches the updated score and decision in-session. The `DashboardPage` reads from this store to show the overridden status without a full page reload.

---

## Decision Flow Summary

```
Upload
  │
  ├─ [Frontend] type/size/presence check — blocks bad files before network call
  │
  ├─ [FastAPI] file extension allowlist + UUID filename — prevents path traversal
  │
  ├─ [Adobe OCR] PDF → text extraction (sequential, asyncio.to_thread)
  │
  ├─ [Gemini] text → structured fields + advisory rule statuses
  │                          │
  │                  (if Gemini fails)
  │                  → empty extracted_data, rules_check=[]
  │                          │
  ├─ [Python Engine] extracted_data → 24 deterministic rule checks
  │        │
  │        ├─ any FAIL?   → decision = "Rejected"
  │        ├─ any MANUAL? → decision = "Review"
  │        └─ all PASS/NA → decision = "Approved"
  │
  ├─ [ReportLab] decision + rules → branded PDF
  │
  ├─ [SQLAlchemy] persisted to DB; status updated on Application row
  │
  └─ [Officer Override — optional]
       PATCH /rules/{id}/override/ → merge overrides → recompute decision
```

---

## What Each Technology Is Responsible For

| Technology | Role | Authoritative For |
|---|---|---|
| **React (UploadPage)** | Client-side file validation | File type, size, presence before upload |
| **FastAPI** | HTTP boundary, routing, background tasks | Request shape, file extension allowlist |
| **Pydantic v2** | Response serialisation and schema enforcement | Outbound API contract types |
| **Adobe PDF Services** | Cloud OCR | Text extraction quality and completeness |
| **Google Gemini AI** | Field extraction from unstructured text | Populating `extracted_data` fields; advisory R14 fallback |
| **Python Validation Engine** | Deterministic rule evaluation | All 24 TFL LARA rule statuses and the final decision |
| **ReportLab** | PDF rendering | Visual report formatting |
| **SQLAlchemy** | Data persistence | Storing applications, documents, results, officer overrides |
| **Zustand** | In-session UI state | Syncing override scores/decisions across pages without a page refresh |
