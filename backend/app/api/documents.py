import os
import re
import uuid
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session

from app.ai import (
    analyze_document_text,
    apply_permanent_redaction,
    calculate_privacy_risk,
    extract_text_from_file,
    mask_sensitive_value,
)
from app.config import get_settings
from app.database.session import get_db
from app.models.models import (
    Document,
    DocumentScan,
    DocumentVersion,
    RedactionRecord,
    SensitiveEntity,
    User,
)
from app.schemas.schemas import (
    DocumentDetailOut,
    DocumentOut,
    DocumentRenameRequest,
    DocumentScanOut,
    EntityReviewUpdateRequest,
    ManualEntityCreateRequest,
    RedactionApplyRequest,
    RedactionRecordOut,
    SensitiveEntityOut,
)
from app.security import (
    compute_sha256,
    create_notification,
    get_current_user,
    log_audit,
    validate_uploaded_file,
)
from app.services.document_access import get_authorized_document

router = APIRouter(prefix="/api/documents", tags=["Documents & AI Analysis"])


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    settings.ensure_directories()

    content = await file.read()
    sanitized_name, file_type, mime_type = validate_uploaded_file(
        file.filename or "document.txt",
        content,
        settings.max_upload_size_bytes,
    )

    stored_filename = f"{uuid.uuid4().hex}_{sanitized_name}"
    dest_path = os.path.join(settings.VAULT_STORAGE_DIR, stored_filename)
    with open(dest_path, "wb") as f:
        f.write(content)

    sha256_hash = compute_sha256(content)

    # Extract text immediately for preview & readiness
    try:
        extracted = extract_text_from_file(dest_path, file_type)
        extracted_text = extracted.full_text
        page_count = extracted.page_count
    except Exception:
        extracted_text = ""
        page_count = 1

    doc_title = (title or os.path.splitext(sanitized_name)[0]).strip() or sanitized_name

    doc = Document(
        owner_id=current_user.id,
        title=doc_title[:255],
        original_filename=sanitized_name,
        stored_filename=stored_filename,
        file_path=dest_path,
        file_type=file_type,
        mime_type=mime_type,
        file_size=len(content),
        sha256_hash=sha256_hash,
        extracted_text=extracted_text,
        page_count=page_count,
        current_version=1,
        status="uploaded",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    version = DocumentVersion(
        document_id=doc.id,
        version_number=1,
        stored_filename=stored_filename,
        file_path=dest_path,
        file_size=len(content),
        sha256_hash=sha256_hash,
        action_type="upload",
        notes="Initial document upload",
        created_by=current_user.id,
    )
    db.add(version)
    db.commit()

    log_audit(
        db,
        action="DOCUMENT_UPLOAD",
        user=current_user,
        resource_type="document",
        resource_id=doc.id,
        status="success",
        request=request,
        details={"filename": sanitized_name, "file_type": file_type, "size": len(content)},
    )
    create_notification(
        db,
        user_id=current_user.id,
        title="Document Uploaded",
        message=f"'{doc.title}' ({file_type.upper()}) was securely stored in your vault.",
        category="upload",
        severity="success",
        related_document_id=doc.id,
    )

    return DocumentOut.model_validate(doc)


@router.get("", response_model=List[DocumentOut])
def list_documents(
    q: Optional[str] = Query(default=None),
    file_type: Optional[str] = Query(default=None),
    risk_level: Optional[str] = Query(default=None),
    encrypted_only: Optional[bool] = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Document).filter(Document.owner_id == current_user.id)

    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(Document.title.ilike(term), Document.original_filename.ilike(term)))
    if file_type and file_type != "all":
        query = query.filter(Document.file_type == file_type.lower())
    if risk_level and risk_level != "all":
        query = query.filter(Document.risk_level == risk_level)
    if encrypted_only is not None:
        query = query.filter(Document.is_encrypted.is_(encrypted_only))

    sort_col_map = {
        "created_at": Document.created_at,
        "updated_at": Document.updated_at,
        "title": Document.title,
        "file_size": Document.file_size,
        "risk_score": Document.risk_score,
    }
    col = sort_col_map.get(sort_by, Document.created_at)
    order_fn = asc if sort_dir.lower() == "asc" else desc
    docs = query.order_by(order_fn(col)).all()
    return [DocumentOut.model_validate(d) for d in docs]


@router.get("/{document_id}", response_model=DocumentDetailOut)
def get_document_detail(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user, require_owner_or_admin=False)
    detail = DocumentDetailOut.model_validate(doc)
    if doc.is_encrypted:
        detail.extracted_text = "[Document is AES-256 encrypted at rest. Decrypt it in Encryption Center to view content.]"
    return detail


@router.patch("/{document_id}/rename", response_model=DocumentOut)
def rename_document(
    document_id: int,
    payload: DocumentRenameRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    old_title = doc.title
    doc.title = payload.title.strip()
    db.commit()
    db.refresh(doc)

    log_audit(
        db,
        action="DOCUMENT_RENAME",
        user=current_user,
        resource_type="document",
        resource_id=doc.id,
        status="success",
        request=request,
        details={"old_title": old_title, "new_title": doc.title},
    )
    return DocumentOut.model_validate(doc)


@router.delete("/{document_id}")
def delete_document(
    document_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    title = doc.title

    # Remove associated physical files safely
    paths_to_remove = {doc.file_path}
    for v in doc.versions:
        paths_to_remove.add(v.file_path)
    for r in doc.redactions:
        paths_to_remove.add(r.output_file_path)
    for e in doc.encryptions:
        paths_to_remove.add(e.encrypted_file_path)

    for p in paths_to_remove:
        if p and os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass

    db.delete(doc)
    db.commit()

    log_audit(
        db,
        action="DOCUMENT_DELETE",
        user=current_user,
        resource_type="document",
        resource_id=document_id,
        status="success",
        request=request,
        details={"title": title},
    )
    return {"message": f"Document '{title}' permanently deleted."}


@router.get("/{document_id}/download")
def download_document(
    document_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user, require_owner_or_admin=False)
    if doc.is_encrypted:
        raise HTTPException(
            status_code=400,
            detail="This document is encrypted. Use Encryption Center to decrypt or download the .enc container.",
        )
    if not os.path.exists(doc.file_path):
        raise HTTPException(status_code=404, detail="Stored file not found on disk.")

    log_audit(
        db,
        action="DOCUMENT_DOWNLOAD",
        user=current_user,
        resource_type="document",
        resource_id=doc.id,
        status="success",
        request=request,
        details={"filename": doc.original_filename},
    )
    return FileResponse(path=doc.file_path, filename=doc.original_filename, media_type=doc.mime_type)


@router.post("/{document_id}/scan", response_model=DocumentScanOut)
def scan_document(
    document_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    if doc.is_encrypted:
        raise HTTPException(
            status_code=400,
            detail="Document is encrypted. Decrypt it first before running AI analysis.",
        )
    if not os.path.exists(doc.file_path):
        raise HTTPException(status_code=404, detail="Document file not found.")

    extracted = extract_text_from_file(doc.file_path, doc.file_type)
    doc.extracted_text = extracted.full_text
    doc.page_count = extracted.page_count

    detected, confidential_sections, engine_desc = analyze_document_text(
        extracted.pages,
        custom_patterns=current_user.custom_sensitive_patterns or [],
    )
    risk = calculate_privacy_risk(
        entities=detected,
        confidential_sections=confidential_sections,
        is_encrypted=doc.is_encrypted,
        is_redacted=doc.is_redacted,
    )

    scan = DocumentScan(
        document_id=doc.id,
        scanned_by=current_user.id,
        scan_engine=f"{extracted.extraction_method} | {engine_desc}",
        entity_count=len(detected),
        risk_score=risk["risk_score"],
        risk_level=risk["risk_level"],
        score_breakdown=risk["score_breakdown"],
        confidential_sections=confidential_sections,
        recommendations=risk["recommendations"],
        report_summary=risk["report_summary"],
    )
    db.add(scan)
    db.commit()
    db.refresh(scan)

    entity_rows: List[SensitiveEntity] = []
    for ent in detected:
        row = SensitiveEntity(
            scan_id=scan.id,
            document_id=doc.id,
            category=ent.category,
            original_value=ent.original_value,
            masked_value=ent.masked_value,
            confidence_score=ent.confidence_score,
            page_number=ent.page_number,
            start_offset=ent.start_offset,
            end_offset=ent.end_offset,
            line_number=ent.line_number,
            context_snippet=ent.context_snippet,
            detection_source=ent.detection_source,
            review_status="pending",
            is_selected_for_redaction=True,
        )
        db.add(row)
        entity_rows.append(row)

    doc.is_scanned = True
    doc.risk_score = risk["risk_score"]
    doc.risk_level = risk["risk_level"]
    doc.status = "scanned"
    db.commit()
    db.refresh(scan)

    log_audit(
        db,
        action="DOCUMENT_SCAN",
        user=current_user,
        resource_type="document",
        resource_id=doc.id,
        status="success",
        request=request,
        details={"entities": len(entity_rows), "risk_score": risk["risk_score"], "risk_level": risk["risk_level"]},
    )

    create_notification(
        db,
        user_id=current_user.id,
        title="AI Privacy Scan Completed",
        message=f"'{doc.title}' scanned: {len(entity_rows)} sensitive items found. Risk: {risk['risk_level']} ({risk['risk_score']}/100).",
        category="high_risk" if risk["risk_level"] in {"High", "Critical"} else "scan",
        severity="warning" if risk["risk_level"] in {"High", "Critical"} else "info",
        related_document_id=doc.id,
    )

    return DocumentScanOut.model_validate(scan)


@router.get("/{document_id}/scans", response_model=List[DocumentScanOut])
def get_document_scans(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user, require_owner_or_admin=False)
    scans = (
        db.query(DocumentScan)
        .filter(DocumentScan.document_id == doc.id)
        .order_by(DocumentScan.created_at.desc())
        .all()
    )
    return [DocumentScanOut.model_validate(s) for s in scans]


@router.patch("/{document_id}/entities/{entity_id}", response_model=SensitiveEntityOut)
def update_entity_review(
    document_id: int,
    entity_id: int,
    payload: EntityReviewUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    entity = (
        db.query(SensitiveEntity)
        .filter(SensitiveEntity.id == entity_id, SensitiveEntity.document_id == doc.id)
        .first()
    )
    if not entity:
        raise HTTPException(status_code=404, detail="Detected entity not found.")

    if payload.review_status is not None:
        entity.review_status = payload.review_status
        if payload.review_status == "false_positive":
            entity.is_selected_for_redaction = False
    if payload.is_selected_for_redaction is not None:
        entity.is_selected_for_redaction = payload.is_selected_for_redaction
    if payload.category is not None:
        entity.category = payload.category.upper()

    db.commit()
    db.refresh(entity)

    # Recalculate risk score on parent scan
    scan = db.query(DocumentScan).filter(DocumentScan.id == entity.scan_id).first()
    if scan:
        risk = calculate_privacy_risk(
            entities=scan.entities,
            confidential_sections=scan.confidential_sections,
            is_encrypted=doc.is_encrypted,
            is_redacted=doc.is_redacted,
        )
        scan.risk_score = risk["risk_score"]
        scan.risk_level = risk["risk_level"]
        scan.score_breakdown = risk["score_breakdown"]
        scan.recommendations = risk["recommendations"]
        scan.report_summary = risk["report_summary"]
        doc.risk_score = risk["risk_score"]
        doc.risk_level = risk["risk_level"]
        db.commit()

    return SensitiveEntityOut.model_validate(entity)


@router.post("/{document_id}/entities", response_model=SensitiveEntityOut, status_code=201)
def add_manual_entity(
    document_id: int,
    payload: ManualEntityCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    latest_scan = (
        db.query(DocumentScan)
        .filter(DocumentScan.document_id == doc.id)
        .order_by(DocumentScan.created_at.desc())
        .first()
    )
    if not latest_scan:
        latest_scan = DocumentScan(
            document_id=doc.id,
            scanned_by=current_user.id,
            scan_engine="Manual Review",
            entity_count=0,
            risk_score=0.0,
            risk_level="Low",
            score_breakdown={},
            confidential_sections=[],
            recommendations=[],
            report_summary="Manual annotation session",
        )
        db.add(latest_scan)
        db.commit()
        db.refresh(latest_scan)

    entity = SensitiveEntity(
        scan_id=latest_scan.id,
        document_id=doc.id,
        category=payload.category.upper(),
        original_value=payload.original_value.strip(),
        masked_value=mask_sensitive_value(payload.original_value, payload.category.upper()),
        confidence_score=1.0,
        page_number=payload.page_number,
        start_offset=payload.start_offset,
        end_offset=payload.end_offset,
        line_number=1,
        context_snippet=payload.original_value.strip(),
        detection_source="manual",
        review_status="confirmed",
        is_selected_for_redaction=True,
    )
    db.add(entity)
    db.commit()
    db.refresh(entity)

    latest_scan.entity_count = len(latest_scan.entities)
    risk = calculate_privacy_risk(
        entities=latest_scan.entities,
        confidential_sections=latest_scan.confidential_sections,
        is_encrypted=doc.is_encrypted,
        is_redacted=doc.is_redacted,
    )
    latest_scan.risk_score = risk["risk_score"]
    latest_scan.risk_level = risk["risk_level"]
    latest_scan.score_breakdown = risk["score_breakdown"]
    doc.risk_score = risk["risk_score"]
    doc.risk_level = risk["risk_level"]
    doc.is_scanned = True
    db.commit()

    return SensitiveEntityOut.model_validate(entity)


def _collect_redaction_terms(doc: Document, payload: RedactionApplyRequest, db: Session) -> Tuple[List[str], List[SensitiveEntity], Optional[int]]:
    latest_scan = (
        db.query(DocumentScan)
        .filter(DocumentScan.document_id == doc.id)
        .order_by(DocumentScan.created_at.desc())
        .first()
    )
    terms: List[str] = []
    matched_entities: List[SensitiveEntity] = []

    if latest_scan:
        for ent in latest_scan.entities:
            if ent.review_status == "false_positive":
                continue
            if payload.entity_ids is not None:
                if ent.id in payload.entity_ids:
                    terms.append(ent.original_value)
                    matched_entities.append(ent)
            elif payload.categories:
                if ent.category in payload.categories and ent.is_selected_for_redaction:
                    terms.append(ent.original_value)
                    matched_entities.append(ent)
            else:
                if ent.is_selected_for_redaction:
                    terms.append(ent.original_value)
                    matched_entities.append(ent)

    for mterm in payload.manual_terms:
        if mterm.strip():
            terms.append(mterm.strip())

    # Deduplicate while preserving non-empty strings
    unique_terms = list(dict.fromkeys([t for t in terms if t]))
    return unique_terms, matched_entities, (latest_scan.id if latest_scan else None)


@router.post("/{document_id}/redact/preview")
def preview_redaction(
    document_id: int,
    payload: RedactionApplyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    if doc.is_encrypted:
        raise HTTPException(status_code=400, detail="Decrypt document before previewing redaction.")

    terms, _, _ = _collect_redaction_terms(doc, payload, db)
    text = doc.extracted_text or ""
    preview_text = text
    total_matches = 0
    for term in sorted(terms, key=len, reverse=True):
        pattern = re.compile(re.escape(term))
        preview_text, count = pattern.subn(payload.replacement_text, preview_text)
        total_matches += count

    return {
        "document_id": doc.id,
        "terms_count": len(terms),
        "estimated_replacements": total_matches,
        "terms": terms,
        "preview_text": preview_text,
    }


@router.post("/{document_id}/redact", response_model=RedactionRecordOut)
def apply_redaction(
    document_id: int,
    payload: RedactionApplyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    if doc.is_encrypted:
        raise HTTPException(status_code=400, detail="Decrypt document before applying redaction.")
    if not os.path.exists(doc.file_path):
        raise HTTPException(status_code=404, detail="Source document file not found.")

    terms, matched_entities, scan_id = _collect_redaction_terms(doc, payload, db)
    if not terms:
        raise HTTPException(status_code=400, detail="No sensitive entities or manual terms selected for redaction.")

    settings = get_settings()
    settings.ensure_directories()

    base_name = os.path.splitext(doc.original_filename)[0]
    out_ext = payload.target_format.lower()
    output_filename = f"{base_name}_redacted_v{doc.current_version + 1}.{out_ext}"
    stored_out_name = f"{uuid.uuid4().hex}_{output_filename}"
    output_path = os.path.join(settings.REDACTED_STORAGE_DIR, stored_out_name)

    hits, verified_unrecoverable = apply_permanent_redaction(
        source_path=doc.file_path,
        source_type=doc.file_type,
        terms=terms,
        output_path=output_path,
        target_format=out_ext,
        replacement_text=payload.replacement_text,
    )

    for ent in matched_entities:
        ent.review_status = "redacted"

    mode = "hybrid" if (matched_entities and payload.manual_terms) else ("manual" if payload.manual_terms and not matched_entities else "auto")

    record = RedactionRecord(
        document_id=doc.id,
        scan_id=scan_id,
        redacted_by=current_user.id,
        redaction_mode=mode,
        redacted_items_count=max(hits, len(terms)),
        target_format=out_ext,
        output_filename=output_filename,
        output_file_path=output_path,
        verified_unrecoverable=verified_unrecoverable,
    )
    db.add(record)

    with open(output_path, "rb") as f:
        out_bytes = f.read()

    doc.current_version += 1
    doc.is_redacted = True
    doc.status = "redacted"
    version = DocumentVersion(
        document_id=doc.id,
        version_number=doc.current_version,
        stored_filename=stored_out_name,
        file_path=output_path,
        file_size=len(out_bytes),
        sha256_hash=compute_sha256(out_bytes),
        action_type="redacted",
        notes=f"Permanent {out_ext.upper()} redaction ({len(terms)} unique terms removed; verified={verified_unrecoverable})",
        created_by=current_user.id,
    )
    db.add(version)

    # Recalculate risk score after redaction mitigation
    if scan_id:
        scan = db.query(DocumentScan).filter(DocumentScan.id == scan_id).first()
        if scan:
            risk = calculate_privacy_risk(
                entities=scan.entities,
                confidential_sections=scan.confidential_sections,
                is_encrypted=doc.is_encrypted,
                is_redacted=True,
            )
            doc.risk_score = risk["risk_score"]
            doc.risk_level = risk["risk_level"]

    db.commit()
    db.refresh(record)

    log_audit(
        db,
        action="DOCUMENT_REDACT",
        user=current_user,
        resource_type="document",
        resource_id=doc.id,
        status="success",
        request=request,
        details={
            "target_format": out_ext,
            "terms_count": len(terms),
            "hits": hits,
            "verified_unrecoverable": verified_unrecoverable,
        },
    )
    create_notification(
        db,
        user_id=current_user.id,
        title="Redaction Applied Permanently",
        message=f"'{doc.title}' redacted into {out_ext.upper()} ({len(terms)} terms). Unrecoverable check: {'PASSED' if verified_unrecoverable else 'REVIEW'}.",
        category="system",
        severity="success",
        related_document_id=doc.id,
    )

    return RedactionRecordOut.model_validate(record)


@router.get("/{document_id}/redactions", response_model=List[RedactionRecordOut])
def list_redactions(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    records = (
        db.query(RedactionRecord)
        .filter(RedactionRecord.document_id == doc.id)
        .order_by(RedactionRecord.created_at.desc())
        .all()
    )
    return [RedactionRecordOut.model_validate(r) for r in records]


@router.get("/{document_id}/redactions/{record_id}/download")
def download_redacted_file(
    document_id: int,
    record_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    record = (
        db.query(RedactionRecord)
        .filter(RedactionRecord.id == record_id, RedactionRecord.document_id == doc.id)
        .first()
    )
    if not record or not os.path.exists(record.output_file_path):
        raise HTTPException(status_code=404, detail="Redacted file not found.")

    media_map = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "txt": "text/plain",
    }
    log_audit(
        db,
        action="REDACTED_DOCUMENT_DOWNLOAD",
        user=current_user,
        resource_type="document",
        resource_id=doc.id,
        status="success",
        request=request,
        details={"redaction_id": record.id, "format": record.target_format},
    )
    return FileResponse(
        path=record.output_file_path,
        filename=record.output_filename,
        media_type=media_map.get(record.target_format, "application/octet-stream"),
    )
