import os
import tempfile
import unittest

from backend.utils.report_references import attach_report_references, find_references
from backend.notebook.page_index import chunks_from_case_text
from backend.utils.glowix_proforma_pdf import generate_glowix_medical_audit_report_pdf


CASE_TEXT = """
=== Source document: discharge_summary.pdf ===
=== Page 2 — vision transcription (discharge_summary.pdf) ===
Final diagnosis: acute L3 compression fracture after a fall.
Patient was advised complete bed rest.

=== Source document: hospital_bill.pdf ===
=== Page 1 ===
Room rent billed for 4 days. Total bill Rs. 84,500.
"""


class ReportReferenceTests(unittest.TestCase):
    def test_quote_is_tied_to_source_document_and_page(self):
        chunks = chunks_from_case_text(CASE_TEXT)
        refs = find_references(
            'The discharge summary records "acute L3 compression fracture after a fall".',
            chunks,
            ["discharge_summary.pdf", "hospital_bill.pdf"],
        )
        self.assertTrue(refs)
        self.assertEqual(refs[0]["document"], "discharge_summary.pdf")
        self.assertEqual(refs[0]["page"], 2)
        self.assertIn("acute L3 compression fracture", refs[0]["quote"])

    def test_missing_quote_does_not_invent_a_source(self):
        chunks = chunks_from_case_text(CASE_TEXT)
        refs = find_references(
            'The notes say "patient underwent emergency laparotomy".',
            chunks,
            ["discharge_summary.pdf", "hospital_bill.pdf"],
        )
        self.assertEqual(refs, [])

    def test_attach_adds_references_without_changing_conclusion(self):
        report = {
            "inference": "Admission is supported by the recorded fracture.",
            "observations": [
                {
                    "question": "Is the fracture documented?",
                    "analysis": 'discharge_summary.pdf states "acute L3 compression fracture after a fall".',
                    "answer": "Supported",
                }
            ],
            "auditor_conclusion": "Approve with the documented diagnosis.",
        }
        attach_report_references(report, CASE_TEXT)
        self.assertEqual(report["auditor_conclusion"], "Approve with the documented diagnosis.")
        refs = report["observations"][0]["references"]
        self.assertEqual(refs[0]["document"], "discharge_summary.pdf")
        self.assertTrue(any(item["document"] == "discharge_summary.pdf" for item in report["references"]))

    def test_pdf_prints_reference_line(self):
        report = {
            "patient_details": {"name": "Test Patient", "age": "40", "sex": "Female"},
            "claim_details": {"diagnosis": "Fracture", "hospital": "City Hospital"},
            "observations": [
                {
                    "question": "Is the fracture documented?",
                    "analysis": "The discharge summary records the acute fracture.",
                    "answer": "Supported",
                    "references": [
                        {
                            "document": "discharge_summary.pdf",
                            "page": 2,
                            "quote": "acute L3 compression fracture after a fall",
                            "label": 'discharge_summary.pdf, page 2 — "acute L3 compression fracture after a fall"',
                        }
                    ],
                }
            ],
            "references": [{"document": "discharge_summary.pdf"}],
            "inference": "Admission is supported.",
        }
        fd, path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        try:
            generate_glowix_medical_audit_report_pdf(report, path)
            import fitz

            doc = fitz.open(path)
            text = "\n".join(page.get_text() for page in doc)
            doc.close()
        finally:
            os.remove(path)
        self.assertIn("discharge_summary.pdf", text)
        self.assertIn("Reference:", text)
        self.assertIn("References", text)


if __name__ == "__main__":
    unittest.main()
