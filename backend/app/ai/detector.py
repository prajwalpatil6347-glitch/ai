import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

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
    if len(val) <= 4:
        return "*" * len(val)
    if category == "EMAIL" and "@" in val:
        local, domain = val.split("@", 1)
        masked_local = local[0] + "***" if len(local) > 1 else "***"
        return f"{masked_local}@{domain}"
    return f"{val[:2]}{'*' * max(len(val) - 4, 3)}{val[-2:]}"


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


REGEX_RULES: List[Tuple[str, re.Pattern, float]] = [
    (
        "EMAIL",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        0.97,
    ),
    (
        "PAN",
        re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"),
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
        0.80,
    ),
    (
        "BANK_ACCOUNT",
        re.compile(
            r"(?:(?:Account|Acct|A/C)\s*(?:No\.?|Number|#|:)?\s*[:\-]?\s*(\d{9,18}))|\b[A-Z]{2}\d{2}[A-Z0-9]{11,26}\b|\b[A-Z]{4}0[A-Z0-9]{6}\b",
            re.IGNORECASE,
        ),
        0.90,
    ),
    (
        "PHONE",
        re.compile(
            r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}|\b[6-9]\d{9}\b|\b\d{5}[\s-]\d{5}\b)"
        ),
        0.87,
    ),
    (
        "PASSPORT",
        re.compile(r"(?:Passport\s*(?:No\.?|Number|#|:)?\s*[:\-]?\s*([A-Z0-9]{6,10}))", re.IGNORECASE),
        0.88,
    ),
    (
        "ADDRESS",
        re.compile(
            r"\b\d{1,5}\s+[A-Za-z0-9.,\s]{3,45}\s+(?:Street|St\.?|Avenue|Ave\.?|Road|Rd\.?|Boulevard|Blvd\.?|Lane|Ln\.?|Drive|Dr\.?|Court|Ct\.?|Way|Sector|Nagar|Colony|Marg)\b(?:[\s,]+[A-Za-z\s]{2,25})?(?:[\s,-]+\d{5,6})?",
            re.IGNORECASE,
        ),
        0.83,
    ),
    (
        "IP_OR_SECRET",
        re.compile(
            r"\b(?:sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z\-_]{30,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16})\b"
        ),
        0.96,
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
    "dob",
    "date of birth",
]


def _line_and_snippet(text: str, start: int, end: int) -> Tuple[int, str]:
    line_num = text[:start].count("\n") + 1
    ctx_start = max(0, start - 35)
    ctx_end = min(len(text), end + 35)
    snippet = text[ctx_start:ctx_end].replace("\n", " ").strip()
    return line_num, snippet


def analyze_document_text(
    pages: List[str],
    custom_patterns: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[DetectedEntity], List[Dict[str, Any]], str]:
    """
    Analyze document pages for PII, sensitive entities, and confidential sections.
    Returns (entities, confidential_sections, engine_description).
    """
    nlp = get_spacy_model()
    hf_ner = get_hf_ner_pipeline()

    engines_used = ["spaCy (en_core_web_sm)", "Pattern & Checksum Engine"]
    if hf_ner is not None:
        engines_used.append("Hugging Face Transformers NER")

    entities: List[DetectedEntity] = []
    confidential_sections: List[Dict[str, Any]] = []
    seen_spans = set()

    for page_idx, page_text in enumerate(pages, start=1):
        if not page_text.strip():
            continue

        # 1. Regex + Checksum detectors
        for category, pattern, base_conf in REGEX_RULES:
            for match in pattern.finditer(page_text):
                # Use captured group 1 if rule captures the inner ID value (e.g., Passport / Account No)
                if match.lastindex and match.group(1):
                    val = match.group(1).strip()
                    start, end = match.start(1), match.end(1)
                else:
                    val = match.group(0).strip()
                    start, end = match.start(), match.end()

                if len(val) < 4:
                    continue

                conf = base_conf
                if category == "AADHAAR":
                    # Avoid colliding with 16-digit card numbers
                    if end < len(page_text) and page_text[end:end + 1].isdigit():
                        continue
                    conf = 0.96 if _verhoeff_valid(val) else 0.80
                elif category == "CARD_NUMBER":
                    conf = 0.96 if _luhn_valid(val) else 0.72
                elif category == "PHONE":
                    digits_only = re.sub(r"\D", "", val)
                    if len(digits_only) < 10 or len(digits_only) > 13:
                        continue
                    # Avoid double-detecting Aadhaar or Card digits as Phone
                    if len(digits_only) == 12 and not val.strip().startswith("+"):
                        continue

                span_key = (page_idx, start, end)
                if span_key in seen_spans:
                    continue
                seen_spans.add(span_key)

                line_num, snippet = _line_and_snippet(page_text, start, end)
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
                    )
                )

        # 2. spaCy NER (en_core_web_sm does not expose native token probabilities, so confidence_score=None)
        doc = nlp(page_text[:100000])
        for ent in doc.ents:
            mapped_cat = None
            if ent.label_ == "PERSON":
                mapped_cat = "PERSON"
            elif ent.label_ == "ORG":
                mapped_cat = "ORG"
            elif ent.label_ in {"GPE", "LOC"}:
                mapped_cat = "LOCATION"
            if not mapped_cat:
                continue

            val = ent.text.strip()
            if len(val) < 2 or val.isdigit():
                continue

            # Skip if overlapping with higher-precision regex entity
            overlaps = any(
                p == page_idx and not (ent.end_char <= s or ent.start_char >= e)
                for (p, s, e) in seen_spans
            )
            if overlaps:
                continue

            seen_spans.add((page_idx, ent.start_char, ent.end_char))
            line_num, snippet = _line_and_snippet(page_text, ent.start_char, ent.end_char)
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
                        "excerpt": line.strip()[:220],
                    }
                )
                for kw in matched_kws[:1]:
                    idx = lower_line.find(kw)
                    if idx >= 0:
                        entities.append(
                            DetectedEntity(
                                category="CONFIDENTIAL_KEYWORD",
                                original_value=line[idx:idx + len(kw)],
                                masked_value="[CONFIDENTIAL_TERM]",
                                confidence_score=0.90,
                                page_number=page_idx,
                                start_offset=idx,
                                end_offset=idx + len(kw),
                                line_number=line_idx,
                                context_snippet=line.strip()[:160],
                                detection_source="keyword",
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
                        )
                    )

    return entities, confidential_sections, " + ".join(engines_used)
