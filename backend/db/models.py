from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)
    role = Column(String, default="user", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login_at = Column(DateTime, nullable=True)

    login_events = relationship("LoginEvent", back_populates="user")
    audit_reports = relationship("AuditReport", back_populates="user")


class LoginEvent(Base):
    __tablename__ = "login_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    email_attempt = Column(String, index=True)
    success = Column(Boolean, default=False, nullable=False)
    ip_address = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    user = relationship("User", back_populates="login_events")


class AuditReport(Base):
    __tablename__ = "audit_reports"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    user_email = Column(String, index=True)
    job_id = Column(String, index=True, nullable=True)
    audit_ref = Column(String, index=True, nullable=True)
    patient_name = Column(String, nullable=True)
    guidelines_json = Column(Text, nullable=True)
    file_count = Column(Integer, default=0)
    sheet_count = Column(Integer, nullable=True)
    status = Column(String, default="completed")
    report_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    completed_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="audit_reports")
    documents = relationship("CaseDocument", back_populates="audit")


class CaseDocument(Base):
    """Original upload kept for classified download. Storage name is an internal id."""

    __tablename__ = "case_documents"

    id = Column(Integer, primary_key=True, index=True)
    audit_id = Column(Integer, ForeignKey("audit_reports.id"), nullable=False, index=True)
    sequence = Column(Integer, nullable=False, default=1)
    original_filename = Column(String, nullable=False)
    category = Column(String, nullable=False)
    category_folder = Column(String, nullable=False)
    sheet_count = Column(Integer, default=0)
    stored_name = Column(String, nullable=False, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    audit = relationship("AuditReport", back_populates="documents")


class QaSession(Base):
    """Durable follow-up Ask context keyed by audit session_id."""

    __tablename__ = "qa_sessions"

    session_id = Column(String, primary_key=True)
    case_text = Column(Text, nullable=False)
    guidelines_json = Column(Text, nullable=True)
    guideline = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
