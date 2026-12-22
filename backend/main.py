from fastapi import FastAPI, UploadFile, File, Form, Header, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi import HTTPException
from typing import List, Optional
from uuid import uuid4
import os
import json
import tempfile
import traceback

import backend.config  # noqa: F401 — load .env at startup
from backend.ai.audit_engine import run_audit
from backend.utils.pdf_generator import generate_inspection_pdf, generate_pdf, resolve_report_kind
from backend.utils.pdf_filename import pdf_download_filename
from starlette.background import BackgroundTask
from backend.auth import (
    authenticate_user,
    create_access_token,
    get_user_from_token,
    require_admin,
    require_user,
    verify_token,
)

from backend.db.database import SessionLocal, engine
from backend.db.models import AuditReport, Base, CaseDocument, QaSession  # noqa: F401
from backend.db.schema_upgrade import upgrade_schema
from backend.services.audit_store import (
    create_user_account,
    get_admin_metrics,
    get_completed_audit_report,
    list_completed_audits_for_user,
    list_user_history,
    record_audit_completed,
    record_audit_started,
    set_user_active,
)

from backend.rag.guideline_retriever import search_across_guidelines
from backend.services.s3_utils import guidelines_cache
from backend.services.audit_jobs import create_job, get_job, run_job_in_background
from backend.services.audit_pipeline import run_job_audit
from backend.services import qa_session_cache

# Back-compat alias: pipeline still receives a dict-like put target via helpers.
GLOBAL_CACHE = qa_session_cache._MEMORY

import logging
import time

app = FastAPI()
logger = logging.getLogger("medical_auditor.audit")
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO)


def _audit_log(request_id: str, message: str):
    logger.info("[audit:%s] %s", request_id, message)
    print(f"[audit:{request_id}] {message}", flush=True)


def _extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.strip().split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip()


def _normalize_timeline(result: dict):
    """Ensure key medico-legal events always appear in timeline when available."""
    claim = result.get("claim_details") or {}
    timeline = result.get("timeline") or []
    if not isinstance(timeline, list):
        timeline = []

    def _norm(s: str) -> str:
        return " ".join(str(s or "").strip().lower().split())

    def _is_unknown_date(s: str) -> bool:
        val = _norm(s)
        return (not val) or (val in {"-", "na", "n/a", "not available", "unknown"}) or ("*" in val)

    normalized = []
    seen_signatures = set()
    existing_event_keys = set()

    for item in timeline:
        if not isinstance(item, dict):
            continue
        date = str(item.get("date") or "").strip()
        event = str(item.get("event") or "").strip()
        if not event and not date:
            continue
        if _is_unknown_date(date):
            date = ""
        signature = (_norm(event), _norm(date))
        if signature in seen_signatures:
            continue
        normalized.append({"date": date, "event": event})
        seen_signatures.add(signature)
        if event:
            existing_event_keys.add(_norm(event))

    required = [
        ("consultation_date", "Consultation date"),
        ("date_of_admission", "Date of admission"),
        ("date_of_discharge", "Date of discharge"),
        ("procedure_or_surgery", "Procedure / surgery done"),
        ("nature_of_admission", "Nature of admission"),
    ]

    for field, label in required:
        value = str(claim.get(field) or "").strip()
        if not value or _is_unknown_date(value):
            continue
        norm_label = _norm(label)
        norm_value = _norm(value)

        # Skip if the same event label already exists.
        if norm_label in existing_event_keys:
            continue

        # Skip if a semantically equivalent event/value pair is already present.
        duplicate_found = False
        for item in normalized:
            e = _norm(item.get("event", ""))
            d = _norm(item.get("date", ""))
            if not e and not d:
                continue
            if (
                (norm_label in e or e in norm_label)
                and (norm_value in e or e in norm_value or norm_value == d)
            ):
                duplicate_found = True
                break
        if duplicate_found:
            continue
        normalized.append({"date": value, "event": label})
        seen_signatures.add((norm_label, norm_value))

    result["timeline"] = normalized

# =========================
# CORS
# =========================
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =========================
# HEALTH CHECK
# =========================
@app.get("/")
def health():
    return {"status": "Backend is running"}


@app.get("/health/db")
def health_db():
    from sqlalchemy import text
    from sqlalchemy.exc import SQLAlchemyError
    from backend.db.database import SessionLocal, _missing

    if _missing:
        return {"db": "misconfigured", "missing_env": _missing}

    db = SessionLocal()
    try:
        count = db.execute(text("SELECT COUNT(*) FROM users")).scalar()
        return {"db": "ok", "users": count}
    except SQLAlchemyError as exc:
        logger.exception("DB health check failed")
        return {"db": "error", "detail": str(exc)}
    finally:
        db.close()


@app.on_event("startup")
def startup_db_and_cache():
    try:
        Base.metadata.create_all(bind=engine)
        upgrade_schema(engine)
    except Exception as exc:
        logger.warning("Database schema setup failed: %s", exc)
    try:
        names = guidelines_cache.get()
        logger.info("Guidelines cache warmed (%d PDFs)", len(names))
    except Exception as exc:
        logger.warning("Guidelines cache warm-up failed: %s", exc)


@app.get("/guidelines")
def list_guidelines(refresh: bool = False):
    try:
        names = guidelines_cache.get(force_refresh=refresh)
        return {"guidelines": names, "cached": not refresh}
    except Exception as e:
        logger.exception("Failed to list S3 guidelines: %s", e)
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        guideline_dir = os.path.join(base_dir, "data", "guidelines")
        if os.path.isdir(guideline_dir):
            names = [f for f in os.listdir(guideline_dir) if f.lower().endswith(".pdf")]
            if names:
                return {"guidelines": sorted(names), "cached": False, "fallback": "local"}
        raise HTTPException(status_code=503, detail="Failed to load guidelines. Try again shortly.")


@app.get("/audit/status/{job_id}")
def audit_status(job_id: str, authorization: str = Header(None)):
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing token")
    token = _extract_bearer_token(authorization)
    if not token or not verify_token(token):
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    payload = {
        "job_id": job.job_id,
        "status": job.status,
        "phase": job.phase,
        "progress": job.progress,
        "message": job.message,
    }
    from backend.services.case_documents import audit_id_for_job
    audit_id = audit_id_for_job(job.job_id)
    if audit_id:
        payload["audit_id"] = audit_id
    if job.status == "completed" and job.result:
        payload["result"] = job.result
    if job.status == "failed":
        payload["error"] = job.error or job.message
    if job.status == "stopped" or job.cancelled:
        payload["status"] = "stopped"
        payload["error"] = "Audit stopped"
        payload["message"] = "Audit stopped"
    return payload


# =========================
# LOGIN
# =========================
from  pydantic import BaseModel

class LoginRequest(BaseModel):
    email: str
    password: str


class CreateUserRequest(BaseModel):
    email: str
    password: str
    role: str = "user"


class UserStatusRequest(BaseModel):
    is_active: bool


@app.post("/login")
def login(data: LoginRequest, request: Request):
    from sqlalchemy.exc import SQLAlchemyError

    client_ip = request.client.host if request.client else None
    try:
        user = authenticate_user(data.email, data.password, ip_address=client_ip)
    except SQLAlchemyError:
        logger.exception("Login database error")
        raise HTTPException(
            status_code=503,
            detail="Database unavailable. Check .env and RDS connection on the server.",
        )

    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token(user)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


@app.get("/me")
def me(authorization: str = Header(None)):
    user = require_user(authorization)
    return user


# =========================
# REGISTER
# =========================
# @app.post("/register")
# async def register(email: str = Form(...), password: str = Form(...)):
#
#     db = SessionLocal()
#
#     if db.query(User).filter(User.email == email).first():
#         db.close()
#         return {"error": "User already exists"}
#
#     new_user = User(email=email, password=password)
#
#     db.add(new_user)
#     db.commit()
#     db.close()
#
#     return {"message": "User created successfully"}


# =========================
# MAIN AUDIT API
# =========================
@app.post("/audit")
async def audit(
    request: Request,
    files: Optional[List[UploadFile]] = File(None),
    guideline: Optional[str] = Form(None),
    guidelines: Optional[List[str]] = Form(None),
    question: Optional[str] = Form(None),
    session_id: str = Form(None),
    authorization: str = Header(None)
):
    request_id = str(uuid4())[:8]
    started_at = time.time()
    _audit_log(request_id, "hit /audit")
    _audit_log(request_id, f"files received: {files}")
    _audit_log(request_id, f"guideline received: {guideline}")
    _audit_log(request_id, f"guidelines received: {guidelines}")
    _audit_log(request_id, f"has authorization header: {bool(authorization)}")
    # =========================
    # AUTH (required for audit + follow-up QA)
    # =========================
    if not authorization:
        _audit_log(request_id, "missing Authorization header")
        raise HTTPException(status_code=401, detail="Missing token")

    token = _extract_bearer_token(authorization)
    if not token:
        _audit_log(request_id, "malformed Authorization header")
        raise HTTPException(status_code=401, detail="Malformed Authorization header")
    payload = verify_token(token)
    _audit_log(request_id, "token parsed; verifying")
    if not payload:
        _audit_log(request_id, "invalid or expired token")
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    # =========================
    # ⚡ FAST QA MODE (NO OCR) — durable session cache
    # =========================
    if question and session_id:
        cached = qa_session_cache.get(session_id)
        if not cached:
            _audit_log(request_id, f"qa mode cache miss for session_id={session_id}")
            raise HTTPException(
                status_code=404,
                detail=(
                    "Ask session is no longer available for this report. "
                    "Sessions are kept for 7 days; if this is a newer audit, "
                    "re-run once to refresh Ask, or contact support if it keeps happening."
                ),
            )

        _audit_log(request_id, "fast QA mode (no OCR)")
        case_text = cached.get("notebook_corpus") or cached["case_text"]
        images = cached.get("images") or []
        stores = cached.get("guideline_stores") or []
        if not stores and cached.get("index") is not None:
            stores = [(cached.get("guideline", ""), cached["index"], cached["chunks"])]

        relevant_guideline = search_across_guidelines(stores, question, top_k=10)
        guidelines_label = cached.get("guideline") or ""
        guidelines_used = cached.get("guidelines") or []

        # Prefer notebook corpus for Ask (fuller grounded context)
        result = run_audit(
            case_text,
            relevant_guideline,
            user_question=question,
            images=images,
            guideline_name=guidelines_label,
            guidelines_used=guidelines_used,
        )
        # Ensure Ask answers are always downloadable via qa_section on the report
        if isinstance(result, dict) and str(result.get("mode") or "").lower() == "qa":
            q_text = str(result.get("question") or question or "").strip()
            a_text = str(result.get("answer") or "").strip()
            j_text = str(result.get("justification") or "").strip()
            if q_text and not result.get("qa_section"):
                result["qa_section"] = [
                    {
                        "question": q_text,
                        "answer": a_text,
                        "justification": j_text,
                    }
                ]
            from backend.utils.report_references import attach_report_references

            attach_report_references(result, case_text)
        _audit_log(
            request_id,
            f"fast QA completed; response keys={list(result.keys()) if isinstance(result, dict) else type(result)}"
        )
        return result

    try:
        if not files:
            raise HTTPException(status_code=400, detail="Upload case documents")

        file_items = []
        seen_names = set()
        for file in files:
            await file.seek(0)
            file_bytes = await file.read()
            if not file_bytes:
                continue
            name = file.filename or "upload.pdf"
            if name in seen_names:
                continue
            seen_names.add(name)
            file_items.append((name, file_bytes))

        if not file_items:
            raise HTTPException(status_code=400, detail="No valid PDF files uploaded")

        _audit_log(request_id, f"queued {len(file_items)} unique PDF(s) for async audit")
        current_user = require_user(authorization)
        guideline_list = guidelines or ([guideline] if guideline else [])
        job = create_job()
        record_audit_started(
            user_id=current_user["id"],
            user_email=current_user["email"],
            job_id=job.job_id,
            file_count=len(file_items),
            guidelines=guideline_list,
        )
        from backend.services.case_documents import audit_id_for_job, save_case_uploads
        stored_audit_id = audit_id_for_job(job.job_id)
        if stored_audit_id:
            save_case_uploads(stored_audit_id, file_items)

        def _on_success(audit_job, result):
            if audit_job.cancelled or audit_job.status == "stopped":
                return
            from datetime import datetime as _dt
            audit_ref = f"GMS-{_dt.utcnow():%Y%m%d}-{audit_job.job_id[:6]}"
            record_audit_completed(
                job_id=audit_job.job_id,
                report=result if isinstance(result, dict) else None,
                status="completed",
                audit_ref=audit_ref,
            )
            if isinstance(result, dict):
                result["audit_ref"] = audit_ref

        def _on_failure(audit_job, _exc):
            if audit_job.cancelled or audit_job.status == "stopped":
                return
            record_audit_completed(
                job_id=audit_job.job_id,
                report=None,
                status="failed",
            )

        run_job_in_background(
            job,
            lambda j: run_job_audit(
                j, file_items, guideline, question, GLOBAL_CACHE, guidelines=guidelines
            ),
            on_success=_on_success,
            on_failure=_on_failure,
        )
        return JSONResponse(
            status_code=202,
            content={
                "job_id": job.job_id,
                "status": "queued",
                "message": "Audit started. Poll /audit/status/{job_id} for progress.",
            },
        )

    except HTTPException:
        raise
    except Exception as e:
        _audit_log(request_id, f"audit failed after {time.time() - started_at:.2f}s: {str(e)}")
        traceback.print_exc()
        raise

# =========================
# PDF GENERATION
# =========================
def _unlink_temp(path: str):
    try:
        os.remove(path)
    except OSError:
        pass


@app.post("/generate-pdf")
async def generate_pdf_api(data: dict, report_type: Optional[str] = Query("medical")):
    kind = resolve_report_kind(report_type)
    from backend.utils.report_references import enrich_report_references

    if isinstance(data, dict):
        enrich_report_references(data)
    download_name = pdf_download_filename(data, kind=kind)
    fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        if kind == "inspection":
            generate_inspection_pdf(data, tmp_path)
        else:
            generate_pdf(data, tmp_path)
    except Exception:
        _unlink_temp(tmp_path)
        raise
    return FileResponse(
        path=tmp_path,
        filename=download_name,
        media_type="application/pdf",
        background=BackgroundTask(_unlink_temp, tmp_path),
    )


# =========================
# HISTORY
# =========================
@app.post("/documents/preview")
async def preview_documents(
    files: Optional[List[UploadFile]] = File(None),
    authorization: str = Header(None),
):
    require_user(authorization)
    from backend.utils.document_package import describe_upload

    documents = []
    for index, file in enumerate(files or [], start=1):
        await file.seek(0)
        data = await file.read()
        if not data:
            continue
        info = describe_upload(file.filename or "upload.pdf", data)
        info["sequence"] = index
        documents.append(info)
    return {
        "documents": documents,
        "sheet_count": sum(int(item.get("sheet_count") or 0) for item in documents),
    }


@app.get("/audits/{audit_id}/documents")
def list_audit_documents(audit_id: int, authorization: str = Header(None)):
    user = require_user(authorization)
    from backend.services.case_documents import list_case_documents

    package = list_case_documents(audit_id, user)
    if package is None:
        raise HTTPException(status_code=404, detail="Case documents not found")
    return package


@app.get("/audits/{audit_id}/documents/{document_id}/download")
def download_audit_document(audit_id: int, document_id: int, authorization: str = Header(None)):
    user = require_user(authorization)
    from backend.services.case_documents import read_case_document

    item = read_case_document(audit_id, document_id, user)
    if not item:
        raise HTTPException(status_code=404, detail="Document not found")
    fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    with open(tmp_path, "wb") as handle:
        handle.write(item["data"])
    return FileResponse(
        path=tmp_path,
        filename=item["filename"],
        media_type="application/pdf",
        background=BackgroundTask(_unlink_temp, tmp_path),
    )


@app.get("/audits/{audit_id}/documents.zip")
def download_audit_documents_zip(audit_id: int, authorization: str = Header(None)):
    user = require_user(authorization)
    from backend.services.case_documents import build_case_zip

    package = build_case_zip(audit_id, user)
    if not package:
        raise HTTPException(status_code=404, detail="Case documents not found")
    fd, tmp_path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    with open(tmp_path, "wb") as handle:
        handle.write(package["data"])
    return FileResponse(
        path=tmp_path,
        filename=package["filename"],
        media_type="application/zip",
        background=BackgroundTask(_unlink_temp, tmp_path),
    )


@app.get("/statistics")
def case_statistics_api(authorization: str = Header(None)):
    user = require_user(authorization)
    from backend.services.case_documents import case_statistics

    return case_statistics(user)


@app.post("/audits/{audit_id}/stop")
def stop_audit_api(audit_id: int, authorization: str = Header(None)):
    user = require_user(authorization)
    from backend.services.audit_control import AuditControlError, stop_audit

    try:
        return stop_audit(audit_id, user)
    except AuditControlError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@app.delete("/audits/{audit_id}")
def delete_audit_api(audit_id: int, authorization: str = Header(None)):
    user = require_user(authorization)
    from backend.services.audit_control import AuditControlError, delete_audit_record

    try:
        return delete_audit_record(audit_id, user)
    except AuditControlError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@app.get("/history")
async def get_history(authorization: str = Header(None)):
    user = require_user(authorization)
    return list_user_history(user["id"])


@app.get("/audits/{audit_id}")
def get_audit_report(audit_id: int, authorization: str = Header(None)):
    user = require_user(authorization)
    from backend.db.database import SessionLocal
    from backend.db.models import AuditReport
    from backend.utils.report_references import enrich_report_references

    db = SessionLocal()
    try:
        row = db.query(AuditReport).filter(AuditReport.id == audit_id).first()
        if not row or (user.get("role") != "admin" and row.user_id != user.get("id")):
            raise HTTPException(status_code=404, detail="Audit report not found")
    finally:
        db.close()

    entry = get_completed_audit_report(audit_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Audit report not found")
    report = entry.get("report") or {}
    if isinstance(report, dict):
        enrich_report_references(report)
    return {
        "id": entry["id"],
        "audit_ref": report.get("audit_ref") if isinstance(report, dict) else "",
        "report": report,
    }


@app.get("/admin/metrics")
def admin_metrics(authorization: str = Header(None)):
    require_admin(authorization)
    return get_admin_metrics()


@app.get("/admin/users")
def admin_users(authorization: str = Header(None)):
    require_admin(authorization)
    metrics = get_admin_metrics()
    return {"users": metrics["per_user"]}


@app.post("/admin/users")
def admin_create_user(data: CreateUserRequest, authorization: str = Header(None)):
    require_admin(authorization)
    try:
        return create_user_account(data.email, data.password, data.role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.patch("/admin/users/{user_id}")
def admin_update_user(user_id: int, data: UserStatusRequest, authorization: str = Header(None)):
    require_admin(authorization)
    if not set_user_active(user_id, data.is_active):
        raise HTTPException(status_code=404, detail="User not found")
    return {"id": user_id, "is_active": data.is_active}


@app.get("/admin/users/{user_id}/audits")
def admin_user_audits(user_id: int, authorization: str = Header(None)):
    require_admin(authorization)
    return list_completed_audits_for_user(user_id)


@app.get("/admin/audits/{audit_id}/pdf")
def admin_audit_pdf(
    audit_id: int,
    report_type: Optional[str] = Query("medical"),
    authorization: str = Header(None),
):
    require_admin(authorization)
    entry = get_completed_audit_report(audit_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Audit report not found")
    from backend.utils.report_references import enrich_report_references

    if isinstance(entry.get("report"), dict):
        enrich_report_references(entry["report"])
    kind = resolve_report_kind(report_type)
    download_name = pdf_download_filename(
        entry["report"],
        completed_at=entry.get("completed_at"),
        kind=kind,
    )
    fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        if kind == "inspection":
            generate_inspection_pdf(entry["report"], tmp_path)
        else:
            generate_pdf(entry["report"], tmp_path)
    except Exception:
        _unlink_temp(tmp_path)
        raise
    return FileResponse(
        path=tmp_path,
        filename=download_name,
        media_type="application/pdf",
        background=BackgroundTask(_unlink_temp, tmp_path),
    )

def chunk_text(text, size=3000, overlap=300):
    chunks = []
    start = 0

    while start < len(text):
        chunks.append(text[start:start+size])
        start += size - overlap

    return chunks

