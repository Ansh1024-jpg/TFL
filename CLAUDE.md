# Project: [PHV/Taxi Application Reviewer]
[This application outlinesan AI-assisted capabality that automatically ingests a PHV/Taxi driver applicatiob (online form) and its supporting documents, then generates a reviewer ready "Applicartion Summary for Review".]

## Session Start
1. Run `git status` — see what's in progress
2. Run `docker compose ps` — confirm services are up
3. Check `.plan/` for any active feature plans
4. For unfinished work: run `git diff` for context

## Stack
- **Frontend:** React 18, TypeScript, Vite (port 5173), Tailwind, React Query, Zustand, Axios, Zod, React Hook Form
- **Backend:** Python 3.12, FastAPI 0.115, SQLAlchemy 2.0 async, PostgreSQL 16, Alembic, Pydantic v2, Redis
- **Testing:** Vitest + RTL + MSW (frontend) · pytest + httpx (backend)
- **Tooling:** Docker Compose, ruff, mypy, ESLint, Prettier

## Dev Commands
```bash
docker compose up                              # start everything
cd frontend && npm run dev                     # frontend only
cd backend && uvicorn app.main:app --reload    # backend only
cd backend && alembic upgrade head             # run migrations
cd frontend && npm run test                    # frontend tests
cd backend && pytest                           # backend tests
```
URLs: Frontend http://localhost:5173 · API http://localhost:8000 · Swagger http://localhost:8000/docs

## Structure
```
frontend/src/
  api/          # Axios client + per-domain API functions
  components/   # Shared UI components
  features/     # Feature modules (auth, dashboard, etc.)
  hooks/        # Global custom hooks
  pages/        # Route-level components
  stores/       # Zustand stores
  types/        # Shared TypeScript interfaces

backend/app/
  routers/      # Route handlers (thin — no logic)
  services/     # Business logic
  repositories/ # DB queries only
  models/       # SQLAlchemy ORM models
  schemas/      # Pydantic request/response models
  core/         # security.py, database.py
```

## Always-Active Rules
These rules apply to every task — loaded from `.claude/rules/`:
- `common/rules.md` — code quality, testing, security, git, architecture
- `typescript/rules.md` — no any, no barrel imports, no enum, strict mode
- `python/rules.md` — type hints, async FastAPI, ruff, no bare except
- `web/rules.md` — accessibility, semantic HTML, mobile-first, Tailwind

## Agents
| Task | Agent |
|---|---|
| Build UI / design component | `ui-designer` |
| Build feature end-to-end | `fullstack-developer` |
| Build with TDD (tests first) | `tdd-agent` |
| Review React/TS code | `react-reviewer` |
| Review Python/FastAPI code | `fastapi-reviewer` |
| Write tests | `test-writer` |
| Wire API to frontend | `api-integrator` |
| Write docs / JSDoc / README | `docs-writer` |
| Debug errors | `debugger` |
| Security audit | `security-auditor` |
| Write Alembic migration | `migration-writer` |
| Write commit message | `git-commit` |
| Create new agent | `meta-agent` |

## Commands
`/plan` · `/spec` · `/review` · `/test` · `/integrate` · `/document`
`/debug` · `/ship` · `/migrate` · `/commit` · `/cost`

## Reference Files (.claude/context/)
Follow exactly — don't suggest unlisted libraries:
- `package.json` · `requirements.txt` · `eslint.config.js` · `pyproject.toml` · `.env.example`

## Key Conventions
- List API responses: `{ items, total, page, size }`
- Auth: JWT access token (30min) + refresh in httpOnly cookie
- No `any` in TypeScript · No raw SQL · No logic in route handlers
- Commits: conventional format — run `/commit` to auto-generate
- Run `/cost` to check token spend before/after heavy sessions

## Context & Compaction
- `/compact` at ~50% context — never wait for auto-compaction
- Direct it: `/compact Focus on [task], modified: [files], constraint: [key rule]`
- `/clear` when switching to a completely different task
- `/btw` for throwaway questions that don't need to stay in context
- `/plan` for features spanning multiple sessions

## Project Notes
[Add things Claude must always know about this specific project:]
- [ ] e.g. Users have soft-delete (`deleted_at`) — never hard delete
- [ ] e.g. Feature flags controlled via the `flags` table
