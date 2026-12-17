import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import fitz
import spacy

from app.config import get_settings

_nlp = None
_hf_ner = None
_hf_attempted = False


def get_spacy_model():
    global _nlp
    if _nlp is None:
        try:
            _nlp = spacy.load("en_core_web_sm")
        except OSError:
            _nlp = spacy.blank("en")
    return _nlp


def get_hf_ner_pipeline():
    global _hf_ner, _hf_attempted
    if _hf_attempted:
        return _hf_ner
    _hf_attempted = True
    settings = get_settings()
    if not settings.ENABLE_HF_NER:
        return None
    try:
        from transformers import pipeline
        _hf_ner = pipeline("token-classification", model=settings.HF_NER_MODEL, aggregation_strategy="simple")
    except Exception:
        _hf_ner = None
    return _hf_ner


# Verhoeff tables for Aadhaar checksum validation
_VERHOEFF_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_VERHOEFF_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def _verhoeff_valid(number_str: str) -> bool:
    digits = re.sub(r"\D", "", number_str)
    if len(digits) != 12:
        return False
    c = 0
    for i, item in enumerate(reversed(digits)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(item)]]
    return c == 0


def _luhn_valid(number_str: str) -> bool:
    digits = [int(d) for d in re.sub(r"\D", "", number_str)]
    if not (13 <= len(digits) <= 19):
        return False
    checksum = 0
    parity = len(digits) % 2
    for i, d in enumerate(digits):
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0


def mask_sensitive_value(value: str, category: str) -> str:
    val = value.strip()
    cat = category.upper()
    if cat == "SIGNATURE_IMAGE":
        return "[SIGNATURE_IMAGE]"
    if cat in {"CVV", "PASSWORD"}:
        return "*" * max(len(val), 3)
    if len(val) <= 4:
        return "*" * len(val)
    if cat == "EMAIL" and "@" in val:
        local, domain = val.split("@", 1)
        masked_local = local[0] + "***" if len(local) >= 1 else "***"
        return f"{masked_local}@{domain}"
    if cat == "UPI_ID" and "@" in val:
        local, handle = val.split("@", 1)
        return f"{local[:2]}***@{handle}"
    if cat == "AADHAAR":
        digits = re.sub(r"\D", "", val)
        return f"{digits[:4]}XXXXXXXX" if len(digits) >= 4 else "XXXXXXXXXXXX"
    if cat == "PAN" and len(val) == 10:
        return f"{val[:5]}XXXX{val[-1]}"
    if cat == "PHONE":
        digits = re.sub(r"\D", "", val)
        return f"{digits[:5]}{'X' * max(len(digits) - 5, 4)}" if len(digits) >= 6 else "XXXXXXXXXX"
    if cat == "CARD_NUMBER":
        digits = re.sub(r"\D", "", val)
        return f"XXXX-XXXX-XXXX-{digits[-4:]}" if len(digits) >= 4 else "XXXX-XXXX-XXXX-XXXX"
    return f"{val[:2]}{'*' * max(len(val) - 4, 4)}{val[-2:]}"


@dataclass
class DetectedEntity:
    category: str
    original_value: str
    masked_value: str
    confidence_score: Optional[float]
    page_number: int
    start_offset: int
    end_offset: int
    line_number: int
    context_snippet: str
    detection_source: str
    bbox: Optional[List[float]] = None


REGEX_RULES: List[Tuple[str, re.Pattern, float]] = [
    (
        "EMAIL",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        0.98,
    ),
    (
        "UPI_ID",
        re.compile(
            r"(?:\b[A-Za-z0-9.\-_]{2,64}@(?:oksbi|okicici|okhdfcbank|okaxis|ybl|ibl|axl|paytm|upi|apl|icici|sbi|hdfcbank|axisbank|kotak|fbl|indus|airtel|jio|postbank)\b)|(?:(?:UPI\s*(?:ID|Handle)?)\s*[:\-]\s*([A-Za-z0-9.\-_]{2,64}@[A-Za-z0-9]{2,32}))",
            re.IGNORECASE,
        ),
        0.94,
    ),
    (
        "GSTIN",
        re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"),
        0.96,
    ),
    (
        "PAN",
        re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"),
        0.95,
    ),
    (
        "IFSC",
        re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"),
        0.95,
    ),
    (
        "SSN",
        re.compile(r"\b(?!000|666|9\d{2})\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b"),
        0.94,
    ),
    (
        "AADHAAR",
        re.compile(r"\b[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}\b"),
        0.84,
    ),
    (
        "CARD_NUMBER",
        re.compile(r"\b(?:\d{4}[\s-]?){3}\d{4}\b"),
        0.82,
    ),
    (
        "DRIVING_LICENCE",
        re.compile(
            r"(?:\b[A-Z]{2}[-\s]?\d{2}[-\s]?(?:19|20)\d{2}[-\s]?\d{7}\b)|(?:(?:Driving[ \t]*Licen[cs]e|DL)[ \t]*(?:No\.?|Number|#|:)?[ \t]*[:\-]?[ \t]*([A-Z0-9\- ]{8,20}))",
            re.IGNORECASE,
        ),
        0.91,
    ),
    (
        "VOTER_ID",
        re.compile(r"\b[A-Z]{3}[0-9]{7}\b"),
        0.89,
    ),
    (
        "PASSPORT",
        re.compile(
            r"(?:Passport[ \t]*(?:No\.?|Number|#|:)?[ \t]*[:\-]?[ \t]*([A-Z0-9]{6,10}))|\b([A-PR-WYa-pr-wy][1-9]\d[ \t]?\d{4}[1-9])\b",
            re.IGNORECASE,
        ),
        0.89,
    ),
    (
        "BANK_ACCOUNT",
        re.compile(
            r"(?:(?:Bank[ \t]*)?(?:Account|Acct|A/C)[ \t]*(?:No\.?|Number|#|:)?[ \t]*[:\-]?[ \t]*(\d{9,18}))|\b[A-Z]{2}\d{2}[A-Z0-9]{11,26}\b",
            re.IGNORECASE,
        ),
        0.92,
    ),
    (
        "CVV",
        re.compile(r"(?:(?:CVV|CVC|Security[ \t]*Code)[ \t]*[:\-][ \t]*(\d{3,4})\b)", re.IGNORECASE),
        0.94,
    ),
    (
        "PHONE",
        re.compile(
            r"(?:(?<=^)|(?<=[\s:,(|]))(?:\+?\d{1,3}[ \t.-]?)?(?:\(?\d{3}\)?[ \t.-]?\d{3}[ \t.-]?\d{4}|[6-9]\d{9}|\d{5}[ \t-]\d{5})(?=$|[\s.,;)|])"
        ),
        0.88,
    ),
    (
        "DATE_OF_BIRTH",
        re.compile(
            r"(?:(?:DOB|Date[ \t]*of[ \t]*Birth|Birth[ \t]*Date|D\.O\.B\.?)[ \t]*[:\-][ \t]*(\d{1,2}[\/\-.]\d{1,2}[\/\-.]\d{2,4}|\d{4}[\/\-.]\d{1,2}[\/\-.]\d{1,2}|\d{1,2}[ \t]+[A-Za-z]{3,9}[ \t]+\d{4}))",
            re.IGNORECASE,
        ),
        0.93,
    ),
    (
        "GENDER",
        re.compile(
            r"(?:(?:Gender|Sex)[ \t]*[:\-][ \t]*(Male|Female|Other|Non-Binary|Transgender)\b)",
            re.IGNORECASE,
        ),
        0.91,
    ),
    (
        "ADDRESS",
        re.compile(
            r"(?:(?:Address|Residential[ \t]*Address|Permanent[ \t]*Address)[ \t]*[:\-][ \t]*([^\n|]{8,120}))|\b\d{1,5}[ \t]+[A-Za-z0-9., \t]{3,45}[ \t]+(?:Street|St\.?|Avenue|Ave\.?|Road|Rd\.?|Boulevard|Blvd\.?|Lane|Ln\.?|Drive|Dr\.?|Court|Ct\.?|Way|Sector|Nagar|Colony|Marg|Layout|Phase)\b(?:[ \t,]+[A-Za-z0-9 \t\-]{2,35})?(?:[ \t,-]+\d{5,6})?",
            re.IGNORECASE,
        ),
        0.85,
    ),
    (
        "AUTH_TOKEN",
        re.compile(
            r"\b(?:sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z\-_]{30,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})\b"
        ),
        0.97,
    ),
    (
        "API_KEY",
        re.compile(
            r"(?:(?:API[_\t ]?Key|Auth[_\t ]?Token|Access[_\t ]?Token|Secret[_\t ]?Key)[ \t]*[:=][ \t]*([A-Za-z0-9_\-./+]{8,128}))",
            re.IGNORECASE,
        ),
        0.95,
    ),
    (
        "PASSWORD",
        re.compile(r"(?:(?:Password|Passcode|PIN[ \t]*Code)[ \t]*[:=][ \t]*([^\s,;]{4,64}))", re.IGNORECASE),
        0.94,
    ),
    (
        "EMPLOYEE_ID",
        re.compile(
            r"(?:(?:Employee|Emp|Staff)[ \t]*(?:ID|Id|No\.?|Code|#)[ \t]*[:\-]?[ \t]*([A-Z0-9\-]{3,20}))",
            re.IGNORECASE,
        ),
        0.90,
    ),
    (
        "MEDICAL_RECORD",
        re.compile(
            r"(?:(?:MRN|Medical[ \t]*Record[ \t]*(?:No\.?|Number|#)|Patient[ \t]*ID)[ \t]*[:\-]?[ \t]*([A-Z0-9\-]{4,24}))",
            re.IGNORECASE,
        ),
        0.92,
    ),
    (
        "PERSON",
        re.compile(
            r"(?:(?:Full[ \t]*Name|Applicant[ \t]*Name|Employee[ \t]*Name|Customer[ \t]*Name|Patient[ \t]*Name|Name)[ \t]*[:\-][ \t]*([A-Z][A-Za-z.'\-]+(?:[ \t]+[A-Z][A-Za-z.'\-]+){0,3}))"
        ),
        0.91,
    ),
]

CONFIDENTIAL_KEYWORDS = [
    "confidential",
    "strictly private",
    "restricted",
    "internal use only",
    "proprietary",
    "non-disclosure",
    "nda",
    "salary",
    "compensation",
    "medical record",
    "diagnosis",
    "patient id",
    "tax return",
    "bank statement",
    "routing number",
    "swift code",
    "secret key",
    "private key",
    "password",
]


def _line_and_snippet(text: str, start: int, end: int) -> Tuple[int, str]:
    line_num = text[:start].count("\n") + 1
    ctx_start = max(0, start - 30)
    ctx_end = min(len(text), end + 30)
    snippet = text[ctx_start:ctx_end].replace("\n", " ").strip()
    return line_num, snippet


def _find_ocr_bbox(value: str, ocr_blocks: List[Dict[str, Any]]) -> Optional[List[float]]:
    """Find a merged PDF-space bounding box matching an entity across OCR blocks."""
    if not ocr_blocks or not value:
        return None
    norm_val = re.sub(r"\s+", "", value).lower()
    if len(norm_val) < 2:
        return None

    # 1. Exact/substring single block match
    for blk in ocr_blocks:
        btxt = re.sub(r"\s+", "", blk.get("text", "")).lower()
        if norm_val in btxt:
            return blk.get("bbox")

    # 2. Sliding window across adjacent OCR blocks (e.g., split Aadhaar or full name)
    n = len(ocr_blocks)
    for i in range(n):
        combined = ""
        boxes = []
        for j in range(i, min(i + 6, n)):
            combined += re.sub(r"\s+", "", ocr_blocks[j].get("text", "")).lower()
            boxes.append(ocr_blocks[j]["bbox"])
            if norm_val in combined:
                return [
                    round(min(b[0] for b in boxes), 2),
                    round(min(b[1] for b in boxes), 2),
                    round(max(b[2] for b in boxes), 2),
                    round(max(b[3] for b in boxes), 2),
                ]
            if len(combined) > len(norm_val) + 12:
                break
    return None


def _resolve_pdf_bbox(
    pdf_doc: Optional[fitz.Document],
    page_idx: int,
    value: str,
    page_detail: Optional[Any] = None,
) -> Optional[List[float]]:
    if page_detail is not None and getattr(page_detail, "is_scanned", False):
        return _find_ocr_bbox(value, getattr(page_detail, "ocr_blocks", []))

    if pdf_doc is not None and 1 <= page_idx <= len(pdf_doc):
        try:
            page = pdf_doc[page_idx - 1]
            rects = page.search_for(value)
            if rects:
                r = rects[0]
                return [round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2)]
        except Exception:
            pass
    return None


def analyze_document_text(
    pages: List[str],
    custom_patterns: Optional[List[Dict[str, Any]]] = None,
    page_details: Optional[List[Any]] = None,
    pdf_path: Optional[str] = None,
) -> Tuple[List[DetectedEntity], List[Dict[str, Any]], str]:
    """
    Analyze document pages for PII, Indian Gov IDs, financial data, signatures, and confidential sections.
    Combines regex, checksum validation (Verhoeff/Luhn), OCR block mapping, and spaCy/HF NER.
    """
    nlp = get_spacy_model()
    hf_ner = get_hf_ner_pipeline()

    engines_used = ["spaCy (en_core_web_sm)", "Pattern & Checksum Engine"]
    if hf_ner is not None:
        engines_used.append("Hugging Face Transformers NER")

    pdf_doc = None
    if pdf_path:
        try:
            pdf_doc = fitz.open(pdf_path)
        except Exception:
            pdf_doc = None

    entities: List[DetectedEntity] = []
    confidential_sections: List[Dict[str, Any]] = []
    seen_spans = set()

    try:
        for page_idx, page_text in enumerate(pages, start=1):
            p_detail = (
                page_details[page_idx - 1]
                if page_details and page_idx - 1 < len(page_details)
                else None
            )

            # Signature image detection on PDF pages
            if p_detail is not None and getattr(p_detail, "signature_boxes", None):
                for s_idx, s_box in enumerate(p_detail.signature_boxes, start=1):
                    entities.append(
                        DetectedEntity(
                            category="SIGNATURE_IMAGE",
                            original_value=f"__SIGNATURE_BOX_{page_idx}_{s_idx}__",
                            masked_value="[SIGNATURE_IMAGE]",
                            confidence_score=0.86,
                            page_number=page_idx,
                            start_offset=0,
                            end_offset=0,
                            line_number=1,
                            context_snippet=f"Embedded signature image on page {page_idx}",
                            detection_source="image_detector",
                            bbox=s_box,
                        )
                    )

            if not page_text.strip():
                continue

            # 1. Regex + Checksum detectors
            for category, pattern, base_conf in REGEX_RULES:
                for match in pattern.finditer(page_text):
                    val = None
                    start, end = match.start(), match.end()
                    if match.lastindex:
                        for g_idx in range(1, match.lastindex + 1):
                            if match.group(g_idx):
                                val = match.group(g_idx).strip()
                                start, end = match.start(g_idx), match.end(g_idx)
                                break
                    if val is None:
                        val = match.group(0).strip()

                    if len(val) < 3 or (category != "CVV" and len(val) < 4 and category != "PERSON"):
                        continue

                    conf = base_conf
                    if category == "AADHAAR":
                        if end < len(page_text) and page_text[end:end + 1].isdigit():
                            continue
                        conf = 0.97 if _verhoeff_valid(val) else 0.82
                    elif category == "PAN":
                        # 4th char in Indian PAN denotes holder type (P,C,H,A,B,G,J,L,F,T)
                        if val[3] in "PCHABGJLFT":
                            conf = 0.97
                    elif category == "CARD_NUMBER":
                        conf = 0.97 if _luhn_valid(val) else 0.76
                    elif category == "PHONE":
                        digits_only = re.sub(r"\D", "", val)
                        if len(digits_only) < 10 or len(digits_only) > 13:
                            continue
                        if len(digits_only) == 12 and not val.strip().startswith("+"):
                            continue
                    elif category == "PASSPORT":
                        # Avoid plain 8-digit numbers or false positives when not labeled
                        if not any(ch.isalpha() for ch in val):
                            continue

                    overlaps = any(
                        p == page_idx and not (end <= s or start >= e)
                        for (p, s, e) in seen_spans
                    )
                    if overlaps:
                        continue

                    seen_spans.add((page_idx, start, end))
                    line_num, snippet = _line_and_snippet(page_text, start, end)
                    bbox = _resolve_pdf_bbox(pdf_doc, page_idx, val, p_detail)
                    entities.append(
                        DetectedEntity(
                            category=category,
                            original_value=val,
                            masked_value=mask_sensitive_value(val, category),
                            confidence_score=round(conf, 2),
                            page_number=page_idx,
                            start_offset=start,
                            end_offset=end,
                            line_number=line_num,
                            context_snippet=snippet,
                            detection_source="regex",
                            bbox=bbox,
                        )
                    )

            # 2. spaCy NER (focus on PERSON and non-label GPE/LOC/ORG)
            _LABEL_STOPWORDS = {"PAN", "AADHAAR", "IFSC", "UPI", "DOB", "CVV", "MRN", "GSTIN", "PIN", "ID", "NO", "PDF", "KYC", "EMP", "DL", "API", "OTP"}
            doc = nlp(page_text[:100000])
            for ent in doc.ents:
                mapped_cat = None
                if ent.label_ == "PERSON":
                    mapped_cat = "PERSON"
                elif ent.label_ in {"GPE", "LOC"}:
                    mapped_cat = "LOCATION"
                elif ent.label_ == "ORG" and len(ent.text.strip()) >= 5 and not ent.text.strip().isupper():
                    mapped_cat = "ORG"
                if not mapped_cat:
                    continue

                val = ent.text.strip()
                if len(val) < 3 or val.isdigit() or val.upper() in _LABEL_STOPWORDS or "\n" in val:
                    continue

                overlaps = any(
                    p == page_idx and not (ent.end_char <= s or ent.start_char >= e)
                    for (p, s, e) in seen_spans
                )
                if overlaps:
                    continue

                seen_spans.add((page_idx, ent.start_char, ent.end_char))
                line_num, snippet = _line_and_snippet(page_text, ent.start_char, ent.end_char)
                bbox = _resolve_pdf_bbox(pdf_doc, page_idx, val, p_detail)
                entities.append(
                    DetectedEntity(
                        category=mapped_cat,
                        original_value=val,
                        masked_value=mask_sensitive_value(val, mapped_cat),
                        confidence_score=None,
                        page_number=page_idx,
                        start_offset=ent.start_char,
                        end_offset=ent.end_char,
                        line_number=line_num,
                        context_snippet=snippet,
                        detection_source="spacy",
                        bbox=bbox,
                    )
                )

            # 3. Optional Hugging Face Transformers NER
            if hf_ner is not None:
                try:
                    hf_results = hf_ner(page_text[:15000])
                    for item in hf_results:
                        grp = item.get("entity_group", "")
                        if grp not in {"PER", "ORG", "LOC"}:
                            continue
                        cat = "PERSON" if grp == "PER" else ("LOCATION" if grp == "LOC" else "ORG")
                        s_off = int(item.get("start", 0))
                        e_off = int(item.get("end", 0))
                        val = page_text[s_off:e_off].strip()
                        if len(val) < 2:
                            continue
                        overlaps = any(
                            p == page_idx and not (e_off <= s or s_off >= e)
                            for (p, s, e) in seen_spans
                        )
                        if overlaps:
                            continue
                        seen_spans.add((page_idx, s_off, e_off))
                        line_num, snippet = _line_and_snippet(page_text, s_off, e_off)
                        bbox = _resolve_pdf_bbox(pdf_doc, page_idx, val, p_detail)
                        entities.append(
                            DetectedEntity(
                                category=cat,
                                original_value=val,
                                masked_value=mask_sensitive_value(val, cat),
                                confidence_score=round(float(item.get("score", 0.0)), 2),
                                page_number=page_idx,
                                start_offset=s_off,
                                end_offset=e_off,
                                line_number=line_num,
                                context_snippet=snippet,
                                detection_source="hf_transformer",
                                bbox=bbox,
                            )
                        )
                except Exception:
                    pass

            # 4. Confidential keywords & sections
            for line_idx, line in enumerate(page_text.splitlines(), start=1):
                lower_line = line.lower()
                matched_kws = [kw for kw in CONFIDENTIAL_KEYWORDS if kw in lower_line]
                if matched_kws:
                    confidential_sections.append(
                        {
                            "page_number": page_idx,
                            "line_number": line_idx,
                            "matched_keywords": matched_kws,
                            "excerpt": line.strip()[:120],
                        }
                    )
                    for kw in matched_kws[:1]:
                        idx = lower_line.find(kw)
                        if idx >= 0:
                            kw_val = line[idx:idx + len(kw)]
                            bbox = _resolve_pdf_bbox(pdf_doc, page_idx, kw_val, p_detail)
                            entities.append(
                                DetectedEntity(
                                    category="CONFIDENTIAL_KEYWORD",
                                    original_value=kw_val,
                                    masked_value="[CONFIDENTIAL_TERM]",
                                    confidence_score=0.90,
                                    page_number=page_idx,
                                    start_offset=idx,
                                    end_offset=idx + len(kw),
                                    line_number=line_idx,
                                    context_snippet=line.strip()[:120],
                                    detection_source="keyword",
                                    bbox=bbox,
                                )
                            )

            # 5. User-configurable custom patterns
            if custom_patterns:
                for item in custom_patterns:
                    pat_str = (item.get("pattern") or "").strip()
                    if not pat_str:
                        continue
                    is_regex = bool(item.get("is_regex", False))
                    cat_name = (item.get("category") or "CUSTOM_PATTERN").upper()[:40]
                    try:
                        compiled = re.compile(pat_str if is_regex else re.escape(pat_str), re.IGNORECASE)
                    except re.error:
                        continue
                    for match in compiled.finditer(page_text):
                        val = match.group(0).strip()
                        if not val:
                            continue
                        line_num, snippet = _line_and_snippet(page_text, match.start(), match.end())
                        bbox = _resolve_pdf_bbox(pdf_doc, page_idx, val, p_detail)
                        entities.append(
                            DetectedEntity(
                                category=cat_name,
                                original_value=val,
                                masked_value=mask_sensitive_value(val, cat_name),
                                confidence_score=0.95 if not is_regex else 0.88,
                                page_number=page_idx,
                                start_offset=match.start(),
                                end_offset=match.end(),
                                line_number=line_num,
                                context_snippet=snippet,
                                detection_source="custom_rule",
                                bbox=bbox,
                            )
                        )
    finally:
        if pdf_doc is not None:
            pdf_doc.close()

    return entities, confidential_sections, " + ".join(engines_used)
