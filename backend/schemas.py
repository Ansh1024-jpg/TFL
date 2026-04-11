from pydantic import BaseModel
from typing import List, Optional, Any
from datetime import datetime

class DocumentBase(BaseModel):
    document_type: str

class DocumentCreate(DocumentBase):
    application_id: str

class Document(DocumentBase):
    id: int
    application_id: str
    file_path: str
    extracted_data: Optional[Any] = None
    uploaded_at: datetime

    class Config:
        from_attributes = True

class ApplicationBase(BaseModel):
    applicant_name: str

class ApplicationCreate(ApplicationBase):
    pass

class Application(ApplicationBase):
    id: int
    status: str
    created_at: datetime
    documents: List[Document] = []

    class Config:
        from_attributes = True

class ValidationResultSchema(BaseModel):
    decision: str
    detailed_report: Any
    validated_at: datetime

    class Config:
        from_attributes = True
