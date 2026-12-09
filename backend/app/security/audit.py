from typing import Any, Dict, Optional
from fastapi import Request
from sqlalchemy.orm import Session

from app.models.models import AuditLog, Notification, User


def log_audit(
    db: Session,
    action: str,
    user: Optional[User] = None,
    user_email: Optional[str] = None,
    resource_type: str = "system",
    resource_id: Optional[Any] = None,
    status: str = "success",
    request: Optional[Request] = None,
    details: Optional[Dict[str, Any]] = None,
) -> AuditLog:
    ip_address = None
    user_agent = None
    if request is not None:
        if request.client:
            ip_address = request.client.host
        user_agent = (request.headers.get("user-agent") or "")[:300]

    entry = AuditLog(
        user_id=user.id if user else None,
        user_email=user.email if user else user_email,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        status=status,
        ip_address=ip_address,
        user_agent=user_agent,
        details=details or {},
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def create_notification(
    db: Session,
    user_id: int,
    title: str,
    message: str,
    category: str = "system",
    severity: str = "info",
    related_document_id: Optional[int] = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        title=title,
        message=message,
        category=category,
        severity=severity,
        related_document_id=related_document_id,
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)
    return notif
