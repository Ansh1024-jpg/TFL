# LARA — Product Requirements Document

## Overview

**LARA** (Licence Application Review Assistant) is an AI-powered internal tool for TFL licensing officers. It automatically ingests a PHV/taxi driver application form (PDF) and its supporting documents, validates them against 24 TFL LARA rules, and generates a reviewer-ready decision report. Officers can also override MANUAL rule statuses with structured remarks.

## Problem Statement

Manually reviewing PHV/taxi driver licence applications is time-consuming and error-prone. Each application requires cross-checking an application form against multiple supporting documents (passport, driving licence, DBS certificate, address proof, etc.) across 24 distinct regulatory rules. LARA automates this extraction and checking, surfacing only the cases that genuinely need human judgement.

## Users

- **TFL Licensing Officers** — review validation reports, resolve MANUAL rules via officer overrides, make final licensing decisions.

## Core Features

### 1. Document Upload
- Drag-and-drop upload UI with two zones: Application Form (PDF only) and Supporting Documents (PDF/PNG/JPG).
- Client-side validation: file type, size (max 25 MB), and presence checks.
- Multi-file upload for supporting documents.

### 2. AI-Powered Processing Pipeline
- **Adobe PDF Services OCR** — converts uploaded PDFs to structured plain text (more reliable than direct vision model extraction on scanned documents).
- **Google Gemini AI** (`gemini-2.5-flash-lite`) — extracts ~30 structured fields from the combined document text and performs advisory rule evaluation.
- **Python Deterministic Rule Engine** — 24 rules across 9 sections evaluated from Gemini's structured output. This engine is the **authoritative decision maker** and completely overrides Gemini's decision.

### 3. 24-Rule Validation Engine

| Section | Rules | Focus Area |
|---|---|---|
| S1 — Application Received | R1–R7 | Area selection, fee payment, application date, received date, supporting doc checklist, mandatory eligibility |
| S2 — Photograph | R8 | Photo match (MANUAL — human visual check required) |
| S3 — Driver Licence | R9–R11 | Minimum age (18 Suburban / 21 All London), DVLA/EEA licence type, ≥3 years held |
| S4 — Leave Status Check | R12–R14 | UK/EEA nationality, passport present, cross-document name & DOB consistency |
| S5 — Living & Working Check | R15–R17 | Lived abroad ≥3 months in last 10 years, TPH/205 form, certificate of good conduct |
| S6 — DBS Check | R18–R19 | DBS certificate present, exemption status |
| S7 — HMRC | R20–R21 | Application received on/after 4 April 2022, valid 9-character HMRC tax check code |
| S8 — Medical Declaration | R22–R23 | Medical exemption declared, exemption reason provided |
| S9 — Knowledge | R24 | Study option / knowledge test area selected |

Rule statuses: `PASS` | `FAIL` | `MANUAL` | `NA`

Decision logic:
- Any `FAIL` → **Rejected**
- Any `MANUAL` (no `FAIL`) → **Review**
- All `PASS` / `NA` → **Approved**

### 4. Live Processing Status
- Frontend polls backend status every 1.5 seconds during processing.
- Three visible pipeline steps: OCR Extraction → AI Analysis → Validation & Report.
- Animated progress with step-by-step status messages.
- 5-minute timeout guard; graceful error handling.

### 5. Review Screen
- Rule-by-rule breakdown grouped by section.
- Colour-coded status pills (green=PASS, red=FAIL, amber=MANUAL, grey=NA).
- **Verification Integrity Score** displayed as an animated percentage bar:
  - Formula: `((PASS + MANUAL × 0.5) / applicable_rules) × 100`
  - Green ≥ 80%, Amber ≥ 50%, Red < 50%
- Gemini-generated AI narrative summary (markdown, sanitised before rendering).
- Each rule shows the rule ID, question text, finding message, and document reference.

### 6. Officer Override
- For any rule with status `MANUAL`, the reviewing officer can:
  - Set the status to `PASS` or `FAIL`.
  - Add a free-text remark.
- Override is persisted to the database with a timestamp and officer remark.
- Score and overall decision are recomputed immediately after each override.
- In-session Zustand store syncs the updated status to the Dashboard without a page reload.

### 7. PDF Report Generation
- Branded TFL PDF report generated via ReportLab.
- Contents: decision banner (colour-coded), extracted applicant details grid, section-grouped rules table with status badges and finding messages, summary statistics table.
- Downloadable from the Review screen.
- Filename: `LARA_Report_APP-{ID}.pdf`.

### 8. Application Dashboard
- Table of all submitted applications with applicant name, APP-ID, submission date, and status badge.
- Stat cards: Total, Pending, Approved counts.
- Navigate to Review screen (completed) or Processing screen (in progress) from any row.
- Delete application (with confirmation) — cascades to all related records.
- In-session override scores reflected without reload.

## Technical Constraints

- **No auth/login** — internal tool, no user authentication required.
- **Single-server deployment** — in-memory status dict (`lara_statuses`) used for polling; would require Redis for multi-server.
- **Sequential OCR** — Adobe SDK threading limitations require sequential, not parallel, extraction.
- **File paths never exposed** — stored in DB but excluded from all API responses; downloads mediated through the backend endpoint.
- **Sync SQLAlchemy** — current ORM usage is synchronous (`Session`, not `AsyncSession`).

## Tech Stack

- **Frontend:** React 19, Vite 8, React Router 7, Zustand 5, Axios, Framer Motion, Lucide React (plain JSX — no TypeScript)
- **Backend:** Python 3.11+, FastAPI 0.135.3, SQLAlchemy 2.0, Pydantic v2, python-dateutil
- **Database:** SQLite (development) / PostgreSQL (production via `DATABASE_URL`)
- **AI:** Google Gemini `gemini-2.5-flash-lite`
- **OCR:** Adobe PDF Services SDK
- **PDF Generation:** ReportLab 4.1
- **Package manager:** `uv` (Python), `npm` (frontend)

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `GOOGLE_API_KEY` | Yes | Google Gemini API key |
| `PDF_SERVICES_CLIENT_ID` | Yes | Adobe PDF Services client ID |
| `PDF_SERVICES_CLIENT_SECRET` | Yes | Adobe PDF Services client secret |
| `DATABASE_URL` | No | Defaults to `sqlite:///./taxi_validator.db` |
| `PORT` | No | Defaults to `8000` |
| `GEMINI_MODEL` | No | Defaults to `gemini-2.5-flash-lite` |
| `LARA_SKIP_CREATE_TABLES` | No | Set to `1` to skip auto-table creation on startup |

## Out of Scope

- User authentication / role-based access control
- Email notifications
- Integration with TFL's live licensing system
- Automated DBS/HMRC API lookups
- Multi-language support
