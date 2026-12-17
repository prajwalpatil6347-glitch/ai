import os
import re
from typing import Any, Dict, List, Optional, Tuple

import cv2
import fitz  # PyMuPDF
import numpy as np
from docx import Document as DocxDocument

from app.ai.detector import mask_sensitive_value
from app.ai.extractor import extract_text_from_file, ocr_image_with_boxes

try:
    from rapidocr_onnxruntime import RapidOCR
except ImportError:
    RapidOCR = None


def _replace_terms_in_text(text: str, terms: List[str], replacement: str) -> Tuple[str, int]:
    total_hits = 0
    unique_terms = sorted({t for t in terms if t and t.strip()}, key=len, reverse=True)
    updated = text
    for term in unique_terms:
        pattern = re.compile(re.escape(term))
        updated, count = pattern.subn(replacement, updated)
        total_hits += count
    return updated, total_hits


def _redact_paragraph_preserve_format(paragraph, terms: List[str], replacement: str) -> int:
    full_text = paragraph.text
    if not full_text:
        return 0

    unique_terms = sorted({t for t in terms if t and t.strip()}, key=len, reverse=True)
    hits = 0

    for run in paragraph.runs:
        if run.text:
            new_run_text, count = _replace_terms_in_text(run.text, unique_terms, replacement)
            if count > 0:
                run.text = new_run_text
                hits += count

    remaining_text = paragraph.text
    needs_cross_run = any(term in remaining_text for term in unique_terms)
    if needs_cross_run and paragraph.runs:
        new_full, extra_hits = _replace_terms_in_text(remaining_text, unique_terms, replacement)
        if extra_hits > 0:
            hits += extra_hits
            paragraph.runs[0].text = new_full
            for r in paragraph.runs[1:]:
                r.text = ""

    return hits


def _redact_image_to_pdf(image_path: str, terms: List[str], output_pdf_path: str) -> int:
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError("Unable to load image for redaction.")

    norm_terms = [re.sub(r"\s+", "", t).lower() for t in terms if t and t.strip()]
    hits = 0

    ok_enc, raw_buf = cv2.imencode(".png", img)
    if ok_enc:
        _, _, blocks = ocr_image_with_boxes(raw_buf.tobytes())
        for blk in blocks:
            btxt = re.sub(r"\s+", "", blk.get("text", "")).lower()
            if any(term in btxt for term in norm_terms):
                x0, y0, x1, y1 = [int(round(v)) for v in blk["bbox"]]
                cv2.rectangle(img, (max(0, x0 - 2), max(0, y0 - 2)), (x1 + 2, y1 + 2), (0, 0, 0), thickness=-1)
                hits += 1

    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("Failed to encode redacted image.")

    pdf = fitz.open()
    h, w = img.shape[:2]
    page = pdf.new_page(width=w, height=h)
    page.insert_image(fitz.Rect(0, 0, w, h), stream=buf.tobytes())
    pdf.set_metadata({})
    try:
        pdf.del_xml_metadata()
    except Exception:
        pass
    pdf.save(output_pdf_path, garbage=4, deflate=True)
    pdf.close()
    return hits


def _create_clean_pdf_from_text(text: str, output_pdf_path: str) -> None:
    pdf = fitz.open()
    page_w, page_h = 595, 842
    margin = 48
    max_width = page_w - 2 * margin
    line_height = 14
    y = margin

    page = pdf.new_page(width=page_w, height=page_h)
    for raw_line in text.splitlines() or [""]:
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
    try:
        pdf.del_xml_metadata()
    except Exception:
        pass
    pdf.save(output_pdf_path, garbage=4, deflate=True)
    pdf.close()


def _find_matching_ocr_rects(
    terms: List[str],
    ocr_blocks: List[Dict[str, Any]],
    page_rect: fitz.Rect,
) -> List[fitz.Rect]:
    """
    Match target terms (including multi-token terms like Aadhaar '1234 5678 9012')
    against OCR blocks and return padded fitz.Rect regions in visual page space.
    """
    rects: List[fitz.Rect] = []
    if not ocr_blocks:
        return rects

    norm_terms = [re.sub(r"\s+", "", t).lower() for t in terms if t and not t.startswith("__SIGNATURE_BOX_")]
    n = len(ocr_blocks)

    for term_norm in norm_terms:
        if len(term_norm) < 2:
            continue
        # Single-block match
        for blk in ocr_blocks:
            btxt = re.sub(r"\s+", "", blk.get("text", "")).lower()
            if term_norm in btxt:
                x0, y0, x1, y1 = blk["bbox"]
                r = fitz.Rect(x0 - 2, y0 - 2, x1 + 2, y1 + 2) & page_rect
                if not r.is_empty:
                    rects.append(r)

        # Multi-block sliding window match
        for i in range(n):
            combined = ""
            boxes = []
            for j in range(i, min(i + 6, n)):
                combined += re.sub(r"\s+", "", ocr_blocks[j].get("text", "")).lower()
                boxes.append(ocr_blocks[j]["bbox"])
                if term_norm in combined:
                    r = fitz.Rect(
                        min(b[0] for b in boxes) - 2,
                        min(b[1] for b in boxes) - 2,
                        max(b[2] for b in boxes) + 2,
                        max(b[3] for b in boxes) + 2,
                    ) & page_rect
                    if not r.is_empty:
                        rects.append(r)
                    break
                if len(combined) > len(term_norm) + 12:
                    break
    return rects


def apply_permanent_redaction(
    source_path: str,
    source_type: str,
    terms: List[str],
    output_path: str,
    target_format: str = "pdf",
    replacement_text: str = "[REDACTED]",
    replacement_style: str = "redacted_text",
    entity_targets: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[int, bool, Dict[str, Any]]:
    """
    Permanently remove sensitive terms and signature regions from a document.
    Uses PyMuPDF redact annotations + apply_redactions(PDF_REDACT_IMAGE_PIXELS) for both
    text-based and scanned PDFs, sanitizes PDF/XMP metadata, and performs a full
    verification pass.
    Returns (redacted_count, verified_unrecoverable, verification_report).
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    stype = source_type.lower().lstrip(".")
    tformat = target_format.lower().lstrip(".")
    unique_terms = sorted(
        {t.strip() for t in terms if t and t.strip() and not t.startswith("__SIGNATURE_BOX_")},
        key=len,
        reverse=True,
    )
    signature_targets = [
        et for et in (entity_targets or [])
        if et.get("category") == "SIGNATURE_IMAGE" and et.get("bbox")
    ]

    annot_text = "" if replacement_style == "black_box" else replacement_text
    hits = 0
    pages_processed = 1
    scanned_pages_set = set()
    unscanned_or_failed_pages: List[int] = []

    if stype == "pdf" and tformat == "pdf":
        with fitz.open(source_path) as pdf:
            pages_processed = len(pdf)
            for page_idx, page in enumerate(pdf, start=1):
                page_hits = 0
                raw_text = (page.get_text("text") or "").strip()
                is_scanned_page = len(raw_text) < 15

                if not is_scanned_page:
                    # Text-based PDF page: search exact rects (handles rotated pages & tables)
                    for term in unique_terms:
                        rects = page.search_for(term)
                        for rect in rects:
                            # For short terms (<= 5 chars), prevent case-insensitive partial word hits (e.g. 'pan' in 'Company')
                            if len(term) <= 5:
                                box_txt = (page.get_textbox(rect) or "").strip()
                                if box_txt and box_txt.lower() != term.lower():
                                    continue
                                if term.isupper() and box_txt and box_txt != term:
                                    continue
                            page.add_redact_annot(
                                rect,
                                text=annot_text,
                                fill=(0, 0, 0),
                                text_color=(1, 1, 1),
                                fontsize=8,
                            )
                            page_hits += 1

                    # Fallback explicit bounding boxes from scan if search_for missed whitespace variants
                    if entity_targets:
                        for et in entity_targets:
                            if et.get("page_number") == page_idx and et.get("bbox"):
                                bx = et["bbox"]
                                r = fitz.Rect(bx[0], bx[1], bx[2], bx[3]) & page.rect
                                if not r.is_empty:
                                    page.add_redact_annot(
                                        r,
                                        text=annot_text,
                                        fill=(0, 0, 0),
                                        text_color=(1, 1, 1),
                                        fontsize=8,
                                    )
                                    page_hits += 1
                else:
                    # Scanned / Image-based PDF page: use OCR bounding boxes + explicit bboxes
                    scanned_pages_set.add(page_idx)
                    pix = page.get_pixmap(dpi=200)
                    ocr_text, ocr_eng, ocr_blocks = ocr_image_with_boxes(
                        pix.tobytes("png"),
                        target_width=page.rect.width,
                        target_height=page.rect.height,
                    )
                    if "Unavailable" in ocr_eng and len(page.get_images()) > 0:
                        unscanned_or_failed_pages.append(page_idx)

                    matched_rects = _find_matching_ocr_rects(unique_terms, ocr_blocks, page.rect)
                    for r in matched_rects:
                        page.add_redact_annot(
                            r,
                            text=annot_text,
                            fill=(0, 0, 0),
                            text_color=(1, 1, 1),
                            fontsize=8,
                        )
                        page_hits += 1

                    if entity_targets:
                        for et in entity_targets:
                            if et.get("page_number") == page_idx and et.get("bbox"):
                                bx = et["bbox"]
                                r = fitz.Rect(bx[0] - 2, bx[1] - 2, bx[2] + 2, bx[3] + 2) & page.rect
                                if not r.is_empty:
                                    page.add_redact_annot(
                                        r,
                                        text=annot_text,
                                        fill=(0, 0, 0),
                                        text_color=(1, 1, 1),
                                        fontsize=8,
                                    )
                                    page_hits += 1

                # Apply signature image redaction rects on this page
                for sig in signature_targets:
                    if sig.get("page_number") == page_idx:
                        bx = sig["bbox"]
                        r = fitz.Rect(bx[0], bx[1], bx[2], bx[3]) & page.rect
                        if not r.is_empty:
                            page.add_redact_annot(r, text="", fill=(0, 0, 0))
                            page_hits += 1

                if page_hits > 0:
                    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
                    hits += page_hits

            # Sanitize PDF and XMP metadata completely
            pdf.set_metadata({})
            try:
                pdf.del_xml_metadata()
            except Exception:
                pass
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
        doc.core_properties.author = "Redacted"
        doc.core_properties.last_modified_by = "Redacted"
        doc.save(output_path)

    elif stype in {"png", "jpg", "jpeg", "tiff", "bmp", "webp"} and tformat == "pdf":
        hits = _redact_image_to_pdf(source_path, unique_terms, output_path)
        scanned_pages_set.add(1)

    else:
        extracted = extract_text_from_file(source_path, stype)
        pages_processed = extracted.page_count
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

    verified, report = verify_redaction_comprehensive(
        file_path=output_path,
        file_type=tformat,
        redacted_terms=unique_terms,
        scanned_pages=sorted(scanned_pages_set),
        unscanned_or_failed_pages=unscanned_or_failed_pages,
        pages_processed=pages_processed,
    )
    return hits, verified, report


def verify_redaction_comprehensive(
    file_path: str,
    file_type: str,
    redacted_terms: List[str],
    scanned_pages: Optional[List[int]] = None,
    unscanned_or_failed_pages: Optional[List[int]] = None,
    pages_processed: int = 1,
) -> Tuple[bool, Dict[str, Any]]:
    """
    Thoroughly verify that redacted terms cannot be recovered via:
      1. PDF/DOCX/TXT text extraction on every page
      2. PDF metadata & XMP inspection
      3. OCR re-scan on scanned PDF pages
    Never exposes raw sensitive strings in the returned report.
    """
    failed_pages = list(unscanned_or_failed_pages or [])
    leaked_findings: List[Dict[str, Any]] = []
    metadata_clean = True
    scanned_set = set(scanned_pages or [])

    if not redacted_terms and not failed_pages:
        return True, {
            "verification_status": "PASSED",
            "pages_processed": pages_processed,
            "unscanned_or_failed_pages": [],
            "leaked_terms_count": 0,
            "leaked_details": [],
            "metadata_clean": True,
        }

    try:
        if file_type.lower() == "pdf":
            with fitz.open(file_path) as pdf:
                pages_processed = len(pdf)
                # 1. Check PDF & XMP metadata
                meta_blob = " ".join(str(v) for v in (pdf.metadata or {}).values() if v).lower()
                try:
                    xmp_blob = (pdf.get_xml_metadata() or "").lower()
                except Exception:
                    xmp_blob = ""
                combined_meta = f"{meta_blob} {xmp_blob}"
                for term in redacted_terms:
                    if len(term) >= 4 and term.lower() in combined_meta:
                        metadata_clean = False
                        leaked_findings.append(
                            {"page": 0, "location": "metadata", "masked_term": mask_sensitive_value(term, "OTHER")}
                        )

                # 2. Check every page (text extraction + OCR on scanned pages)
                for page_idx, page in enumerate(pdf, start=1):
                    page_text = (page.get_text("text") or "").lower()
                    for term in redacted_terms:
                        if term.lower() in page_text:
                            leaked_findings.append(
                                {"page": page_idx, "location": "pdf_text", "masked_term": mask_sensitive_value(term, "OTHER")}
                            )

                    if page_idx in scanned_set or (len(page_text.strip()) < 15 and len(page.get_images()) > 0):
                        pix = page.get_pixmap(dpi=200)
                        ocr_out, ocr_eng, _ = ocr_image_with_boxes(pix.tobytes("png"))
                        if "Unavailable" in ocr_eng:
                            if page_idx not in failed_pages:
                                failed_pages.append(page_idx)
                        else:
                            ocr_lower = re.sub(r"\s+", " ", ocr_out).lower()
                            ocr_nospace = re.sub(r"\s+", "", ocr_out).lower()
                            for term in redacted_terms:
                                t_low = term.lower()
                                t_nospace = re.sub(r"\s+", "", term).lower()
                                if (len(t_nospace) >= 5 and t_nospace in ocr_nospace) or (t_low in ocr_lower):
                                    leaked_findings.append(
                                        {
                                            "page": page_idx,
                                            "location": "scanned_ocr",
                                            "masked_term": mask_sensitive_value(term, "OTHER"),
                                        }
                                    )
        else:
            extracted = extract_text_from_file(file_path, file_type)
            pages_processed = extracted.page_count
            content_lower = extracted.full_text.lower()
            for term in redacted_terms:
                if term.lower() in content_lower:
                    leaked_findings.append(
                        {"page": 1, "location": "document_text", "masked_term": mask_sensitive_value(term, "OTHER")}
                    )

        passed = (len(leaked_findings) == 0) and (len(failed_pages) == 0) and metadata_clean
        return passed, {
            "verification_status": "PASSED" if passed else "WARNING_INCOMPLETE",
            "pages_processed": pages_processed,
            "unscanned_or_failed_pages": sorted(set(failed_pages)),
            "leaked_terms_count": len(leaked_findings),
            "leaked_details": leaked_findings[:20],
            "metadata_clean": metadata_clean,
        }
    except Exception as exc:
        return False, {
            "verification_status": "WARNING_INCOMPLETE",
            "pages_processed": pages_processed,
            "unscanned_or_failed_pages": sorted(set(failed_pages)),
            "leaked_terms_count": -1,
            "leaked_details": [{"error": str(exc)}],
            "metadata_clean": False,
        }


def verify_redaction_unrecoverable(file_path: str, file_type: str, redacted_terms: List[str]) -> bool:
    """Backwards-compatible boolean wrapper around verify_redaction_comprehensive."""
    passed, _ = verify_redaction_comprehensive(file_path, file_type, redacted_terms)
    return passed
