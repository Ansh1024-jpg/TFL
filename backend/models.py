from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship
from datetime import datetime
from .database import Base

class Application(Base):
    __tablename__ = "applications"

    id = Column(Integer, primary_key=True, index=True)
    applicant_name = Column(String, index=True, nullable=True)
    status = Column(String, default="Pending") # Pending, Processing, Approved, Review, Rejected
    created_at = Column(DateTime, default=datetime.utcnow)
    
    documents = relationship("Document", back_populates="application")
    validation_results = relationship("ValidationResult", back_populates="application", uselist=False)

class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id"))
    document_type = Column(String) # License, Passport, AddressProof
    file_path = Column(String)
    extracted_data = Column(JSON, nullable=True)
    uploaded_at = Column(DateTime, default=datetime.utcnow)

    application = relationship("Application", back_populates="documents")

class ValidationResult(Base):
    __tablename__ = "validation_results"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id"))
    decision = Column(String) # Approved, Review, Rejected
    detailed_report = Column(JSON)
    validated_at = Column(DateTime, default=datetime.utcnow)

    application = relationship("Application", back_populates="validation_results")
