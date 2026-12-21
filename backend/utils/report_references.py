"""Attach source-document references to quoted report findings.

References are located in the uploaded case text. A finding is cited only
when its quote, a distinctive phrase, or an explicit filename is found in
that text. Medical conclusions are left unchanged.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from backend.notebook.page_index import chunks_from_case_text

_QUOTE_RE = re.compile(r"[\"“](.{12,220}?)[\"”]")
_PAGE_NEAR_RE = re.compile(r"\b(?:page|p\.?)\s*(\d+)\b", re.I)
_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9./%-]*")


def _norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").lower()).strip()


def format_reference(ref: dict) -> str:
    document = str(ref.get("document") or "").strip()
    if not document:
        return ""
    label = document
    page = ref.get("page")
    if page:
        label += f", page {page}"
    quote = str(ref.get("quote") or "").strip()
    if quote:
        clipped = quote if len(quote) <= 140 else quote[:137].rstrip() + "..."
        label += f' — "{clipped}"'
    return label


def reference_line(item: Any) -> str:
    if not isinstance(item, dict):
        return ""
    labels = []
    for ref in item.get("references") or []:
        if isinstance(ref, dict):
            label = format_reference(ref)
            if label:
                labels.append(label)
    if not labels:
        return ""
    return "Reference: " + "; ".join(labels)


def _chunks(case_text: str) -> List[Any]:
    if not (case_text or "").strip():
        return []
    return chunks_from_case_text(case_text)


def _filenames(chunks: Sequence[Any], report: dict) -> List[str]:
    names: List[str] = []
    seen = set()

    def add(name: Any) -> None:
        value = str(name or "").strip()
        key = value.lower()
        if value and key not in seen:
            seen.add(key)
            names.append(value)

    for chunk in chunks:
        add(getattr(chunk, "filename", ""))
    for src in report.get("document_sources") or []:
        if isinstance(src, dict):
            add(src.get("filename") or src.get("name"))
        else:
            add(src)
    for row in report.get("document_analysis") or []:
        if isinstance(row, dict):
            add(row.get("document"))
    for name in report.get("guidelines_used") or []:
        add(name)
    add(report.get("guideline_used"))
    return names


def _ref(document: str, page: Optional[int] = None, quote: str = "") -> dict:
    item = {"document": document, "quote": (quote or "").strip()}
    if page:
        item["page"] = int(page)
    item["label"] = format_reference(item)
    return item


def _dedupe(refs: Iterable[dict]) -> List[dict]:
    out: List[dict] = []
    seen = set()
    for ref in refs:
        key = (
            str(ref.get("document") or "").lower(),
            ref.get("page") or 0,
            _norm(ref.get("quote") or "")[:80],
        )
        if not key[0] or key in seen:
            continue
        seen.add(key)
        out.append(ref)
        if len(out) >= 4:
            break
    return out


def _locate_quote(quote: str, chunks: Sequence[Any]) -> List[dict]:
    needle = _norm(quote)
    if len(needle) < 12:
        return []
    hits = []
    for chunk in chunks:
        hay = _norm(getattr(chunk, "text", ""))
        if needle in hay or (len(needle) > 40 and needle[:40] in hay):
            hits.append(
                _ref(
                    getattr(chunk, "filename", "") or "",
                    getattr(chunk, "page", None),
                    quote,
                )
            )
    return hits


def _filename_mentions(text: str, filenames: Sequence[str]) -> List[dict]:
    blob = text or ""
    low = blob.lower()
    hits = []
    for name in filenames:
        stem = name.rsplit(".", 1)[0]
        if name.lower() not in low and (len(stem) < 5 or stem.lower() not in low):
            continue
        page = None
        window = low
        idx = low.find(name.lower())
        if idx < 0:
            idx = low.find(stem.lower())
        if idx >= 0:
            window = blob[max(0, idx - 40) : idx + len(name) + 40]
        match = _PAGE_NEAR_RE.search(window)
        if match:
            page = int(match.group(1))
        hits.append(_ref(name, page))
    return hits


def _phrase_hits(text: str, chunks: Sequence[Any]) -> List[dict]:
    words = _WORD_RE.findall(text or "")
    if len(words) < 7 or not chunks:
        return []
    hits = []
    # Distinctive windows only: a phrase must land in one document.
    for start in range(0, min(len(words) - 6, 40), 3):
        phrase = " ".join(words[start : start + 7])
        if len(phrase) < 36:
            continue
        needle = _norm(phrase)
        matched = []
        for chunk in chunks:
            if needle in _norm(getattr(chunk, "text", "")):
                matched.append(chunk)
        documents = {getattr(chunk, "filename", "") for chunk in matched}
        if len(documents) == 1 and matched:
            chunk = matched[0]
            hits.append(
                _ref(
                    getattr(chunk, "filename", "") or "",
                    getattr(chunk, "page", None),
                    phrase,
                )
            )
        if len(hits) >= 3:
            break
    return hits


def find_references(text: str, chunks: Sequence[Any], filenames: Sequence[str]) -> List[dict]:
    refs: List[dict] = []
    for quote in _QUOTE_RE.findall(text or ""):
        refs.extend(_locate_quote(quote, chunks))
    refs.extend(_filename_mentions(text or "", filenames))
    if not refs:
        refs.extend(_phrase_hits(text or "", chunks))
    return _dedupe(refs)


def _text_of(item: Any, keys: Sequence[str]) -> str:
    if isinstance(item, str):
        return item
    if not isinstance(item, dict):
        return ""
    return " ".join(str(item.get(key) or "") for key in keys)


def _attach_list(rows: Any, keys: Sequence[str], chunks: Sequence[Any], filenames: Sequence[str]) -> None:
    if not isinstance(rows, list):
        return
    for item in rows:
        if isinstance(item, dict):
            item["references"] = find_references(_text_of(item, keys), chunks, filenames)
        elif isinstance(item, str):
            # Keep string gaps as strings; references live on the report index.
            continue


def attach_report_references(report: dict, case_text: str = "") -> dict:
    """Add references to quoted findings. Does not change audit conclusions."""
    if not isinstance(report, dict) or report.get("error"):
        return report

    chunks = _chunks(case_text)
    filenames = _filenames(chunks, report)

    _attach_list(report.get("observations"), ("question", "analysis", "answer"), chunks, filenames)
    _attach_list(
        report.get("guideline_deviations"),
        ("issue", "case_evidence", "guideline_expectation"),
        chunks,
        filenames,
    )
    _attach_list(report.get("timeline"), ("date", "event"), chunks, filenames)
    _attach_list(
        report.get("clinical_findings"),
        ("parameter", "value", "comment", "source"),
        chunks,
        filenames,
    )
    _attach_list(report.get("fraud_abuse_findings"), ("indicator", "evidence"), chunks, filenames)
    _attach_list(report.get("billing_disallowances"), ("title", "reason", "evidence"), chunks, filenames)
    _attach_list(report.get("documentation_gaps"), ("title", "finding", "evidence"), chunks, filenames)
    _attach_list(report.get("qa_section"), ("question", "answer", "justification"), chunks, filenames)
    _attach_list(report.get("document_analysis"), ("document", "key_content"), chunks, filenames)
    for row in report.get("document_analysis") or []:
        if not isinstance(row, dict):
            continue
        document = str(row.get("document") or "").strip()
        if not document:
            continue
        existing = row.get("references") or []
        if not any(str(ref.get("document") or "").lower() == document.lower() for ref in existing if isinstance(ref, dict)):
            row["references"] = _dedupe([_ref(document)] + list(existing))

    for key in ("inference", "auditor_conclusion", "auditor_observation_summary"):
        text = str(report.get(key) or "")
        if text:
            report[f"{key}_references"] = find_references(text, chunks, filenames)

    # Clinical findings may already name a source file from extraction.
    for row in report.get("clinical_findings") or []:
        if not isinstance(row, dict):
            continue
        source = str(row.get("source") or "").strip()
        if source and source.lower() not in {"case documents", "—", "-"}:
            existing = row.get("references") or []
            if not any(str(ref.get("document") or "").lower() == source.lower() for ref in existing if isinstance(ref, dict)):
                row["references"] = _dedupe([_ref(source)] + list(existing))

    cited = []
    for collection in (
        report.get("observations"),
        report.get("guideline_deviations"),
        report.get("timeline"),
        report.get("clinical_findings"),
        report.get("fraud_abuse_findings"),
        report.get("qa_section"),
    ):
        for item in collection or []:
            if isinstance(item, dict):
                cited.extend(item.get("references") or [])
    for key in ("inference_references", "auditor_conclusion_references"):
        cited.extend(report.get(key) or [])

    index = []
    seen = set()
    for ref in cited:
        if not isinstance(ref, dict):
            continue
        document = str(ref.get("document") or "").strip()
        if not document or document.lower() in seen:
            continue
        seen.add(document.lower())
        index.append({"document": document})
    report["references"] = index
    return report


def case_text_for_report(report: dict) -> str:
    session_id = str((report or {}).get("session_id") or "").strip()
    if not session_id:
        return ""
    try:
        from backend.services import qa_session_cache

        cached = qa_session_cache.get(session_id) or {}
    except Exception:
        return ""
    return str(cached.get("notebook_corpus") or cached.get("case_text") or "")


def enrich_report_references(report: dict) -> dict:
    """Attach references using stored session text when the report has a session."""
    if not isinstance(report, dict):
        return report
    return attach_report_references(report, case_text_for_report(report))
