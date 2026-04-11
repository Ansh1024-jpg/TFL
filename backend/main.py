from __future__ import annotations

import asyncio
import logging
import os
import uuid
from pathlib import Path
from typing import Optional

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from . import models, schemas
from .database import SessionLocal, engine, get_db
from .services import gemini_service, validation_service, lara_engine
from .services.lara_engine import lara_statuses

logger = logging.getLogger(__name__)

# Create tables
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
def read_root() -> dict:
    return {"message": "LARA Document Validator API is running"}


@app.post("/applications/", response_model=schemas.Application)
def create_application(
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
def delete_application(application_id: int, db: Session = Depends(get_db)) -> None:
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")
    db.delete(db_app)
    db.commit()


@app.get("/applications/{application_id}", response_model=schemas.Application)
def get_application(application_id: int, db: Session = Depends(get_db)) -> schemas.Application:
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")
    return db_app


@app.get("/applications/", response_model=list[schemas.Application])
def list_applications(
    skip: int = 0, limit: int = 200, db: Session = Depends(get_db)
) -> list[schemas.Application]:
    return db.query(models.Application).offset(skip).limit(limit).all()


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
    response_model=schemas.ValidationResultSchema,
)
def validate_app(
    application_id: int,
    db: Session = Depends(get_db),
) -> schemas.ValidationResultSchema:
    """DEPRECATED: Legacy synchronous validation. Primary flow is /submit-lara/."""
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")

    documents = (
        db.query(models.Document)
        .filter(models.Document.application_id == application_id)
        .all()
    )
    doc_dicts = [
        {"document_type": d.document_type, "extracted_data": d.extracted_data}
        for d in documents
    ]

    validation_result = validation_service.validate_application(
        extracted_data={"application": {}, "evidence": doc_dicts},
        gemini_rules_check=[],
    )

    db_res = (
        db.query(models.ValidationResult)
        .filter(models.ValidationResult.application_id == application_id)
        .first()
    )
    if db_res:
        db_res.decision = validation_result["decision"]
        db_res.detailed_report = validation_result["report"]
    else:
        db_res = models.ValidationResult(
            application_id=application_id,
            decision=validation_result["decision"],
            detailed_report=validation_result["report"],
        )
        db.add(db_res)

    db_app.status = validation_result["decision"]
    db.commit()
    db.refresh(db_res)
    return db_res


@app.post("/applications/submit-lara/", response_model=schemas.LaraSubmitResponse)
def submit_lara_application(
    application_form: UploadFile = File(...),
    supporting_docs: list[UploadFile] = File(...),
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db),
) -> dict:
    # 1. Create Application entry
    db_app = models.Application(applicant_name="Pending OCR...")
    db.add(db_app)
    db.commit()
    db.refresh(db_app)

    # 2. Save files — use only extensions from original names (path traversal prevention)
    app_ext = os.path.splitext(application_form.filename or "")[1].lstrip(".") or "pdf"
    app_form_path = str(UPLOAD_DIR / f"{db_app.id}_app_form_{uuid.uuid4()}.{app_ext}")
    with open(app_form_path, "wb") as f:
        f.write(application_form.file.read())

    proof_paths: list[str] = []
    for doc in supporting_docs:
        ext = os.path.splitext(doc.filename or "")[1].lstrip(".") or "pdf"
        path = str(UPLOAD_DIR / f"{db_app.id}_proof_{uuid.uuid4()}.{ext}")
        with open(path, "wb") as f:
            f.write(doc.file.read())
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


@app.get("/applications/{application_id}/status/")
def get_lara_status(application_id: int, db: Session = Depends(get_db)) -> dict:
    status = lara_statuses.get(application_id, "Initializing...")

    result = None
    if status == "Validation complete!":
        db_res = (
            db.query(models.ValidationResult)
            .filter(models.ValidationResult.application_id == application_id)
            .first()
        )
        if db_res:
            result = {
                "application_id": application_id,
                "summary": db_res.markdown_summary or "",
                "decision": db_res.decision,
                "report_url": f"/applications/{application_id}/download-report/",
            }

    return {"status": status, "result": result}


@app.get("/applications/{application_id}/review/", response_model=schemas.ReviewDetail)
def get_review_detail(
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

    return schemas.ReviewDetail(
        application_id=application_id,
        applicant_name=db_app.applicant_name,
        decision=db_res.decision,
        rules_check=db_res.detailed_report or [],
        sections=db_res.sections_report,
        markdown_summary=db_res.markdown_summary,
        validated_at=db_res.validated_at,
    )


@app.get("/applications/{application_id}/download-report/")
def download_report(application_id: int, db: Session = Depends(get_db)) -> FileResponse:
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
