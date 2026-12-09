from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.models import Document, User


def get_authorized_document(
    db: Session,
    document_id: int,
    user: User,
    require_owner_or_admin: bool = True,
) -> Document:
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    if user.role == "admin" or doc.owner_id == user.id:
        return doc

    if not require_owner_or_admin:
        # Check if shared directly with user email
        from datetime import datetime, timezone
        from app.models.models import SharingPermission

        now = datetime.now(timezone.utc)
        share = (
            db.query(SharingPermission)
            .filter(
                SharingPermission.document_id == document_id,
                SharingPermission.shared_with_email == user.email,
                SharingPermission.is_revoked.is_(False),
                SharingPermission.expires_at > now,
            )
            .first()
        )
        if share:
            return doc

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have permission to access this document.",
    )
