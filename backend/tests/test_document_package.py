"""Filename, classification, and ZIP path rules for case document downloads."""

import io
import unittest
import zipfile

from backend.utils.document_package import (
    build_download_filename,
    classify_document,
    split_original_name,
    unique_download_names,
    zip_member_path,
)


class DocumentPackageTests(unittest.TestCase):
    def test_classifies_from_filename(self):
        self.assertEqual(classify_document("Discharge_Summary.pdf"), "Discharge Summary")
        self.assertEqual(classify_document("final_bill.pdf"), "Hospital Bill")
        self.assertEqual(classify_document("MRI_report.pdf"), "Radiology Report")
        self.assertEqual(classify_document("random_scan.pdf"), "Other Supporting Record")
        self.assertEqual(
            classify_document(
                "Manish_Kumar_Pathania_Audit_Report_20260702.pdf",
                "Pre-authorization and cashless approval are discussed in this report.",
            ),
            "Other Supporting Record",
        )

    def test_filename_wins_over_body_text(self):
        self.assertEqual(
            classify_document("pharmacy_bill.pdf", "Discharge summary and admission date"),
            "Pharmacy Bill",
        )

    def test_path_traversal_is_stripped(self):
        stem, ext = split_original_name("../../etc/passwd.pdf")
        self.assertEqual(stem, "passwd")
        self.assertEqual(ext, ".pdf")
        stem, ext = split_original_name("..\\..\\windows\\bill?.pdf")
        self.assertNotIn("..", stem)
        self.assertNotIn("\\", stem)
        self.assertEqual(ext, ".pdf")

    def test_download_name_keeps_extension_and_sequence(self):
        name = build_download_filename(
            case_label="Mrs. Durga Devi",
            category="Discharge Summary",
            sequence=2,
            original_filename="scan copy.pdf",
        )
        self.assertTrue(name.endswith(".pdf"))
        self.assertIn("_02_", name)
        self.assertNotIn(" ", name)
        self.assertNotIn("/", name)

    def test_colliding_names_get_a_suffix(self):
        names = unique_download_names(["Case_Bill_01_bill.pdf", "Case_Bill_01_bill.pdf"])
        self.assertEqual(names[0], "Case_Bill_01_bill.pdf")
        self.assertNotEqual(names[0], names[1])
        self.assertTrue(names[1].endswith(".pdf"))

    def test_zip_member_stays_inside_category_folder(self):
        member = zip_member_path("Discharge Summary", "../../secret.pdf")
        self.assertEqual(member, "07_Discharge_Summary/secret.pdf")
        self.assertEqual(zip_member_path("Hospital Bill", "bill.pdf").split("/")[0], "09_Hospital_Bill")
        self.assertFalse(member.startswith(".."))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(member, b"%PDF")
        with zipfile.ZipFile(io.BytesIO(buffer.getvalue())) as archive:
            self.assertEqual(archive.namelist(), ["07_Discharge_Summary/secret.pdf"])


if __name__ == "__main__":
    unittest.main()
