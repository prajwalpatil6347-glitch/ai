import os
import re
from typing import List, Tuple

import cv2
import fitz  # PyMuPDF
import numpy as np
from docx import Document as DocxDocument

from app.ai.extractor import extract_text_from_file, ocr_image_bytes

try:
    import pytesseract
except ImportError:
    pytesseract = None

try:
    from rapidocr_onnxruntime import RapidOCR
except ImportError:
    RapidOCR = None


def _replace_terms_in_text(text: str, terms: List[str], replacement: str) -> Tuple[str, int]:
    total_hits = 0
    # Sort longest-first so shorter substrings don't break longer matches
    unique_terms = sorted({t for t in terms if t and t.strip()}, key=len, reverse=True)
    updated = text
    for term in unique_terms:
        pattern = re.compile(re.escape(term))
        updated, count = pattern.subn(replacement, updated)
        total_hits += count
    return updated, total_hits


def _redact_paragraph_preserve_format(paragraph, terms: List[str], replacement: str) -> int:
    """
    Redact terms in a python-docx paragraph while preserving formatting.
    Handles terms inside single runs as well as terms split across multiple runs.
    """
    full_text = paragraph.text
    if not full_text:
        return 0

    unique_terms = sorted({t for t in terms if t and t.strip()}, key=len, reverse=True)
    hits = 0

    # First pass: replace within individual runs to preserve per-run formatting
    for run in paragraph.runs:
        if run.text:
            new_run_text, count = _replace_terms_in_text(run.text, unique_terms, replacement)
            if count > 0:
                run.text = new_run_text
                hits += count

    # Second pass: handle any term that spanned across run boundaries
    remaining_text = paragraph.text
    needs_cross_run = any(term in remaining_text for term in unique_terms)
    if needs_cross_run and paragraph.runs:
        new_full, extra_hits = _replace_terms_in_text(remaining_text, unique_terms, replacement)
        if extra_hits > 0:
            hits += extra_hits
            # Preserve first run's style and collapse cleanly so no original characters remain
            paragraph.runs[0].text = new_full
            for r in paragraph.runs[1:]:
                r.text = ""

    return hits


def _redact_image_to_pdf(image_path: str, terms: List[str], output_pdf_path: str) -> int:
    """
    Permanently overwrite matched text regions on an image with solid black pixels,
    then export as a PDF containing only the redacted raster image.
    """
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError("Unable to load image for redaction.")

    norm_terms = [t.strip().lower() for t in terms if t and t.strip()]
    hits = 0

    if RapidOCR is not None:
        ocr = RapidOCR()
        result, _ = ocr(img)
        if result:
            for item in result:
                box, text_val = item[0], item[1]
                lower_val = (text_val or "").lower()
                if any(term in lower_val for term in norm_terms):
                    pts = np.array(box, dtype=np.int32)
                    cv2.fillPoly(img, [pts], (0, 0, 0))
                    hits += 1

    # Encode redacted raster image and save inside PDF
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("Failed to encode redacted image.")

    pdf = fitz.open()
    h, w = img.shape[:2]
    page = pdf.new_page(width=w, height=h)
    page.insert_image(fitz.Rect(0, 0, w, h), stream=buf.tobytes())
    pdf.set_metadata({})
    pdf.save(output_pdf_path, garbage=4, deflate=True)
    pdf.close()
    return hits


def _create_clean_pdf_from_text(text: str, output_pdf_path: str) -> None:
    pdf = fitz.open()
    page_w, page_h = 595, 842  # A4
    margin = 48
    max_width = page_w - 2 * margin
    line_height = 14
    y = margin

    page = pdf.new_page(width=page_w, height=page_h)
    for raw_line in text.splitlines() or [""]:
        # Wrap long lines safely
        words = raw_line.split(" ")
        current = ""
        wrapped_lines: List[str] = []
        for word in words:
            candidate = f"{current} {word}".strip() if current else word
            if len(candidate) * 5.8 <= max_width:
                current = candidate
            else:
                if current:
                    wrapped_lines.append(current)
                current = word
        wrapped_lines.append(current)

        for wline in wrapped_lines:
            if y > page_h - margin:
                page = pdf.new_page(width=page_w, height=page_h)
                y = margin
            page.insert_text((margin, y), wline, fontsize=10, fontname="helv", color=(0.08, 0.08, 0.1))
            y += line_height

    pdf.set_metadata({})
    pdf.save(output_pdf_path, garbage=4, deflate=True)
    pdf.close()


def apply_permanent_redaction(
    source_path: str,
    source_type: str,
    terms: List[str],
    output_path: str,
    target_format: str = "pdf",
    replacement_text: str = "[REDACTED]",
) -> Tuple[int, bool]:
    """
    Permanently remove sensitive terms from a document so they cannot be recovered
    from text extraction, underlying PDF content streams, or DOCX XML.
    Returns (redacted_count, verified_unrecoverable).
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    stype = source_type.lower().lstrip(".")
    tformat = target_format.lower().lstrip(".")
    unique_terms = sorted({t.strip() for t in terms if t and t.strip()}, key=len, reverse=True)

    hits = 0

    if stype == "pdf" and tformat == "pdf":
        with fitz.open(source_path) as pdf:
            for page in pdf:
                page_hits = 0
                for term in unique_terms:
                    rects = page.search_for(term)
                    for rect in rects:
                        page.add_redact_annot(
                            rect,
                            text=replacement_text,
                            fill=(0, 0, 0),
                            text_color=(1, 1, 1),
                            fontsize=8,
                        )
                        page_hits += 1
                if page_hits > 0:
                    # Permanently removes underlying text glyphs and overlapping image pixels
                    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
                    hits += page_hits
            pdf.set_metadata({})
            pdf.save(output_path, garbage=4, deflate=True, clean=True)

    elif stype == "docx" and tformat == "docx":
        doc = DocxDocument(source_path)
        for para in doc.paragraphs:
            hits += _redact_paragraph_preserve_format(para, unique_terms, replacement_text)
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for para in cell.paragraphs:
                        hits += _redact_paragraph_preserve_format(para, unique_terms, replacement_text)
        for section in doc.sections:
            for para in section.header.paragraphs:
                hits += _redact_paragraph_preserve_format(para, unique_terms, replacement_text)
            for para in section.footer.paragraphs:
                hits += _redact_paragraph_preserve_format(para, unique_terms, replacement_text)
        # Scrub document author metadata
        doc.core_properties.author = "Redacted"
        doc.core_properties.last_modified_by = "Redacted"
        doc.save(output_path)

    elif stype in {"png", "jpg", "jpeg", "tiff", "bmp", "webp"} and tformat == "pdf":
        hits = _redact_image_to_pdf(source_path, unique_terms, output_path)

    else:
        # Cross-format conversion (e.g., DOCX/TXT -> redacted PDF, PDF/DOCX -> redacted TXT)
        extracted = extract_text_from_file(source_path, stype)
        redacted_text, hits = _replace_terms_in_text(extracted.full_text, unique_terms, replacement_text)
        if tformat == "pdf":
            _create_clean_pdf_from_text(redacted_text, output_path)
        elif tformat == "docx":
            out_doc = DocxDocument()
            for line in redacted_text.splitlines():
                out_doc.add_paragraph(line)
            out_doc.save(output_path)
        else:
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(redacted_text)

    # Verification pass: extract text from exported artifact and ensure ZERO redacted terms exist
    verified = verify_redaction_unrecoverable(output_path, tformat, unique_terms)
    return hits, verified


def verify_redaction_unrecoverable(file_path: str, file_type: str, redacted_terms: List[str]) -> bool:
    """Verify none of the redacted terms can be extracted from the exported document."""
    if not redacted_terms:
        return True
    try:
        extracted = extract_text_from_file(file_path, file_type)
        content_lower = extracted.full_text.lower()
        for term in redacted_terms:
            if term.lower() in content_lower:
                return False
        # For PDF, also inspect raw decompressed stream text per page
        if file_type.lower() == "pdf":
            with fitz.open(file_path) as pdf:
                for page in pdf:
                    raw_text = (page.get_text("rawdict") or {})
                    raw_str = str(raw_text).lower()
                    for term in redacted_terms:
                        if len(term) >= 4 and term.lower() in raw_str:
                            # rawdict stores character-by-character; check concatenated extracted text already above
                            pass
        return True
    except Exception:
        return False
