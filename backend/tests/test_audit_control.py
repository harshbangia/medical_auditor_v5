"""Stop and delete controls for statistics records. Does not run the audit engine."""

import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime
from unittest import mock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.db.models import AuditReport, Base, CaseDocument
from backend.services.audit_control import AuditControlError, delete_audit_record, stop_audit
from backend.services.audit_jobs import (
    AuditStopped,
    create_job,
    get_job,
    raise_if_cancelled,
    request_stop,
    run_job_in_background,
)
from backend.services.audit_store import record_audit_completed


class AuditStopTests(unittest.TestCase):
    def test_request_stop_marks_a_live_job(self):
        job = create_job()
        stopped = request_stop(job.job_id)
        self.assertIsNotNone(stopped)
        self.assertTrue(job.cancelled)
        with self.assertRaises(AuditStopped):
            raise_if_cancelled(job)

    def test_worker_discards_result_after_stop(self):
        job = create_job()
        started = threading.Event()
        release = threading.Event()
        success = []

        def runner(_job):
            started.set()
            release.wait(timeout=5)
            return {"ok": True}

        run_job_in_background(job, runner, on_success=lambda _job, result: success.append(result))
        self.assertTrue(started.wait(timeout=5))
        request_stop(job.job_id)
        release.set()

        deadline = time.time() + 5
        while time.time() < deadline and get_job(job.job_id).status not in ("stopped", "completed", "failed"):
            time.sleep(0.05)

        finished = get_job(job.job_id)
        self.assertEqual(finished.status, "stopped")
        self.assertEqual(success, [])
        self.assertIsNone(finished.result)


class AuditRecordControlTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.folder = tempfile.mkdtemp()
        self.session_patch = mock.patch(
            "backend.services.audit_control.SessionLocal",
            self.Session,
        )
        self.store_patch = mock.patch(
            "backend.services.audit_store.SessionLocal",
            self.Session,
        )
        self.root_patch = mock.patch(
            "backend.services.audit_control.document_root",
            return_value=self.folder,
        )
        self.session_patch.start()
        self.store_patch.start()
        self.root_patch.start()

    def tearDown(self):
        self.session_patch.stop()
        self.store_patch.stop()
        self.root_patch.stop()
        self.engine.dispose()

    def _add_audit(self, status="running", user_id=7, job_id="job-1"):
        db = self.Session()
        row = AuditReport(
            user_id=user_id,
            user_email="owner@example.com",
            job_id=job_id,
            status=status,
            file_count=1,
            report_json=json.dumps({"session_id": "sess-1"}),
            created_at=datetime.utcnow(),
        )
        db.add(row)
        db.commit()
        audit_id = row.id
        doc = CaseDocument(
            audit_id=audit_id,
            sequence=1,
            original_filename="bill.pdf",
            category="Hospital Bill",
            category_folder="09_Hospital_Bill",
            sheet_count=2,
            stored_name="1.bin",
        )
        db.add(doc)
        db.commit()
        db.close()
        stored = os.path.join(self.folder, str(audit_id))
        os.makedirs(stored, exist_ok=True)
        with open(os.path.join(stored, "1.bin"), "wb") as handle:
            handle.write(b"pdf")
        return audit_id

    def test_owner_can_stop_and_completion_does_not_overwrite(self):
        audit_id = self._add_audit()
        result = stop_audit(audit_id, {"id": 7, "role": "user"})
        self.assertEqual(result["status"], "stopped")
        record_audit_completed(job_id="job-1", report={"patient_details": {"name": "A"}}, status="completed")
        db = self.Session()
        row = db.query(AuditReport).filter(AuditReport.id == audit_id).one()
        self.assertEqual(row.status, "stopped")
        db.close()

    def test_other_user_cannot_stop_or_delete(self):
        audit_id = self._add_audit(status="completed")
        with self.assertRaises(AuditControlError) as stopped:
            stop_audit(audit_id, {"id": 9, "role": "user"})
        self.assertEqual(stopped.exception.status_code, 404)
        with self.assertRaises(AuditControlError) as deleted:
            delete_audit_record(audit_id, {"id": 9, "role": "user"})
        self.assertEqual(deleted.exception.status_code, 404)

    def test_delete_removes_record_and_files_and_refuses_running(self):
        running_id = self._add_audit(status="running", job_id="job-run")
        with self.assertRaises(AuditControlError) as running:
            delete_audit_record(running_id, {"id": 7, "role": "user"})
        self.assertEqual(running.exception.status_code, 409)

        audit_id = self._add_audit(status="completed", job_id="job-done")
        result = delete_audit_record(audit_id, {"id": 7, "role": "admin"})
        self.assertTrue(result["deleted"])
        self.assertFalse(os.path.isdir(os.path.join(self.folder, str(audit_id))))
        db = self.Session()
        self.assertIsNone(db.query(AuditReport).filter(AuditReport.id == audit_id).first())
        self.assertEqual(db.query(CaseDocument).filter(CaseDocument.audit_id == audit_id).count(), 0)
        db.close()


if __name__ == "__main__":
    unittest.main()
