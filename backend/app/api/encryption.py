from datetime import datetime, timezone
import os
import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.session import get_db
from app.models.models import DocumentVersion, EncryptionRecord, User
from app.schemas.schemas import (
    DecryptDocumentRequest,
    EncryptDocumentRequest,
    EncryptionRecordOut,
)
from app.security import (
    compute_sha256,
    create_notification,
    decrypt_document_bytes,
    encrypt_document_bytes,
    get_current_user,
    log_audit,
)
from app.services.document_access import get_authorized_document

router = APIRouter(prefix="/api/encryption", tags=["Document Encryption"])


@router.post("/{document_id}/encrypt", response_model=EncryptionRecordOut)
def encrypt_document(
    document_id: int,
    payload: EncryptDocumentRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    if doc.is_encrypted:
        raise HTTPException(status_code=400, detail="Document is already encrypted.")
    if not os.path.exists(doc.file_path):
        raise HTTPException(status_code=404, detail="Vault file not found on disk.")

    with open(doc.file_path, "rb") as f:
        plaintext = f.read()

    envelope = encrypt_document_bytes(
        plaintext=plaintext,
        document_id=doc.id,
        password=payload.password,
    )

    settings = get_settings()
    settings.ensure_directories()
    enc_filename = f"{uuid.uuid4().hex}_{doc.original_filename}.enc"
    enc_path = os.path.join(settings.ENCRYPTED_STORAGE_DIR, enc_filename)

    with open(enc_path, "wb") as f:
        f.write(envelope.ciphertext)

    # Remove unencrypted vault file so plaintext does not remain at rest
    try:
        if os.path.exists(doc.file_path):
            os.remove(doc.file_path)
    except OSError:
        pass

    record = EncryptionRecord(
        document_id=doc.id,
        encrypted_by=current_user.id,
        algorithm="AES-256-GCM",
        key_wrap_method=envelope.key_wrap_method,
        salt=envelope.salt_b64,
        wrapped_dek=envelope.wrapped_dek_b64,
        dek_nonce=envelope.dek_nonce_b64,
        data_nonce=envelope.data_nonce_b64,
        password_protected=envelope.password_protected,
        is_active=True,
        encrypted_file_path=enc_path,
    )
    db.add(record)

    doc.is_encrypted = True
    doc.file_path = enc_path
    doc.stored_filename = enc_filename
    doc.status = "encrypted"
    doc.current_version += 1

    version = DocumentVersion(
        document_id=doc.id,
        version_number=doc.current_version,
        stored_filename=enc_filename,
        file_path=enc_path,
        file_size=len(envelope.ciphertext),
        sha256_hash=compute_sha256(envelope.ciphertext),
        action_type="encrypted",
        notes=f"AES-256-GCM encrypted ({envelope.key_wrap_method})",
        created_by=current_user.id,
    )
    db.add(version)
    db.commit()
    db.refresh(record)

    log_audit(
        db,
        action="DOCUMENT_ENCRYPT",
        user=current_user,
        resource_type="document",
        resource_id=doc.id,
        status="success",
        request=request,
        details={"algorithm": "AES-256-GCM", "password_protected": envelope.password_protected},
    )
    create_notification(
        db,
        user_id=current_user.id,
        title="Document Encrypted (AES-256-GCM)",
        message=f"'{doc.title}' is now encrypted with AES-256-GCM authenticated encryption.",
        category="encryption",
        severity="success",
        related_document_id=doc.id,
    )
    return EncryptionRecordOut.model_validate(record)


@router.post("/{document_id}/decrypt")
def decrypt_document(
    document_id: int,
    payload: DecryptDocumentRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    if not doc.is_encrypted:
        raise HTTPException(status_code=400, detail="Document is not currently encrypted.")

    active_enc = (
        db.query(EncryptionRecord)
        .filter(EncryptionRecord.document_id == doc.id, EncryptionRecord.is_active.is_(True))
        .order_by(EncryptionRecord.created_at.desc())
        .first()
    )
    if not active_enc or not os.path.exists(active_enc.encrypted_file_path):
        raise HTTPException(status_code=404, detail="Encrypted container not found.")

    with open(active_enc.encrypted_file_path, "rb") as f:
        ciphertext = f.read()

    try:
        plaintext = decrypt_document_bytes(
            ciphertext=ciphertext,
            document_id=doc.id,
            salt_b64=active_enc.salt,
            wrapped_dek_b64=active_enc.wrapped_dek,
            dek_nonce_b64=active_enc.dek_nonce,
            data_nonce_b64=active_enc.data_nonce,
            password_protected=active_enc.password_protected,
            password=payload.password,
        )
    except ValueError as exc:
        log_audit(
            db,
            action="DOCUMENT_DECRYPT_FAILED",
            user=current_user,
            resource_type="document",
            resource_id=doc.id,
            status="failure",
            request=request,
            details={"reason": str(exc)},
        )
        raise HTTPException(status_code=403, detail=str(exc))

    log_audit(
        db,
        action="DOCUMENT_DECRYPT",
        user=current_user,
        resource_type="document",
        resource_id=doc.id,
        status="success",
        request=request,
        details={"persist_decrypted": payload.persist_decrypted},
    )

    if payload.persist_decrypted:
        settings = get_settings()
        settings.ensure_directories()
        restored_name = f"{uuid.uuid4().hex}_{doc.original_filename}"
        restored_path = os.path.join(settings.VAULT_STORAGE_DIR, restored_name)
        with open(restored_path, "wb") as f:
            f.write(plaintext)

        try:
            if os.path.exists(active_enc.encrypted_file_path):
                os.remove(active_enc.encrypted_file_path)
        except OSError:
            pass

        active_enc.is_active = False
        active_enc.decrypted_at = datetime.now(timezone.utc)
        doc.is_encrypted = False
        doc.file_path = restored_path
        doc.stored_filename = restored_name
        doc.status = "decrypted"
        doc.current_version += 1

        version = DocumentVersion(
            document_id=doc.id,
            version_number=doc.current_version,
            stored_filename=restored_name,
            file_path=restored_path,
            file_size=len(plaintext),
            sha256_hash=compute_sha256(plaintext),
            action_type="decrypted",
            notes="Decrypted and restored to vault",
            created_by=current_user.id,
        )
        db.add(version)
        db.commit()

        create_notification(
            db,
            user_id=current_user.id,
            title="Document Decrypted",
            message=f"'{doc.title}' was decrypted and restored to the vault.",
            category="encryption",
            severity="info",
            related_document_id=doc.id,
        )
        return {"message": "Document decrypted and restored to vault.", "is_encrypted": False}

    return Response(
        content=plaintext,
        media_type=doc.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{doc.original_filename}"',
        },
    )


@router.get("/{document_id}/status", response_model=List[EncryptionRecordOut])
def encryption_status(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    records = (
        db.query(EncryptionRecord)
        .filter(EncryptionRecord.document_id == doc.id)
        .order_by(EncryptionRecord.created_at.desc())
        .all()
    )
    return [EncryptionRecordOut.model_validate(r) for r in records]


@router.get("/{document_id}/download-encrypted")
def download_encrypted_container(
    document_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, document_id, current_user)
    active_enc = (
        db.query(EncryptionRecord)
        .filter(EncryptionRecord.document_id == doc.id, EncryptionRecord.is_active.is_(True))
        .order_by(EncryptionRecord.created_at.desc())
        .first()
    )
    if not active_enc or not os.path.exists(active_enc.encrypted_file_path):
        raise HTTPException(status_code=404, detail="No active encrypted file found for this document.")

    log_audit(
        db,
        action="ENCRYPTED_FILE_DOWNLOAD",
        user=current_user,
        resource_type="document",
        resource_id=doc.id,
        status="success",
        request=request,
    )
    return FileResponse(
        path=active_enc.encrypted_file_path,
        filename=f"{doc.original_filename}.enc",
        media_type="application/octet-stream",
    )
