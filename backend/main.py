from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Form, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
import shutil
import os
import uuid

from typing import Optional
from . import models, schemas
from .database import engine, get_db
from .services import gemini_service, validation_service, lara_engine
from .services.lara_engine import lara_statuses
from fastapi.responses import FileResponse

# Create tables
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="LARA Document Validator API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = "backend/uploads"
if not os.path.exists(UPLOAD_DIR):
    os.makedirs(UPLOAD_DIR)

@app.get("/")
def read_root():
    return { "message": "LARA Document Validator API is running" }

@app.post("/applications/", response_model=schemas.Application)
def create_application(app_data: Optional[schemas.ApplicationCreate] = None, db: Session = Depends(get_db)):
    name = app_data.applicant_name if app_data else None
    db_app = models.Application(applicant_name=name)
    db.add(db_app)
    db.commit()
    db.refresh(db_app)
    return db_app

@app.get("/applications/{application_id}", response_model=schemas.Application)
def get_application(application_id: int, db: Session = Depends(get_db)):
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")
    return db_app

@app.get("/applications/", response_model=list[schemas.Application])
def list_applications(db: Session = Depends(get_db)):
    return db.query(models.Application).all()

@app.post("/applications/{application_id}/upload/")
async def upload_document(
    application_id: int, 
    document_type: str = Form(...), 
    file: UploadFile = File(...), 
    db: Session = Depends(get_db)
):
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")

    file_ext = os.path.splitext(file.filename)[1]
    unique_filename = f"{application_id}_{document_type}_{uuid.uuid4()}{file_ext}"
    file_path = os.path.join(UPLOAD_DIR, unique_filename)

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    # Trigger Gemini Extraction
    extracted_data = await gemini_service.extract_document_info(file_path, document_type)

    # If it's an ApplicationForm, update the applicant name if known
    if document_type == "ApplicationForm" and extracted_data.get("full_name"):
        db_app.applicant_name = extracted_data.get("full_name")

    db_doc = models.Document(
        application_id=application_id,
        document_type=document_type,
        file_path=file_path,
        extracted_data=extracted_data
    )
    db.add(db_doc)
    db.commit()
    db.refresh(db_doc)

    return db_doc

@app.post("/applications/{application_id}/validate/")
async def validate_app(application_id: int, db: Session = Depends(get_db)):
    db_app = db.query(models.Application).filter(models.Application.id == application_id).first()
    if not db_app:
        raise HTTPException(status_code=404, detail="Application not found")

    documents = db.query(models.Document).filter(models.Document.application_id == application_id).all()
    doc_dicts = [
        {"document_type": d.document_type, "extracted_data": d.extracted_data} 
        for d in documents
    ]

    validation_result = validation_service.validate_application(
        {"applicant_name": db_app.applicant_name}, 
        doc_dicts
    )

    db_res = db.query(models.ValidationResult).filter(models.ValidationResult.application_id == application_id).first()
    if db_res:
        db_res.decision = validation_result["decision"]
        db_res.detailed_report = validation_result["report"]
    else:
        db_res = models.ValidationResult(
            application_id=application_id,
            decision=validation_result["decision"],
            detailed_report=validation_result["report"]
        )
        db.add(db_res)
    
    db_app.status = validation_result["decision"]
    db.commit()

@app.post("/applications/submit-lara/")
async def submit_lara_application(
    application_form: UploadFile = File(...),
    supporting_docs: list[UploadFile] = File(...),
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db)
):
    # 1. Create Application Entry
    db_app = models.Application(applicant_name="Pending OCR...")
    db.add(db_app)
    db.commit()
    db.refresh(db_app)

    # 2. Save Files
    app_form_path = os.path.join(UPLOAD_DIR, f"{db_app.id}_app_form_{application_form.filename}")
    with open(app_form_path, "wb") as f:
        shutil.copyfileobj(application_form.file, f)
    
    proof_paths = []
    for doc in supporting_docs:
        path = os.path.join(UPLOAD_DIR, f"{db_app.id}_proof_{doc.filename}")
        with open(path, "wb") as f:
            shutil.copyfileobj(doc.file, f)
        proof_paths.append(path)

    # 3. Run LARA Engine in Background
    background_tasks.add_task(
        run_lara_background, 
        db_app.id, 
        app_form_path, 
        proof_paths, 
        db
    )

    return {
        "application_id": db_app.id,
        "message": "Submission received and processing started."
    }

async def run_lara_background(
    application_id: int, 
    app_form_path: str, 
    proof_paths: list[str], 
    db_session: Session
):
    """
    Background worker to handle OCR and AI validation.
    """
    try:
        engine = lara_engine.get_lara_engine()
        results = await engine.process_full_validation(application_id, app_form_path, proof_paths)

        # Update DB with results
        db_app = db_session.query(models.Application).filter(models.Application.id == application_id).first()
        if db_app:
            db_app.status = results["decision"]
            db_app.applicant_name = results["data"].get("extracted_data", {}).get("application", {}).get("full_name", "Unknown")
            
            db_res = models.ValidationResult(
                application_id=application_id,
                decision=results["decision"],
                detailed_report=results["summary"]
            )
            db_session.add(db_res)
            db_session.commit()
    except Exception as e:
        lara_statuses[application_id] = f"Fatal Error: {str(e)}"
        print(f"Background error for app {application_id}: {e}")

@app.get("/applications/{application_id}/status/")
def get_lara_status(application_id: int, db: Session = Depends(get_db)):
    status = lara_statuses.get(application_id, "Initializing...")
    
    # If complete, fetch the full result from DB
    result = None
    if status == "Validation complete!":
        db_res = db.query(models.ValidationResult).filter(models.ValidationResult.application_id == application_id).first()
        if db_res:
            result = {
                "application_id": application_id,
                "summary": db_res.detailed_report,
                "decision": db_res.decision,
                "report_url": f"/applications/{application_id}/download-report/"
            }

    return {"status": status, "result": result}

@app.get("/applications/{application_id}/download-report/")
def download_report(application_id: int, db: Session = Depends(get_db)):
    # Find the app form path to locate the associated PDF report
    # In a real app, you'd store the report path in the DB.
    # For now, we reconstruct it based on the naming convention in submit_lara_application.
    file_prefix = f"{application_id}_app_form_"
    for filename in os.listdir(UPLOAD_DIR):
        # We only look for the original .pdf application form to derive the report name
        if filename.startswith(file_prefix) and filename.lower().endswith(".pdf") and "_validation_report" not in filename:
            base_name = os.path.splitext(filename)[0]
            report_path = os.path.join(UPLOAD_DIR, f"{base_name}_validation_report.pdf")
            
            if os.path.exists(report_path):
                return FileResponse(
                    report_path, 
                    media_type='application/pdf', 
                    filename=f"LARA_Validation_Report_{application_id}.pdf"
                )
    
    raise HTTPException(status_code=404, detail="Report not found")
