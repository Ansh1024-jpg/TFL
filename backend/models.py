from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
from database import Base

class Application(Base):
    __tablename__ = "applications"

    id = Column(Integer, primary_key=True, index=True)
    applicant_name = Column(String, index=True, nullable=True)
    status = Column(String, default="Pending") # Pending, Processing, Approved, Review, Rejected
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    
    documents = relationship("Document", back_populates="application", cascade="all, delete-orphan")
    validation_results = relationship("ValidationResult", back_populates="application", uselist=False, cascade="all, delete-orphan")
    officer_overrides = relationship("OfficerOverride", back_populates="application", cascade="all, delete-orphan")

class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id"))
    document_type = Column(String) # License, Passport, AddressProof
    file_path = Column(String)
    extracted_data = Column(JSON, nullable=True)
    uploaded_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    application = relationship("Application", back_populates="documents")

class ValidationResult(Base):
    __tablename__ = "validation_results"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id"))
    decision = Column(String) # Approved, Review, Rejected
    detailed_report = Column(JSON)
    sections_report = Column(JSON, nullable=True)
    extracted_data = Column(JSON, nullable=True)
    markdown_summary = Column(String, nullable=True)
    report_pdf_path = Column(String, nullable=True)
    validated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    application = relationship("Application", back_populates="validation_results")


class OfficerOverride(Base):
    __tablename__ = "officer_overrides"

    id             = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id"), nullable=False, index=True)
    rule_id        = Column(Integer, nullable=False)
    # "PASS" or "FAIL" — the officer's decision for this rule
    override_status = Column(String, nullable=False)
    remark          = Column(String, nullable=True)
    overridden_at   = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    application = relationship("Application", back_populates="officer_overrides")

    __table_args__ = (UniqueConstraint("application_id", "rule_id", name="uq_override_app_rule"),)
