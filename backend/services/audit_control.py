"""Stop a running audit or delete a finished audit record."""

from __future__ import annotations

import json
import logging
import os
import shutil
from datetime import datetime
from typing import Optional

from backend.db.database import SessionLocal
from backend.db.models import AuditReport, CaseDocument, QaSession
from backend.services.audit_jobs import get_job, request_stop
from backend.services.case_documents import document_root

logger = logging.getLogger("medical_auditor.audit_control")

_ACTIVE = {"queued", "running"}


class AuditControlError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _authorized_audit(db, audit_id: int, user: dict) -> Optional[AuditReport]:
    row = db.query(AuditReport).filter(AuditReport.id == audit_id).first()
    if not row:
        return None
    if user.get("role") == "admin" or row.user_id == user.get("id"):
        return row
    return None


def stop_audit(audit_id: int, user: dict) -> dict:
    db = SessionLocal()
    try:
        row = _authorized_audit(db, audit_id, user)
        if not row:
            raise AuditControlError(404, "Audit not found")
        status = (row.status or "").strip().lower()
        if status not in _ACTIVE:
            raise AuditControlError(409, "This audit is not running")
        if row.job_id:
            request_stop(row.job_id)
            job = get_job(row.job_id)
            if job and job.status in ("completed", "failed"):
                raise AuditControlError(409, "This audit is not running")
        row.status = "stopped"
        row.completed_at = datetime.utcnow()
        db.commit()
        return {"id": row.id, "status": "stopped"}
    except AuditControlError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("Failed to stop audit %s", audit_id)
        raise AuditControlError(500, "Could not stop this audit")
    finally:
        db.close()


def _session_id_from_report(report_json: Optional[str]) -> str:
    if not report_json:
        return ""
    try:
        report = json.loads(report_json)
    except json.JSONDecodeError:
        return ""
    if not isinstance(report, dict):
        return ""
    return str(report.get("session_id") or "").strip()


def delete_audit_record(audit_id: int, user: dict) -> dict:
    db = SessionLocal()
    folder = os.path.join(document_root(), str(int(audit_id)))
    try:
        row = _authorized_audit(db, audit_id, user)
        if not row:
            raise AuditControlError(404, "Audit not found")
        status = (row.status or "").strip().lower()
        if status in _ACTIVE:
            raise AuditControlError(409, "Stop the running audit before deleting this record")
        session_id = _session_id_from_report(row.report_json)
        db.query(CaseDocument).filter(CaseDocument.audit_id == audit_id).delete(
            synchronize_session=False
        )
        if session_id:
            db.query(QaSession).filter(QaSession.session_id == session_id).delete(
                synchronize_session=False
            )
        db.delete(row)
        db.commit()
    except AuditControlError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("Failed to delete audit %s", audit_id)
        raise AuditControlError(500, "Could not delete this record")
    finally:
        db.close()

    if os.path.isdir(folder):
        shutil.rmtree(folder, ignore_errors=True)
    return {"id": audit_id, "deleted": True}
