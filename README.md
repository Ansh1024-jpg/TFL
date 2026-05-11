# LARA — Licence Application Review Assistant

AI-powered system to automatically validate PHV/Taxi driver licensing applications (UK TFL context). LARA ingests an application form PDF and its supporting documents, runs them through OCR, AI field extraction, and 24 deterministic rules, then generates a reviewer-ready validation report with a final decision.

## Features

- Drag-and-drop document upload (application form + supporting evidence)
- Adobe PDF Services OCR — reliable text extraction from scanned PDFs
- Google Gemini AI — extracts ~30 structured fields from document text
- 24-rule deterministic Python engine — produces an auditable, reproducible decision
- Rule-by-rule validation breakdown with `PASS` / `FAIL` / `MANUAL` / `NA` status
- Officer override panel — reviewers can resolve `MANUAL` rules manually
- **Verification Integrity Score** (animated percentage bar) — penalty formula: `(PASS - FAIL) / applicable_rules × 100`, capped at 5 if identity mismatch (R14) is FAIL
- **Identity Mismatch Detection** — full-screen modal alert when R14 (cross-document name/DOB check) fails, explains score cap
- **Key Findings Card** — comparison table showing Name and DOB per document when mismatch detected
- **Identity Mismatch Section in PDF reports** — red-highlighted details and per-document comparison when R14 fails
- **HMRC Code Guard** — only displays HMRC tax code field in PDF when exactly 9 alphanumeric characters (prevents Gemini hallucinations)
- Branded TFL PDF report generation (ReportLab) with identity mismatch findings
- Application dashboard with live status tracking and delete support

## Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | React 19, Vite 8, React Router 7, Zustand 5, Axios, Framer Motion, Lucide React |
| **Backend** | Python 3.11+, FastAPI 0.135.3, SQLAlchemy 2.0, Pydantic v2 |
| **Database** | SQLite (default) / PostgreSQL (via `DATABASE_URL`) |
| **AI** | Google Gemini (`gemini-2.5-flash-lite`) |
| **OCR** | Adobe PDF Services SDK |
| **PDF** | ReportLab 4.1 |
| **Package manager** | `uv` (Python) / `npm` (frontend) |

## Setup

### Prerequisites

- Python 3.11+
- Node.js 18+
- [`uv`](https://docs.astral.sh/uv/) — Python package manager
- Google Gemini API key
- Adobe PDF Services credentials (Client ID + Client Secret)

### 1. Environment Variables

Copy `.env.example` to `.env` in the repo root and fill in your credentials:

```bash
cp .env.example .env
```

```env
GOOGLE_API_KEY="your-google-gemini-api-key"
PDF_SERVICES_CLIENT_ID="your-adobe-client-id"
PDF_SERVICES_CLIENT_SECRET="your-adobe-client-secret"
DATABASE_URL="sqlite:///./taxi_validator.db"   # optional; default
PORT=8000                                       # optional; default
```

### 2. Backend Setup

```bash
cd backend
uv sync                                         # install dependencies
```

Run the API server (from the repo root):

```bash
# Linux / Mac
uv run uvicorn backend.main:app --reload

# Windows (PowerShell)
backend\.venv\Scripts\uvicorn.exe backend.main:app --reload
```

API available at `http://localhost:8000`. Swagger docs at `http://localhost:8000/docs`.

The SQLite database (`taxi_validator.db`) and `uploads/` directory are auto-created on first startup.

### 3. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Frontend available at `http://localhost:5173`.

## Usage

1. Open `http://localhost:5173`.
2. Click **Upload** in the sidebar.
3. Drag and drop the **Application Form** (PDF only, max 25 MB) and one or more **Supporting Documents** (PDF/PNG/JPG, max 25 MB each).
4. Click **Start AI Verification**.
5. Watch the live progress steps (OCR → AI Analysis → Validation & Report).
6. Review the full rule-by-rule breakdown on the **Review** screen.
7. For `MANUAL` rules, use the officer override panel to set `PASS` or `FAIL` with a remark.
8. Download the branded PDF report.

## Project Structure

```
TFL_GIT/
├── backend/
│   ├── main.py                  # FastAPI app, all routes, background task orchestrator
│   ├── models.py                # SQLAlchemy ORM: Application, Document, ValidationResult, OfficerOverride
│   ├── schemas.py               # Pydantic request/response schemas
│   ├── database.py              # DB engine, SessionLocal, get_db dependency
│   └── services/
│       ├── adobe_ocr.py         # Adobe PDF Services wrapper
│       ├── gemini_service.py    # Google Gemini wrapper
│       ├── lara_engine.py       # Core pipeline orchestrator
│       └── validation_service.py# 24-rule deterministic engine
├── frontend/src/
│   ├── pages/                   # DashboardPage, UploadPage, ProcessingPage, ReviewPage, ResultsPage
│   ├── components/              # Sidebar, TopNav, ErrorBoundary
│   └── stores/                  # Zustand override store
├── scripts/
│   └── submit_sample.py         # CLI tool for testing submissions
├── samples/                     # Sample PDFs for testing
├── .env.example                 # Environment variable template
├── ARCHITECTURE.md              # Full system architecture documentation
├── VALIDATION_PIPELINE.md       # Stage-by-stage pipeline documentation
└── lara_document_validator_prd.md # Product requirements
```

## Documentation

- **[ARCHITECTURE.md](ARCHITECTURE.md)** — Complete system design, database schema, step-by-step process flow, all 24 validation rules, API reference, and design decisions.
- **[VALIDATION_PIPELINE.md](VALIDATION_PIPELINE.md)** — Detailed stage-by-stage breakdown of what each technology does and why.

## Testing a Submission

Use the included script to submit a sample application end-to-end:

```bash
python scripts/submit_sample.py
```

The script loads PDFs from the `samples/` directory and POSTs them to the running backend.

## API Overview

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/applications/submit-lara/` | Submit application form + supporting docs |
| `GET` | `/applications/{id}/status/` | Poll pipeline status |
| `GET` | `/applications/{id}/review/` | Full rule-by-rule breakdown (includes `extracted_data` for Key Findings card) |
| `PATCH` | `/applications/{id}/rules/{rule_id}/override/` | Officer override for a MANUAL rule |
| `GET` | `/applications/{id}/download-report/` | Stream generated PDF report |
| `GET` | `/applications/` | List all applications |
| `DELETE` | `/applications/{id}` | Delete application (cascades) |
