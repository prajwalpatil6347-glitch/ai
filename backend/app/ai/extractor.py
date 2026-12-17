import os
import shutil
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import cv2
import fitz  # PyMuPDF
import numpy as np
from docx import Document as DocxDocument
from PIL import Image

from app.config import get_settings

try:
    import pytesseract
    from pytesseract import Output as TesseractOutput
except ImportError:
    pytesseract = None
    TesseractOutput = None

try:
    from rapidocr_onnxruntime import RapidOCR
except ImportError:
    RapidOCR = None

_rapid_ocr_instance = None


def _get_rapid_ocr():
    global _rapid_ocr_instance
    if _rapid_ocr_instance is None and RapidOCR is not None:
        _rapid_ocr_instance = RapidOCR()
    return _rapid_ocr_instance


def _tesseract_available() -> bool:
    if pytesseract is None:
        return False
    settings = get_settings()
    if settings.TESSERACT_CMD and os.path.exists(settings.TESSERACT_CMD):
        pytesseract.pytesseract.tesseract_cmd = settings.TESSERACT_CMD
        return True
    if shutil.which("tesseract"):
        return True
    default_win = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if os.path.exists(default_win):
        pytesseract.pytesseract.tesseract_cmd = default_win
        return True
    return False


def _preprocess_for_ocr(img: np.ndarray) -> Tuple[np.ndarray, float]:
    """Preprocess BGR image in memory (no temp files) and return (denoised_gray, scale_factor)."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    scale = 1.0
    if max(h, w) < 1100:
        scale = 1.5
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    denoised = cv2.fastNlMeansDenoising(gray, None, h=10, templateWindowSize=7, searchWindowSize=21)
    return denoised, scale


def ocr_image_with_boxes(
    image_bytes: bytes,
    target_width: Optional[float] = None,
    target_height: Optional[float] = None,
) -> Tuple[str, str, List[Dict[str, Any]]]:
    """
    Run in-memory OCR on image bytes using Tesseract (or RapidOCR fallback).
    Returns (full_text, engine_name, ocr_blocks) where each block has:
      {"text": str, "bbox": [x0, y0, x1, y1], "confidence": float}
    mapped into target_width x target_height coordinates (PDF points when provided).
    """
    np_arr = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Unable to decode image for OCR.")

    orig_h, orig_w = img.shape[:2]
    map_x = (target_width / orig_w) if target_width else 1.0
    map_y = (target_height / orig_h) if target_height else 1.0

    denoised, up_scale = _preprocess_for_ocr(img)

    if _tesseract_available() and TesseractOutput is not None:
        pil_img = Image.fromarray(denoised)
        data = pytesseract.image_to_data(pil_img, output_type=TesseractOutput.DICT)
        blocks: List[Dict[str, Any]] = []
        lines_map: Dict[Tuple[int, int, int], List[str]] = {}

        n = len(data.get("text", []))
        for i in range(n):
            word = (data["text"][i] or "").strip()
            if not word:
                continue
            try:
                conf_raw = float(data["conf"][i])
            except (ValueError, TypeError):
                conf_raw = -1.0
            conf = round(max(0.0, min(1.0, conf_raw / 100.0)), 2) if conf_raw >= 0 else 0.70

            x0 = (data["left"][i] / up_scale) * map_x
            y0 = (data["top"][i] / up_scale) * map_y
            x1 = ((data["left"][i] + data["width"][i]) / up_scale) * map_x
            y1 = ((data["top"][i] + data["height"][i]) / up_scale) * map_y
            blocks.append({"text": word, "bbox": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)], "confidence": conf})

            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines_map.setdefault(key, []).append(word)

        full_text = "\n".join(" ".join(words) for words in lines_map.values()).strip()
        if not full_text:
            full_text = pytesseract.image_to_string(pil_img).strip()
        return full_text, "Tesseract OCR", blocks

    settings = get_settings()
    if settings.ENABLE_OCR_FALLBACK:
        ocr = _get_rapid_ocr()
        if ocr is not None:
            result, _ = ocr(img)
            blocks = []
            lines: List[str] = []
            if result:
                for item in result:
                    if len(item) < 2 or not item[1]:
                        continue
                    quad = item[0]
                    text_val = str(item[1]).strip()
                    score = round(float(item[2]), 2) if len(item) >= 3 and item[2] is not None else 0.80
                    xs = [pt[0] for pt in quad]
                    ys = [pt[1] for pt in quad]
                    bbox = [
                        round(min(xs) * map_x, 2),
                        round(min(ys) * map_y, 2),
                        round(max(xs) * map_x, 2),
                        round(max(ys) * map_y, 2),
                    ]
                    blocks.append({"text": text_val, "bbox": bbox, "confidence": score})
                    lines.append(text_val)
            return "\n".join(lines).strip(), "RapidOCR (ONNX Fallback)", blocks

    return "", "OCR Unavailable (Install Tesseract OCR)", []


def ocr_image_bytes(image_bytes: bytes) -> Tuple[str, str]:
    """Run OCR on image bytes using Tesseract if available, else RapidOCR fallback."""
    text, method, _ = ocr_image_with_boxes(image_bytes)
    return text, method


def _detect_signature_image_boxes(page: fitz.Page, page_text: str) -> List[List[float]]:
    """
    Detect potential signature images embedded on a PDF page.
    Looks for smaller non-full-page images whose size/aspect ratio or proximity to
    signature keywords indicates a handwritten/scanned signature stamp.
    """
    sig_boxes: List[List[float]] = []
    page_area = max(page.rect.width * page.rect.height, 1.0)
    has_sig_keyword = any(
        kw in page_text.lower()
        for kw in ("signature", "signed by", "signatory", "applicant sign", "authorized sign")
    )

    try:
        img_infos = page.get_image_info(xrefs=True)
    except Exception:
        return sig_boxes

    for info in img_infos:
        bbox = info.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        x0, y0, x1, y1 = bbox
        w = max(x1 - x0, 1.0)
        h = max(y1 - y0, 1.0)
        area_ratio = (w * h) / page_area

        # Skip full-page scans and tiny 1px artifacts
        if area_ratio > 0.35 or w < 35 or h < 12:
            continue

        aspect = w / h
        in_lower_region = y0 >= page.rect.height * 0.45
        if (1.4 <= aspect <= 8.0 and area_ratio <= 0.12) and (has_sig_keyword or in_lower_region):
            sig_boxes.append([round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)])

    return sig_boxes


@dataclass
class PageExtraction:
    page_number: int
    text: str
    is_scanned: bool = False
    ocr_engine: str = "PyMuPDF"
    ocr_blocks: List[Dict[str, Any]] = field(default_factory=list)
    signature_boxes: List[List[float]] = field(default_factory=list)
    page_width: float = 595.0
    page_height: float = 842.0
    rotation: int = 0
    error: Optional[str] = None


@dataclass
class ExtractedDocument:
    full_text: str
    pages: List[str]
    page_count: int
    extraction_method: str
    page_details: List[PageExtraction] = field(default_factory=list)
    failed_pages: List[int] = field(default_factory=list)


def extract_text_from_file(file_path: str, file_type: str) -> ExtractedDocument:
    ftype = file_type.lower().lstrip(".")

    if ftype == "txt":
        with open(file_path, "rb") as f:
            raw = f.read()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1", errors="replace")
        pages = text.split("\f") if "\f" in text else [text]
        details = [
            PageExtraction(page_number=idx, text=p, is_scanned=False, ocr_engine="Direct UTF-8 Text")
            for idx, p in enumerate(pages, start=1)
        ]
        return ExtractedDocument(
            full_text=text,
            pages=pages,
            page_count=len(pages),
            extraction_method="Direct UTF-8 Text",
            page_details=details,
        )

    if ftype == "pdf":
        pages: List[str] = []
        page_details: List[PageExtraction] = []
        failed_pages: List[int] = []
        used_ocr = False
        ocr_engines_seen: List[str] = []

        with fitz.open(file_path) as pdf:
            for page_idx, page in enumerate(pdf, start=1):
                try:
                    raw_text = (page.get_text("text") or "").strip()
                    is_scanned = False
                    ocr_blocks: List[Dict[str, Any]] = []
                    page_engine = "PyMuPDF"
                    page_text = raw_text

                    if len(raw_text) < 15:
                        # Scanned / image-only page: render in visual space (handles rotated pages!) & run OCR
                        is_scanned = True
                        pix = page.get_pixmap(dpi=200)
                        ocr_text, ocr_eng, ocr_blocks = ocr_image_with_boxes(
                            pix.tobytes("png"),
                            target_width=page.rect.width,
                            target_height=page.rect.height,
                        )
                        page_engine = ocr_eng
                        if ocr_eng not in ocr_engines_seen:
                            ocr_engines_seen.append(ocr_eng)
                        if ocr_text:
                            page_text = ocr_text
                            used_ocr = True
                        elif not ocr_text and len(page.get_images()) > 0 and "Unavailable" in ocr_eng:
                            failed_pages.append(page_idx)

                    sig_boxes = [] if is_scanned else _detect_signature_image_boxes(page, page_text)

                    pages.append(page_text)
                    page_details.append(
                        PageExtraction(
                            page_number=page_idx,
                            text=page_text,
                            is_scanned=is_scanned,
                            ocr_engine=page_engine,
                            ocr_blocks=ocr_blocks,
                            signature_boxes=sig_boxes,
                            page_width=round(page.rect.width, 2),
                            page_height=round(page.rect.height, 2),
                            rotation=int(page.rotation or 0),
                        )
                    )
                except Exception as exc:
                    failed_pages.append(page_idx)
                    pages.append("")
                    page_details.append(
                        PageExtraction(
                            page_number=page_idx,
                            text="",
                            is_scanned=False,
                            ocr_engine="Error",
                            error=str(exc),
                        )
                    )

        full_text = "\n\n".join(pages)
        if used_ocr:
            ocr_label = ", ".join(ocr_engines_seen) if ocr_engines_seen else "OCR"
            method = f"PyMuPDF + {ocr_label}"
        else:
            method = "PyMuPDF Text Extraction"

        return ExtractedDocument(
            full_text=full_text,
            pages=pages,
            page_count=max(len(pages), 1),
            extraction_method=method,
            page_details=page_details,
            failed_pages=failed_pages,
        )

    if ftype == "docx":
        doc = DocxDocument(file_path)
        chunks: List[str] = []
        for para in doc.paragraphs:
            if para.text.strip():
                chunks.append(para.text)
        for table in doc.tables:
            for row in table.rows:
                row_cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_cells:
                    chunks.append(" | ".join(row_cells))
        for section in doc.sections:
            for hdr_para in section.header.paragraphs:
                if hdr_para.text.strip():
                    chunks.append(hdr_para.text)
            for ftr_para in section.footer.paragraphs:
                if ftr_para.text.strip():
                    chunks.append(ftr_para.text)
        full_text = "\n".join(chunks)
        return ExtractedDocument(
            full_text=full_text,
            pages=[full_text],
            page_count=1,
            extraction_method="python-docx Parser",
            page_details=[PageExtraction(page_number=1, text=full_text, ocr_engine="python-docx")],
        )

    if ftype in {"png", "jpg", "jpeg", "tiff", "bmp", "webp"}:
        with open(file_path, "rb") as f:
            img_bytes = f.read()
        text, method, blocks = ocr_image_with_boxes(img_bytes)
        return ExtractedDocument(
            full_text=text,
            pages=[text],
            page_count=1,
            extraction_method=method,
            page_details=[
                PageExtraction(
                    page_number=1,
                    text=text,
                    is_scanned=True,
                    ocr_engine=method,
                    ocr_blocks=blocks,
                )
            ],
        )

    raise ValueError(f"Unsupported file type for extraction: {file_type}")
