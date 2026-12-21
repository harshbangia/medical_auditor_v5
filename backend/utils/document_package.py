"""Classify claim uploads and build safe download names.

Original filenames and stored bytes are left unchanged. Formatted names are
used only when a file is downloaded.
"""

from __future__ import annotations

import os
import re
from typing import Iterable, List, Sequence, Tuple

# Predictable ZIP folders. Order is the folder prefix.
CATEGORIES: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("Claim Form", "01_Claim_Form", ("claim form", "claimform", "claim_form")),
    ("Pre-authorization", "02_Pre_Authorization", ("pre auth", "preauth", "pre-auth", "cashless", "authorization letter")),
    ("Admission Record", "03_Admission_Record", ("admission record", "admission form", "admission request", "indoor", "case paper")),
    ("Clinical Notes", "04_Clinical_Notes", ("progress note", "clinical note", "treatment sheet", "nursing", "prescription")),
    ("Investigation Report", "05_Investigation_Report", ("investigation", "laboratory", "lab report", "pathology", "biochemistry", "blood report")),
    ("Radiology Report", "06_Radiology_Report", ("radiology", "x-ray", "xray", "x ray", "mri", "ct scan", "hrct", "ultrasound", "usg")),
    ("Discharge Summary", "07_Discharge_Summary", ("discharge",)),
    ("Pharmacy Bill", "08_Pharmacy_Bill", ("pharmacy", "medicine bill", "drug bill")),
    ("Hospital Bill", "09_Hospital_Bill", ("final bill", "hospital bill", "itemized", "itemised", "invoice", "bill")),
    ("Implant Record", "10_Implant_Record", ("implant", "sticker")),
    ("Insurer Correspondence", "11_Insurer_Correspondence", ("query letter", "repudiation", "denial", "tpa", "insurer")),
    ("Policy and Identity", "12_Policy_and_Identity", ("policy", "aadhaar", "aadhar", "pan card", "id card", "kyc")),
    ("Other Supporting Record", "13_Other_Supporting_Record", ()),
)

_CATEGORY_BY_LABEL = {label: folder for label, folder, _ in CATEGORIES}
_OTHER = "Other Supporting Record"
_SAFE_EXT = re.compile(r"^\.[A-Za-z0-9]{1,8}$")
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def category_folder(category: str) -> str:
    return _CATEGORY_BY_LABEL.get(category, _CATEGORY_BY_LABEL[_OTHER])


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _match_category(blob: str) -> str:
    haystack = _norm(blob)
    if not haystack:
        return ""
    for label, _folder, needles in CATEGORIES:
        if label == _OTHER:
            continue
        if any(_norm(needle) and _norm(needle) in haystack for needle in needles):
            return label
    return ""


def classify_document(filename: str, text: str = "") -> str:
    """Classify from the filename first, then from extracted text."""
    name = _norm(filename)
    if "audit report" in name or "inspection report" in name:
        return _OTHER
    return _match_category(filename) or _match_category(text[:800]) or _OTHER


def count_pdf_sheets(data: bytes) -> int:
    """Return the PDF page count. Unreadable files count as 0 sheets."""
    if not data:
        return 0
    try:
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        try:
            return int(doc.page_count or 0)
        finally:
            doc.close()
    except Exception:
        return 0


def extract_preview_text(data: bytes, max_pages: int = 2, max_chars: int = 4000) -> str:
    if not data:
        return ""
    try:
        import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        try:
            parts = []
            for index, page in enumerate(doc):
                if index >= max_pages:
                    break
                parts.append(page.get_text("text") or "")
            return "\n".join(parts)[:max_chars]
        finally:
            doc.close()
    except Exception:
        return ""


def split_original_name(filename: str) -> Tuple[str, str]:
    """Return a basename stem and a preserved extension. Never returns a path."""
    raw = (filename or "").replace("\\", "/")
    base = os.path.basename(raw).strip()
    if base in {"", ".", ".."}:
        base = "document.pdf"
    stem, ext = os.path.splitext(base)
    ext = ext.lower()
    if not _SAFE_EXT.match(ext):
        ext = ".pdf"
    stem = _UNSAFE.sub("_", stem)
    stem = re.sub(r"\s+", "_", stem)
    stem = re.sub(r"_+", "_", stem).strip("._")
    if not stem or stem in {".", ".."}:
        stem = "document"
    return stem[:80], ext


def sanitize_label(value: str, fallback: str = "Case") -> str:
    stem, _ext = split_original_name(f"{value or fallback}.pdf")
    return stem or fallback


def build_download_filename(
    *,
    case_label: str,
    category: str,
    sequence: int,
    original_filename: str,
) -> str:
    stem, ext = split_original_name(original_filename)
    category_slug = sanitize_label(category.replace(" / ", " "), "Document")
    label = sanitize_label(case_label, "Case")
    seq = max(1, int(sequence or 1))
    return f"{label}_{category_slug}_{seq:02d}_{stem}{ext}"


def unique_download_names(names: Sequence[str]) -> List[str]:
    """Keep the convention and add a stable suffix when two names collide."""
    seen = {}
    out: List[str] = []
    for name in names:
        stem, ext = os.path.splitext(name)
        key = name.lower()
        count = seen.get(key, 0) + 1
        seen[key] = count
        if count == 1:
            out.append(name)
            continue
        candidate = f"{stem}_{count:02d}{ext}"
        while candidate.lower() in seen:
            count += 1
            candidate = f"{stem}_{count:02d}{ext}"
        seen[candidate.lower()] = 1
        out.append(candidate)
    return out


def zip_member_path(category: str, download_filename: str) -> str:
    """ZIP path with a fixed category folder and a basename only."""
    folder = category_folder(category)
    base = os.path.basename(download_filename.replace("\\", "/"))
    if not base or base in {".", ".."} or ".." in base:
        base = "document.pdf"
    return f"{folder}/{base}"


def describe_upload(filename: str, data: bytes) -> dict:
    text = extract_preview_text(data)
    category = classify_document(filename, text)
    return {
        "original_filename": os.path.basename((filename or "document.pdf").replace("\\", "/")),
        "category": category,
        "category_folder": category_folder(category),
        "sheet_count": count_pdf_sheets(data),
    }


def total_sheets(counts: Iterable[int]) -> int:
    return sum(max(0, int(count or 0)) for count in counts)
