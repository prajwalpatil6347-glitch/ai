import os
import shutil
from dataclasses import dataclass
from typing import List, Tuple

import cv2
import fitz  # PyMuPDF
import numpy as np
from docx import Document as DocxDocument
from PIL import Image

from app.config import get_settings

try:
    import pytesseract
except ImportError:
    pytesseract = None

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


def ocr_image_bytes(image_bytes: bytes) -> Tuple[str, str]:
    """Run OCR on image bytes using Tesseract if available, else RapidOCR fallback."""
    np_arr = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Unable to decode image for OCR.")

    # Preprocess with OpenCV for cleaner OCR
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # Upscale small images slightly for better OCR accuracy
    h, w = gray.shape
    if max(h, w) < 1000:
        gray = cv2.resize(gray, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    denoised = cv2.fastNlMeansDenoising(gray, None, h=10, templateWindowSize=7, searchWindowSize=21)

    if _tesseract_available():
        pil_img = Image.fromarray(denoised)
        text = pytesseract.image_to_string(pil_img)
        return text.strip(), "Tesseract OCR"

    settings = get_settings()
    if settings.ENABLE_OCR_FALLBACK:
        ocr = _get_rapid_ocr()
        if ocr is not None:
            result, _ = ocr(img)
            if result:
                lines = [item[1] for item in result if len(item) >= 2 and item[1]]
                return "\n".join(lines).strip(), "RapidOCR (ONNX Fallback)"
            return "", "RapidOCR (ONNX Fallback)"

    return "", "OCR Unavailable (Install Tesseract OCR)"


@dataclass
class ExtractedDocument:
    full_text: str
    pages: List[str]
    page_count: int
    extraction_method: str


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
        return ExtractedDocument(
            full_text=text,
            pages=pages,
            page_count=len(pages),
            extraction_method="Direct UTF-8 Text",
        )

    if ftype == "pdf":
        pages: List[str] = []
        used_ocr = False
        with fitz.open(file_path) as pdf:
            for page in pdf:
                page_text = (page.get_text("text") or "").strip()
                if len(page_text) < 15:
                    # Scanned / image-only PDF page fallback to OCR
                    pix = page.get_pixmap(dpi=200)
                    ocr_text, _ = ocr_image_bytes(pix.tobytes("png"))
                    if ocr_text:
                        page_text = ocr_text
                        used_ocr = True
                pages.append(page_text)
        full_text = "\n\n".join(pages)
        method = "PyMuPDF + OCR" if used_ocr else "PyMuPDF Text Extraction"
        return ExtractedDocument(
            full_text=full_text,
            pages=pages,
            page_count=max(len(pages), 1),
            extraction_method=method,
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
        )

    if ftype in {"png", "jpg", "jpeg", "tiff", "bmp", "webp"}:
        with open(file_path, "rb") as f:
            img_bytes = f.read()
        text, method = ocr_image_bytes(img_bytes)
        return ExtractedDocument(
            full_text=text,
            pages=[text],
            page_count=1,
            extraction_method=method,
        )

    raise ValueError(f"Unsupported file type for extraction: {file_type}")
