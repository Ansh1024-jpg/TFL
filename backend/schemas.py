from pydantic import BaseModel, ConfigDict
from typing import List, Literal, Optional, Any
from datetime import datetime


class DocumentBase(BaseModel):
    document_type: str


class DocumentCreate(DocumentBase):
    application_id: int


class Document(DocumentBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    # file_path is intentionally excluded — server filesystem paths must not be exposed to clients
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
    score: Optional[int] = None


class ValidationResultSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    application_id: int
    decision: str
    detailed_report: Any
    sections_report: Optional[Any] = None
    validated_at: datetime


class LaraStatusResult(BaseModel):
    """Embedded result returned when status == 'Validation complete!'."""

    application_id: int
    summary: str
    decision: str
    report_url: str


class LaraStatusResponse(BaseModel):
    """Response schema for GET /applications/{id}/status/."""

    status: str
    result: Optional[LaraStatusResult] = None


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
    extracted_data: Optional[Any] = None


class OfficerOverrideRequest(BaseModel):
    status: Literal["PASS", "FAIL"]
    remark: Optional[str] = None


class OfficerOverrideResponse(BaseModel):
    rule_id: int
    status: str
    remark: Optional[str] = None
    overridden_at: datetime
