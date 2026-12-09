from datetime import datetime, timedelta, timezone
import os
import secrets
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.models import Document, SharingPermission, User
from app.schemas.schemas import ShareCreateRequest, ShareOut
from app.security import create_notification, get_current_user, hash_token, log_audit
from app.services.document_access import get_authorized_document

router = APIRouter(prefix="/api/sharing", tags=["Secure Document Sharing"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_share(
    payload: ShareCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = get_authorized_document(db, payload.document_id, current_user)
    raw_token = secrets.token_urlsafe(32)
    recipient_user = None
    recipient_email = payload.shared_with_email.strip().lower() if payload.shared_with_email else None

    if recipient_email:
        recipient_user = db.query(User).filter(User.email == recipient_email).first()

    share = SharingPermission(
        document_id=doc.id,
        shared_by=current_user.id,
        shared_with_user_id=recipient_user.id if recipient_user else None,
        shared_with_email=recipient_email,
        share_token_hash=hash_token(raw_token),
        permission_level=payload.permission_level,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=payload.expires_in_hours),
        is_revoked=False,
        access_history=[],
    )
    db.add(share)
    db.commit()
    db.refresh(share)

    log_audit(
        db,
        action="DOCUMENT_SHARE_CREATED",
        user=current_user,
        resource_type="share",
        resource_id=share.id,
        status="success",
        request=request,
        details={
            "document_id": doc.id,
            "permission_level": payload.permission_level,
            "recipient_email": recipient_email,
            "expires_in_hours": payload.expires_in_hours,
        },
    )
    create_notification(
        db,
        user_id=current_user.id,
        title="Secure Share Link Created",
        message=f"Created a {payload.permission_level} share link for '{doc.title}' expiring in {payload.expires_in_hours}h.",
        category="sharing",
        severity="info",
        related_document_id=doc.id,
    )
    if recipient_user and recipient_user.id != current_user.id:
        create_notification(
            db,
            user_id=recipient_user.id,
            title="Document Shared With You",
            message=f"{current_user.full_name} shared '{doc.title}' ({payload.permission_level} access) with you.",
            category="sharing",
            severity="info",
            related_document_id=doc.id,
        )

    out = ShareOut.model_validate(share).model_dump()
    out["share_token"] = raw_token
    out["document_title"] = doc.title
    return out


@router.get("")
def list_shares(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    shares = (
        db.query(SharingPermission)
        .filter(
            (SharingPermission.shared_by == current_user.id)
            | (SharingPermission.shared_with_email == current_user.email)
        )
        .order_by(SharingPermission.created_at.desc())
        .all()
    )
    results = []
    for s in shares:
        doc = db.query(Document).filter(Document.id == s.document_id).first()
        item = ShareOut.model_validate(s).model_dump()
        item["document_title"] = doc.title if doc else "Deleted Document"
        item["is_owner"] = s.shared_by == current_user.id
        results.append(item)
    return results


@router.post("/{share_id}/revoke")
def revoke_share(
    share_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    share = db.query(SharingPermission).filter(SharingPermission.id == share_id).first()
    if not share:
        raise HTTPException(status_code=404, detail="Share record not found.")
    if share.shared_by != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized to revoke this share.")

    share.is_revoked = True
    db.commit()

    log_audit(
        db,
        action="DOCUMENT_SHARE_REVOKED",
        user=current_user,
        resource_type="share",
        resource_id=share.id,
        status="success",
        request=request,
        details={"document_id": share.document_id},
    )
    return {"message": "Share access revoked immediately."}


def _validate_share_token(
    token: str,
    db: Session,
    current_user: User,
) -> tuple[SharingPermission, Document]:
    token_digest = hash_token(token.strip())
    share = db.query(SharingPermission).filter(SharingPermission.share_token_hash == token_digest).first()
    if not share:
        raise HTTPException(status_code=404, detail="Invalid share token.")
    if share.is_revoked:
        raise HTTPException(status_code=403, detail="This share link has been revoked.")

    now = datetime.now(timezone.utc)
    expires = share.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < now:
        raise HTTPException(status_code=403, detail="This share link has expired.")

    if share.shared_with_email and current_user.email.lower() != share.shared_with_email.lower() and current_user.id != share.shared_by and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="This share link is restricted to a different recipient.")

    doc = db.query(Document).filter(Document.id == share.document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Shared document no longer exists.")

    return share, doc


@router.get("/access/{token}")
def access_shared_document(
    token: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    share, doc = _validate_share_token(token, db, current_user)

    history = list(share.access_history or [])
    history.append(
        {
            "accessed_by": current_user.email,
            "action": "view",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )
    share.access_history = history
    share.access_count += 1
    share.last_accessed_at = datetime.now(timezone.utc)
    db.commit()

    log_audit(
        db,
        action="SHARED_DOCUMENT_VIEW",
        user=current_user,
        resource_type="share",
        resource_id=share.id,
        status="success",
        request=request,
        details={"document_id": doc.id},
    )

    return {
        "share_id": share.id,
        "permission_level": share.permission_level,
        "expires_at": share.expires_at,
        "document": {
            "id": doc.id,
            "title": doc.title,
            "original_filename": doc.original_filename,
            "file_type": doc.file_type,
            "file_size": doc.file_size,
            "is_encrypted": doc.is_encrypted,
            "risk_score": doc.risk_score,
            "risk_level": doc.risk_level,
            "preview_text": (
                "[Document is encrypted at rest]"
                if doc.is_encrypted
                else (doc.extracted_text or "")[:15000]
            ),
        },
    }


@router.get("/access/{token}/download")
def download_shared_document(
    token: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    share, doc = _validate_share_token(token, db, current_user)
    if share.permission_level != "download":
        log_audit(
            db,
            action="SHARED_DOCUMENT_DOWNLOAD_DENIED",
            user=current_user,
            resource_type="share",
            resource_id=share.id,
            status="denied",
            request=request,
        )
        raise HTTPException(status_code=403, detail="This share link grants read-only access; download is not permitted.")

    if doc.is_encrypted:
        raise HTTPException(status_code=400, detail="Document is encrypted and cannot be downloaded in plaintext.")
    if not os.path.exists(doc.file_path):
        raise HTTPException(status_code=404, detail="Shared file not found on disk.")

    history = list(share.access_history or [])
    history.append(
        {
            "accessed_by": current_user.email,
            "action": "download",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )
    share.access_history = history
    share.access_count += 1
    share.last_accessed_at = datetime.now(timezone.utc)
    db.commit()

    log_audit(
        db,
        action="SHARED_DOCUMENT_DOWNLOAD",
        user=current_user,
        resource_type="share",
        resource_id=share.id,
        status="success",
        request=request,
        details={"document_id": doc.id},
    )
    return FileResponse(path=doc.file_path, filename=doc.original_filename, media_type=doc.mime_type)
