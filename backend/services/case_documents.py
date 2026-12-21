"""Store original claim uploads and serve classified download packages.

Files are saved under an internal id. The user's original filename is kept
as metadata and is never used as a storage path.
"""

from __future__ import annotations

import io
import logging
import os
import zipfile
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple

from backend.db.database import SessionLocal
from backend.db.models import AuditReport, CaseDocument
from backend.utils.document_package import (
    build_download_filename,
    category_folder,
    classify_document,
    describe_upload,
    unique_download_names,
    zip_member_path,
)

logger = logging.getLogger("medical_auditor.case_documents")

_ROOT = os.path.abspath(
    os.getenv(
        "CASE_DOCUMENT_DIR",
        os.path.join(os.path.dirname(__file__), "..", "..", "data", "case_documents"),
    )
)


def document_root() -> str:
    os.makedirs(_ROOT, exist_ok=True)
    return _ROOT


def _stored_path(audit_id: int, document_id: int) -> str:
    folder = os.path.join(document_root(), str(int(audit_id)))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, f"{int(document_id)}.bin")


def audit_id_for_job(job_id: str) -> Optional[int]:
    db = SessionLocal()
    try:
        row = db.query(AuditReport).filter(AuditReport.job_id == job_id).first()
        return int(row.id) if row else None
    finally:
        db.close()


def save_case_uploads(audit_id: int, file_items: Sequence[Tuple[str, bytes]]) -> int:
    """Persist original bytes and classification. Returns total sheet count."""
    db = SessionLocal()
    sheets = 0
    try:
        existing = (
            db.query(CaseDocument)
            .filter(CaseDocument.audit_id == audit_id)
            .count()
        )
        if existing:
            rows = db.query(CaseDocument).filter(CaseDocument.audit_id == audit_id).all()
            return sum(int(row.sheet_count or 0) for row in rows)

        for index, (filename, data) in enumerate(file_items, start=1):
            info = describe_upload(filename, data or b"")
            row = CaseDocument(
                audit_id=audit_id,
                sequence=index,
                original_filename=info["original_filename"][:255],
                category=info["category"],
                category_folder=info["category_folder"],
                sheet_count=info["sheet_count"],
                stored_name="",
                created_at=datetime.utcnow(),
            )
            db.add(row)
            db.flush()
            path = _stored_path(audit_id, row.id)
            with open(path, "wb") as handle:
                handle.write(data or b"")
            row.stored_name = os.path.basename(path)
            sheets += int(info["sheet_count"] or 0)

        audit = db.query(AuditReport).filter(AuditReport.id == audit_id).first()
        if audit:
            audit.sheet_count = sheets
        db.commit()
        return sheets
    except Exception:
        db.rollback()
        logger.exception("Failed to store case documents for audit %s", audit_id)
        return 0
    finally:
        db.close()


def _case_label(audit: AuditReport) -> str:
    name = (audit.patient_name or "").strip()
    if name:
        return name
    return f"Case_{audit.id}"


def _authorized_audit(db, audit_id: int, user: dict) -> Optional[AuditReport]:
    row = db.query(AuditReport).filter(AuditReport.id == audit_id).first()
    if not row:
        return None
    if user.get("role") == "admin" or row.user_id == user.get("id"):
        return row
    return None


def list_case_documents(audit_id: int, user: dict) -> Optional[dict]:
    db = SessionLocal()
    try:
        audit = _authorized_audit(db, audit_id, user)
        if not audit:
            return None
        rows = (
            db.query(CaseDocument)
            .filter(CaseDocument.audit_id == audit_id)
            .order_by(CaseDocument.sequence.asc(), CaseDocument.id.asc())
            .all()
        )
        label = _case_label(audit)
        categories = []
        for row in rows:
            named = classify_document(row.original_filename, "")
            # Filename rules can correct a stored category without re-reading the PDF.
            if named != "Other Supporting Record" or "audit report" in (row.original_filename or "").lower().replace("_", " "):
                categories.append(named)
            else:
                categories.append(row.category or named)
        names = unique_download_names([
            build_download_filename(
                case_label=label,
                category=category,
                sequence=row.sequence,
                original_filename=row.original_filename,
            )
            for row, category in zip(rows, categories)
        ])
        documents = []
        for row, download_name, category in zip(rows, names, categories):
            documents.append({
                "id": row.id,
                "sequence": row.sequence,
                "original_filename": row.original_filename,
                "category": category,
                "category_folder": category_folder(category),
                "sheet_count": row.sheet_count or 0,
                "download_filename": download_name,
            })
        duration = None
        if audit.created_at and audit.completed_at:
            duration = max(0, int((audit.completed_at - audit.created_at).total_seconds()))
        return {
            "audit_id": audit.id,
            "patient_name": audit.patient_name or "",
            "sheet_count": audit.sheet_count if audit.sheet_count is not None else sum(
                item["sheet_count"] for item in documents
            ),
            "duration_seconds": duration,
            "documents": documents,
            "available": bool(documents),
        }
    finally:
        db.close()


def read_case_document(audit_id: int, document_id: int, user: dict) -> Optional[dict]:
    package = list_case_documents(audit_id, user)
    if not package:
        return None
    match = next((item for item in package["documents"] if item["id"] == document_id), None)
    if not match:
        return None
    path = _stored_path(audit_id, document_id)
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as handle:
        data = handle.read()
    return {"filename": match["download_filename"], "data": data, "original_filename": match["original_filename"]}


def build_case_zip(audit_id: int, user: dict) -> Optional[dict]:
    package = list_case_documents(audit_id, user)
    if not package or not package["documents"]:
        return None
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for item in package["documents"]:
            path = _stored_path(audit_id, item["id"])
            if not os.path.isfile(path):
                continue
            member = zip_member_path(item["category"], item["download_filename"])
            archive.write(path, arcname=member)
    label = package["patient_name"] or f"Case_{audit_id}"
    from backend.utils.document_package import sanitize_label
    filename = f"{sanitize_label(label, f'Case_{audit_id}')}_Documents.zip"
    return {"filename": filename, "data": buffer.getvalue()}


def case_statistics(user: dict) -> dict:
    db = SessionLocal()
    try:
        query = db.query(AuditReport)
        if user.get("role") != "admin":
            query = query.filter(AuditReport.user_id == user.get("id"))
        rows = query.order_by(AuditReport.created_at.desc()).limit(500).all()
        cases = []
        total_sheets = 0
        durations = []
        for row in rows:
            duration = None
            if row.created_at and row.completed_at:
                duration = max(0, int((row.completed_at - row.created_at).total_seconds()))
                durations.append(duration)
            sheets = row.sheet_count
            if sheets is not None:
                total_sheets += int(sheets)
            cases.append({
                "id": row.id,
                "audit_ref": row.audit_ref or "",
                "patient_name": row.patient_name or "",
                "user_email": row.user_email or "",
                "status": row.status or "",
                "file_count": row.file_count or 0,
                "sheet_count": sheets,
                "duration_seconds": duration,
                "created_at": row.created_at.strftime("%d-%m-%Y %H:%M") if row.created_at else "",
                "completed_at": row.completed_at.strftime("%d-%m-%Y %H:%M") if row.completed_at else "",
            })
        completed = [case for case in cases if case["status"] == "completed"]
        return {
            "scope": "all" if user.get("role") == "admin" else "mine",
            "case_count": len(cases),
            "completed_count": len(completed),
            "total_sheets": total_sheets,
            "average_duration_seconds": int(sum(durations) / len(durations)) if durations else None,
            "cases": cases,
        }
    finally:
        db.close()
