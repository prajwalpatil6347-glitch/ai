import hashlib
import io
import os
import re
import zipfile
from pathlib import Path
from typing import Tuple

from fastapi import HTTPException, status

ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tiff": "image/tiff",
    ".bmp": "image/bmp",
    ".webp": "image/webp",
}


def sanitize_filename(filename: str) -> str:
    base = os.path.basename(filename or "document.txt")
    cleaned = re.sub(r"[^A-Za-z0-9._\- ]+", "_", base).strip(" .")
    return cleaned or "document.txt"


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_uploaded_file(filename: str, content: bytes, max_bytes: int) -> Tuple[str, str, str]:
    """
    Validate file extension, size, and magic-byte signature.
    Returns (sanitized_filename, file_type, mime_type).
    """
    if not filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Filename is required.")

    sanitized = sanitize_filename(filename)
    ext = Path(sanitized).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS.keys()))}.",
        )

    if not content or len(content) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")

    if len(content) > max_bytes:
        max_mb = round(max_bytes / (1024 * 1024), 1)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {max_mb} MB.",
        )

    # Magic-byte verification to prevent extension spoofing
    if ext == ".pdf":
        if not content[:1024].lstrip().startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail="Invalid PDF file header.")
    elif ext == ".docx":
        if not content.startswith(b"PK\x03\x04"):
            raise HTTPException(status_code=400, detail="Invalid DOCX container header.")
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                names = set(zf.namelist())
                if "word/document.xml" not in names:
                    raise HTTPException(status_code=400, detail="Invalid DOCX structure (missing word/document.xml).")
        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="Corrupted DOCX archive.")
    elif ext == ".txt":
        if b"\x00" in content[:4096]:
            raise HTTPException(status_code=400, detail="Binary content detected in TXT upload.")
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            try:
                content.decode("latin-1")
            except UnicodeDecodeError:
                raise HTTPException(status_code=400, detail="TXT file encoding could not be decoded.")
    elif ext == ".png":
        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=400, detail="Invalid PNG signature.")
    elif ext in {".jpg", ".jpeg"}:
        if not content.startswith(b"\xff\xd8\xff"):
            raise HTTPException(status_code=400, detail="Invalid JPEG signature.")
    elif ext == ".bmp":
        if not content.startswith(b"BM"):
            raise HTTPException(status_code=400, detail="Invalid BMP signature.")
    elif ext == ".tiff":
        if not (content.startswith(b"II*\x00") or content.startswith(b"MM\x00*")):
            raise HTTPException(status_code=400, detail="Invalid TIFF signature.")
    elif ext == ".webp":
        if not (content.startswith(b"RIFF") and content[8:12] == b"WEBP"):
            raise HTTPException(status_code=400, detail="Invalid WEBP signature.")

    file_type = ext.lstrip(".")
    return sanitized, file_type, ALLOWED_EXTENSIONS[ext]
