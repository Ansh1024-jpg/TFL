from __future__ import annotations

import asyncio
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

import models, schemas
from database import SessionLocal, engine, get_db
from services import gemini_service, validation_service, lara_engine
from services.lara_engine import lara_statuses
from services.validation_service import derive_decision

logger = logging.getLogger(__name__)

# Table creation is managed by Alembic migrations.
# create_all is kept only as a development convenience; in production, run
# `alembic upgrade head` instead and set LARA_SKIP_CREATE_TABLES=1.
if os.environ.get("LARA_SKIP_CREATE_TABLES") != "1":
    models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="LARA Document Validator API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path(__file__).parent / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)


def _write_file(path: str, contents: bytes) -> None:
    """Write raw bytes to disk — runs in a thread pool to avoid blocking the event loop."""
    with open(path, "wb") as f:
        f.write(contents)


@app.get("/")
async def read_root() -> dict:
    return {"message": "LARA Document Validator API is running"}


@app.post("/applications/", response_model=schemas.Application)
async def create_application(
    app_data: Optional[schemas.ApplicationCreate] = None,
    db: Session = Depends(get_db),
) -> schemas.Application:
    name = app_data.applicant_name if app_data else None
    db_app = models.Application(applicant_name=name)
    db.add(db_app)
    db.commit()
    db.refresh(db_app)
    return db_app


@app.delete("/applications/{application_id}", status_code=204, response_model=None)
async def delete_application(application_id: int, db: Session = Depends(get_db)) -> None:
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")
    db.delete(db_app)
    db.commit()
    # Remove in-memory status so a reused application ID cannot inherit stale state
    lara_statuses.pop(application_id, None)


@app.get("/applications/{application_id}", response_model=schemas.Application)
async def get_application(application_id: int, db: Session = Depends(get_db)) -> schemas.Application:
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")
    return db_app


def _apply_overrides(rules_check: list, overrides: dict[int, dict]) -> list:
    """Return a shallow-copied rules list with officer overrides merged in.

    Each entry in overrides is keyed by rule_id and contains:
      {"status": "PASS"|"FAIL", "remark": str|None}

    The original rules_check (stored in the DB) is never mutated.
    """
    merged = []
    for rule in rules_check:
        rid = rule.get("rule_id")
        if rid in overrides:
            ov = overrides[rid]
            rule = dict(rule)  # shallow copy — don't mutate the ORM-loaded JSON
            rule["status"] = ov["status"]
            rule["officer_override"] = True
            if ov.get("remark"):
                rule["message"] = (rule.get("message") or "") + f" [Officer: {ov['remark']}]"
        merged.append(rule)
    return merged


def _compute_score(rules_check: list | None) -> int | None:
    """Compute integrity score using a penalty formula: (PASS - FAIL) / non-NA × 100.

    Penalising FAILs ensures that a mismatched or wrong document submission produces a
    score near zero rather than the misleadingly high value that a plain PASS/non-NA
    formula gives (MANUAL→FAIL conversions would otherwise leave the score unchanged).

    Special overrides (applied before the formula):
    - INVALID APPLICATION FORM: wrong document uploaded → score 0.
    - R14 identity mismatch (documents belong to different people) → score capped at 5.
    """
    if not rules_check:
        return None

    # Override 1: invalid application form (wrong document type uploaded)
    if any("INVALID APPLICATION FORM" in (r.get("message") or "") for r in rules_check):
        return 0

    effective = [r for r in rules_check if r.get("status") != "NA"]
    if not effective:
        return None

    passed = sum(1 for r in effective if r.get("status") == "PASS")
    failed = sum(1 for r in effective if r.get("status") == "FAIL")
    # Penalise FAILs: (PASS − FAIL) / total, floored at 0
    score = max(0, round((passed - failed) / len(effective) * 100))

    # Override 2: cross-document identity mismatch (R18 Personal Info or R24 Leave Status FAIL) → cap at 5
    # Documents belong to different people — many rules may still "pass" from the
    # application form's data, but the submission as a whole is fundamentally invalid.
    identity_fail = any(
        r.get("rule_id") in {18, 24} and r.get("status") == "FAIL"
        for r in rules_check
    )
    if identity_fail:
        score = min(score, 5)

    return score


@app.get("/applications/", response_model=list[schemas.Application])
async def list_applications(
    skip: int = 0,
    limit: int = Query(default=20, le=100),
    db: Session = Depends(get_db),
) -> list[schemas.Application]:
    apps = db.query(models.Application).offset(skip).limit(limit).all()
    app_ids = [a.id for a in apps]

    # Fetch all overrides for the page in one query and group by application_id
    overrides_by_app: dict[int, dict[int, dict]] = {}
    if app_ids:
        rows = (
            db.query(models.OfficerOverride)
            .filter(models.OfficerOverride.application_id.in_(app_ids))
            .all()
        )
        for ov in rows:
            overrides_by_app.setdefault(ov.application_id, {})[ov.rule_id] = {
                "status": ov.override_status,
                "remark": ov.remark,
            }

    result = []
    for a in apps:
        raw_rules = a.validation_results.detailed_report if a.validation_results else None
        rules = (
            _apply_overrides(raw_rules, overrides_by_app.get(a.id, {}))
            if raw_rules
            else raw_rules
        )
        app_dict = {
            "id": a.id,
            "applicant_name": a.applicant_name,
            "status": a.status,
            "created_at": a.created_at,
            "documents": a.documents,
            "score": _compute_score(rules),
        }
        result.append(schemas.Application(**app_dict))
    return result


@app.post("/applications/{application_id}/upload/", response_model=schemas.Document)
async def upload_document(
    application_id: int,
    document_type: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> schemas.Document:
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")

    # Use only the extension from the original filename — never the name itself (path traversal)
    file_ext = os.path.splitext(file.filename or "")[1].lstrip(".") or "bin"
    if file_ext not in {"pdf", "jpg", "jpeg", "png"}:
        raise HTTPException(status_code=400, detail="Unsupported file type")
    unique_filename = f"{application_id}_{document_type}_{uuid.uuid4()}.{file_ext}"
    file_path = str(UPLOAD_DIR / unique_filename)

    contents = await file.read()
    await asyncio.to_thread(_write_file, file_path, contents)

    extracted_data = await gemini_service.extract_document_info(file_path, document_type)

    if document_type == "ApplicationForm" and extracted_data.get("full_name"):
        db_app.applicant_name = extracted_data.get("full_name")

    db_doc = models.Document(
        application_id=application_id,
        document_type=document_type,
        file_path=file_path,
        extracted_data=extracted_data,
    )
    db.add(db_doc)
    db.commit()
    db.refresh(db_doc)
    return db_doc


@app.post(
    "/applications/{application_id}/validate/",
    response_model=None,
    status_code=410,
    deprecated=True,
)
async def validate_app(application_id: int) -> dict:
    """REMOVED: This endpoint has been superseded by POST /applications/submit-lara/.
    Returns HTTP 410 Gone."""
    raise HTTPException(
        status_code=410,
        detail="This endpoint has been removed. Use POST /applications/submit-lara/ instead.",
    )


@app.post("/applications/submit-lara/", response_model=schemas.LaraSubmitResponse)
async def submit_lara_application(
    background_tasks: BackgroundTasks,
    application_form: UploadFile = File(...),
    supporting_docs: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> dict:
    # 1. Create Application entry
    db_app = models.Application(applicant_name="Pending OCR...")
    db.add(db_app)
    db.commit()
    db.refresh(db_app)

    # 2. Read files into memory then write to disk off the event loop
    # (path traversal prevention: only the extension is taken from user-supplied filenames)
    app_ext = os.path.splitext(application_form.filename or "")[1].lstrip(".") or "pdf"
    app_form_path = str(UPLOAD_DIR / f"{db_app.id}_app_form_{uuid.uuid4()}.{app_ext}")
    app_contents = await application_form.read()
    await asyncio.to_thread(_write_file, app_form_path, app_contents)

    proof_paths: list[str] = []
    for doc in supporting_docs:
        ext = os.path.splitext(doc.filename or "")[1].lstrip(".") or "pdf"
        path = str(UPLOAD_DIR / f"{db_app.id}_proof_{uuid.uuid4()}.{ext}")
        contents = await doc.read()
        await asyncio.to_thread(_write_file, path, contents)
        proof_paths.append(path)

    # 3. Run LARA engine in background — fresh DB session opened inside the task
    background_tasks.add_task(
        run_lara_background,
        db_app.id,
        app_form_path,
        proof_paths,
    )

    return {"application_id": db_app.id, "message": "Submission received and processing started."}


async def run_lara_background(
    application_id: int,
    app_form_path: str,
    proof_paths: list[str],
) -> None:
    """Background worker: opens its own DB session so the request session can close freely."""
    db = SessionLocal()
    try:
        engine = lara_engine.get_lara_engine()
        results = await engine.process_full_validation(application_id, app_form_path, proof_paths)

        db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
        if db_app:
            db_app.status = results["decision"]
            db_app.applicant_name = (
                results["data"]
                .get("extracted_data", {})
                .get("application", {})
                .get("full_name", "Unknown")
            )

            db_res = models.ValidationResult(
                application_id=application_id,
                decision=results["decision"],
                detailed_report=results["data"].get("rules_check", []),
                sections_report=results["data"].get("sections", {}),
                extracted_data=results["data"].get("extracted_data"),
                markdown_summary=results["data"].get("markdown_summary", ""),
                report_pdf_path=results.get("report_pdf_path"),
            )
            db.add(db_res)
            db.commit()
    except Exception:
        logger.exception(f"Background validation failed for application {application_id}")
        lara_statuses[application_id] = f"Fatal Error: see server logs for application {application_id}"
        db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
        if db_app:
            db_app.status = "Error"
            db.commit()
    finally:
        db.close()


@app.get("/applications/{application_id}/status/", response_model=schemas.LaraStatusResponse)
async def get_lara_status(
    application_id: int, db: Session = Depends(get_db)
) -> schemas.LaraStatusResponse:
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")

    status = lara_statuses.get(application_id, "Initializing...")

    result = None
    if status == "Validation complete!":
        db_res = (
            db.query(models.ValidationResult)
            .filter(models.ValidationResult.application_id == application_id)
            .first()
        )
        if db_res:
            result = schemas.LaraStatusResult(
                application_id=application_id,
                summary=db_res.markdown_summary or "",
                decision=db_res.decision,
                report_url=f"/applications/{application_id}/download-report/",
            )

    return schemas.LaraStatusResponse(status=status, result=result)


@app.get("/applications/{application_id}/review/", response_model=schemas.ReviewDetail)
async def get_review_detail(
    application_id: int, db: Session = Depends(get_db)
) -> schemas.ReviewDetail:
    """Return the structured rule-by-rule validation breakdown for the results screen."""
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")

    db_res = (
        db.query(models.ValidationResult)
        .filter(models.ValidationResult.application_id == application_id)
        .first()
    )
    if not db_res:
        raise HTTPException(status_code=404, detail="Validation result not yet available")

    # Merge any officer overrides into the rules before returning
    raw_rules: list = db_res.detailed_report or []
    ov_rows = (
        db.query(models.OfficerOverride)
        .filter(models.OfficerOverride.application_id == application_id)
        .all()
    )
    overrides: dict[int, dict] = {
        ov.rule_id: {"status": ov.override_status, "remark": ov.remark} for ov in ov_rows
    }
    merged_rules = _apply_overrides(raw_rules, overrides) if overrides else raw_rules

    # Re-derive decision from merged rules so it reflects officer decisions
    effective_decision = derive_decision(merged_rules) if overrides else db_res.decision

    return schemas.ReviewDetail(
        application_id=application_id,
        applicant_name=db_app.applicant_name,
        decision=effective_decision,
        rules_check=merged_rules,
        sections=db_res.sections_report,
        markdown_summary=db_res.markdown_summary,
        validated_at=db_res.validated_at,
        extracted_data=db_res.extracted_data,
    )


@app.patch(
    "/applications/{application_id}/rules/{rule_id}/override/",
    response_model=schemas.OfficerOverrideResponse,
)
async def override_rule(
    application_id: int,
    rule_id: int,
    body: schemas.OfficerOverrideRequest,
    db: Session = Depends(get_db),
) -> schemas.OfficerOverrideResponse:
    """Officer override: record a Pass/Fail decision for a MANUAL or FAIL rule."""
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")

    db_res = (
        db.query(models.ValidationResult)
        .filter(models.ValidationResult.application_id == application_id)
        .first()
    )
    if not db_res:
        raise HTTPException(status_code=404, detail="Validation result not yet available")

    # MANUAL and FAIL rules may be overridden by officers
    rules: list = db_res.detailed_report or []
    target = next((r for r in rules if r.get("rule_id") == rule_id), None)
    if not target:
        raise HTTPException(status_code=404, detail=f"Rule {rule_id} not found in this application")
    if target.get("status") not in {"MANUAL", "FAIL"}:
        raise HTTPException(
            status_code=400,
            detail=f"Rule {rule_id} has status '{target.get('status')}' — only MANUAL or FAIL rules can be overridden",
        )

    # Upsert: update existing override or insert new one
    existing = (
        db.query(models.OfficerOverride)
        .filter(
            models.OfficerOverride.application_id == application_id,
            models.OfficerOverride.rule_id == rule_id,
        )
        .first()
    )
    if existing:
        existing.override_status = body.status
        existing.remark = body.remark
        existing.overridden_at = datetime.now(timezone.utc)
    else:
        new_ov = models.OfficerOverride(
            application_id=application_id,
            rule_id=rule_id,
            override_status=body.status,
            remark=body.remark,
        )
        db.add(new_ov)

    # Re-derive decision from all rules with every override applied and persist to the
    # application row so GET /applications/ returns the correct status after a page refresh.
    all_overrides_rows = (
        db.query(models.OfficerOverride)
        .filter(models.OfficerOverride.application_id == application_id)
        .all()
    )
    # Include the override we just wrote (not yet committed) so the map is current
    all_overrides: dict[int, dict] = {
        ov.rule_id: {"status": ov.override_status, "remark": ov.remark}
        for ov in all_overrides_rows
    }
    # Also include the current upsert in case it was a brand-new row not yet in the query
    all_overrides[rule_id] = {"status": body.status, "remark": body.remark}

    merged_for_decision = _apply_overrides(rules, all_overrides)

    new_decision = derive_decision(merged_for_decision)
    db_app.status = new_decision

    db.commit()

    # Regenerate the PDF so the downloaded report reflects the officer's decisions.
    # generate_pdf_report is CPU-bound (reportlab) — run it off the event loop.
    if db_res.report_pdf_path:
        pdf_data = {
            "decision": new_decision,
            "rules_check": merged_for_decision,
            "sections": db_res.sections_report or {},
            "extracted_data": db_res.extracted_data or {},
        }
        await asyncio.to_thread(
            lara_engine.get_lara_engine().generate_pdf_report,
            pdf_data,
            db_res.report_pdf_path,
        )

    # Re-fetch the saved override for the response
    saved = (
        db.query(models.OfficerOverride)
        .filter(
            models.OfficerOverride.application_id == application_id,
            models.OfficerOverride.rule_id == rule_id,
        )
        .first()
    )
    return schemas.OfficerOverrideResponse(
        rule_id=saved.rule_id,
        status=saved.override_status,
        remark=saved.remark,
        overridden_at=saved.overridden_at,
    )


@app.get("/applications/{application_id}/download-report/")
async def download_report(application_id: int, db: Session = Depends(get_db)) -> FileResponse:
    db_res = (
        db.query(models.ValidationResult)
        .filter(models.ValidationResult.application_id == application_id)
        .first()
    )
    if not db_res or not db_res.report_pdf_path:
        raise HTTPException(status_code=404, detail="Report not found")

    report_path = db_res.report_pdf_path
    if not os.path.exists(report_path):
        raise HTTPException(status_code=404, detail="Report file missing from disk")

    return FileResponse(
        report_path,
        media_type="application/pdf",
        filename=f"LARA_Validation_Report_{application_id}.pdf",
    )
