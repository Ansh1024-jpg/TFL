from pydantic import BaseModel, ConfigDict
from typing import List, Optional, Any
from datetime import datetime


class DocumentBase(BaseModel):
    document_type: str


class DocumentCreate(DocumentBase):
    application_id: int


class Document(DocumentBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    file_path: str
    extracted_data: Optional[Any] = None
    uploaded_at: datetime


class ApplicationBase(BaseModel):
    applicant_name: Optional[str] = None


class ApplicationCreate(ApplicationBase):
    pass


class Application(ApplicationBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    created_at: datetime
    documents: List[Document] = []


class ValidationResultSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    decision: str
    detailed_report: Any
    sections_report: Optional[Any] = None
    validated_at: datetime


class LaraSubmitResponse(BaseModel):
    application_id: int
    message: str


class ReviewDetail(BaseModel):
    """Full validation breakdown returned by GET /applications/{id}/review/."""

    application_id: int
    applicant_name: Optional[str] = None
    decision: str
    rules_check: list[Any]
    sections: Optional[Any] = None
    markdown_summary: Optional[str] = None
    validated_at: Optional[datetime] = None
