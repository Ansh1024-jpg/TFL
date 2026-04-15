# Project: LARA — PHV/Taxi Application Reviewer

LARA (Licence Application Review Assistant) is an AI-assisted system that automatically ingests a PHV/Taxi driver application (PDF form) and its supporting documents, then generates a reviewer-ready "Application Summary for Review" with a rule-by-rule validation breakdown and a final decision.

## Session Start
1. Check what's in progress — there is no git repo; review recent file edits instead
2. Check `.plan/` for any active feature plans
3. Review `ARCHITECTURE.md` for the full system design

## Stack

**Frontend (React/JSX — no TypeScript)**
- React 19.2.4 + Vite 8 (port 5173)
- React Router v7 (SPA routing)
- Zustand 5 (in-session state for officer overrides)
- Axios 1.15 (HTTP client)
- Framer Motion 12 (animations)
- Lucide React (icons)
- React Markdown + Rehype Sanitize (AI summary rendering)
- **No TypeScript** — plain JSX throughout

**Backend (Python)**
- Python 3.11+, managed with `uv`
- FastAPI 0.135.3 (REST API, port 8000)
- SQLAlchemy 2.0 (sync session — not async)
- SQLite (default) / PostgreSQL (via `DATABASE_URL`)
- Pydantic v2.12 (schemas)
- Google Gemini AI (`gemini-2.5-flash-lite`) — field extraction + advisory rule eval
- Adobe PDF Services SDK — OCR (PDF → plain text)
- ReportLab 4.1 — branded PDF report generation
- python-dotenv, python-dateutil, python-multipart

**No Docker, no Redis, no Alembic, no testing framework currently set up.**

## Dev Commands

```bash
# Backend (from repo root)
cd backend
uv sync                                        # install dependencies
uv run uvicorn backend.main:app --reload       # start API (port 8000)
# OR from repo root:
backend\.venv\Scripts\uvicorn.exe backend.main:app --reload

# Frontend (from repo root)
cd frontend
npm install                                    # install dependencies
npm run dev                                    # start Vite (port 5173)
npm run build                                  # production build
npm run lint                                   # ESLint check

# Test a submission end-to-end
python scripts/submit_sample.py
```

URLs: Frontend `http://localhost:5173` · API `http://localhost:8000` · Swagger `http://localhost:8000/docs`

## Project Structure

```
TFL_GIT/
├── backend/
│   ├── main.py                 # FastAPI app, ALL routes, background task orchestrator
│   ├── models.py               # SQLAlchemy ORM: Application, Document, ValidationResult, OfficerOverride
│   ├── schemas.py              # Pydantic request/response schemas
│   ├── database.py             # DB engine, SessionLocal, get_db dependency
│   ├── services/
│   │   ├── adobe_ocr.py        # Adobe PDF Services SDK wrapper → raw text from PDFs
│   │   ├── gemini_service.py   # Google Gemini AI wrapper → field extraction
│   │   ├── lara_engine.py      # Core pipeline: OCR → Gemini → Rules → PDF report
│   │   └── validation_service.py  # 24-rule deterministic engine (authoritative decision maker)
│   └── uploads/                # Uploaded PDFs, .ocr.txt logs, generated report PDFs
│
├── frontend/src/
│   ├── main.jsx                # React entry point
│   ├── App.jsx                 # Router shell: Sidebar + TopNav + page routes
│   ├── api/
│   │   └── client.js           # API_BASE constant
│   ├── components/
│   │   ├── Sidebar.jsx
│   │   ├── TopNav.jsx
│   │   └── ErrorBoundary.jsx
│   ├── pages/
│   │   ├── DashboardPage.jsx   # All applications list, stat cards, delete
│   │   ├── UploadPage.jsx      # File upload (drag-and-drop), submits to /submit-lara/
│   │   ├── ProcessingPage.jsx  # Live status polling (1.5s), progress steps
│   │   ├── ReviewPage.jsx      # Full rule-by-rule breakdown, officer overrides, score bar
│   │   └── ResultsPage.jsx     # Simple results view with PDF download
│   └── stores/
│       └── overrideStore.js    # Zustand: in-session override scores/statuses
│
├── scripts/
│   └── submit_sample.py        # CLI tool to test end-to-end submission
├── samples/                    # Sample PDFs (correct / incorrect / partial correct)
├── test_data/                  # Additional test PDFs
├── .env                        # API keys — never committed
├── .env.example                # Template for required env vars
├── taxi_validator.db           # SQLite database (auto-created on startup)
├── ARCHITECTURE.md             # Full system architecture and process flow
├── VALIDATION_PIPELINE.md      # Stage-by-stage pipeline documentation
└── lara_document_validator_prd.md  # Product requirements
```

## Key Conventions

- **No TypeScript** — frontend is plain JSX. Do not add `.ts`/`.tsx` files.
- **No `any` in Python** — use proper type hints throughout.
- **Sync SQLAlchemy** — the project uses sync `Session`, not `AsyncSession`. Do not introduce async DB calls.
- **Business logic in services** — `main.py` routes are thin; all logic lives in `services/`.
- **Validation authority** — `validation_service.py` is the authoritative decision maker. Gemini's rule outputs are advisory only.
- **No raw SQL** — use SQLAlchemy ORM exclusively.
- **File paths never exposed** — `report_pdf_path` is stored in DB but excluded from all API responses. Downloads are mediated through the `/download-report/` endpoint.
- **In-memory status dict** — `lara_statuses: Dict[int, str]` in `main.py` tracks pipeline progress per application. Fine for single-server; would need Redis for scale.
- **Sequential OCR** — Adobe SDK has threading bugs; OCR runs sequentially with `asyncio.to_thread()`, never in parallel.
- Commits: conventional format — `type(scope): description`

## Environment Variables

Required in `.env` (see `.env.example`):
```
GOOGLE_API_KEY            # Google Gemini API key
PDF_SERVICES_CLIENT_ID    # Adobe PDF Services client ID
PDF_SERVICES_CLIENT_SECRET # Adobe PDF Services client secret
DATABASE_URL              # optional; defaults to sqlite:///./taxi_validator.db
PORT                      # optional; defaults to 8000
GEMINI_MODEL              # optional; defaults to gemini-2.5-flash-lite
LARA_SKIP_CREATE_TABLES   # set to 1 to skip auto table creation on startup
```

## Agents
| Task | Agent |
|---|---|
| Build UI / design component | `ui-designer` |
| Build feature end-to-end | `fullstack-developer` |
| Review React/JSX code | `react-reviewer` |
| Review Python/FastAPI code | `fastapi-reviewer` |
| Write tests | `test-writer` |
| Wire API to frontend | `api-integrator` |
| Write docs / README | `docs-writer` |
| Debug errors | `debugger` |
| Security audit | `security-auditor` |
| Write commit message | `git-commit` |

## Commands
`/plan` · `/spec` · `/review` · `/debug` · `/document` · `/commit` · `/cost`

## Project Notes
- 24 TFL LARA rules in 9 sections (R1–R24). See `ARCHITECTURE.md` §6 for the full rule table.
- `OfficerOverride` model allows human reviewers to override `MANUAL` rule statuses. Score and decision are recomputed on override.
- Verification Integrity Score = `((PASS + MANUAL × 0.5) / applicable_rules) × 100`
- The application form must be PDF only. Supporting docs can be PDF/PNG/JPG.
- Adobe OCR is the primary text extractor; Gemini Vision is not used directly on PDFs.
- No auth/login system — this is an internal tool for TFL reviewing officers.
- `taxi_validator.db` is auto-created in `backend/` on first startup.
