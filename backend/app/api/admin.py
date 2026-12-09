from collections import Counter
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.models import AuditLog, Document, User
from app.schemas.schemas import AdminUserStatusUpdate, AuditLogOut, UserOut
from app.security import log_audit, require_admin

router = APIRouter(prefix="/api/admin", tags=["Admin Dashboard"])


@router.get("/overview")
def admin_overview(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    total_users = db.query(User).count()
    active_users = db.query(User).filter(User.is_active.is_(True)).count()
    docs = db.query(Document).all()

    total_documents = len(docs)
    total_encrypted = sum(1 for d in docs if d.is_encrypted)
    total_scanned = sum(1 for d in docs if d.is_scanned)
    total_redacted = sum(1 for d in docs if d.is_redacted)

    risk_counts = Counter(d.risk_level or "Unscanned" for d in docs)
    risk_statistics = [
        {"name": level, "value": risk_counts.get(level, 0)}
        for level in ["Low", "Medium", "High", "Critical", "Unscanned"]
    ]

    recent_activities = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(25).all()

    return {
        "metrics": {
            "total_users": total_users,
            "active_users": active_users,
            "total_documents": total_documents,
            "total_encrypted": total_encrypted,
            "total_scanned": total_scanned,
            "total_redacted": total_redacted,
        },
        "risk_statistics": risk_statistics,
        "recent_activities": [AuditLogOut.model_validate(a) for a in recent_activities],
    }


@router.get("/users", response_model=List[UserOut])
def admin_list_users(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.created_at.desc()).all()
    return [UserOut.model_validate(u) for u in users]


@router.patch("/users/{user_id}", response_model=UserOut)
def admin_update_user(
    user_id: int,
    payload: AdminUserStatusUpdate,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    if target.id == admin_user.id and not payload.is_active:
        raise HTTPException(status_code=400, detail="Administrators cannot deactivate their own account.")

    target.is_active = payload.is_active
    if payload.role is not None:
        target.role = payload.role

    db.commit()
    db.refresh(target)

    log_audit(
        db,
        action="ADMIN_USER_UPDATED",
        user=admin_user,
        resource_type="user",
        resource_id=target.id,
        status="success",
        request=request,
        details={"target_email": target.email, "is_active": target.is_active, "role": target.role},
    )
    return UserOut.model_validate(target)


@router.get("/audit-logs", response_model=List[AuditLogOut])
def admin_audit_logs(
    limit: int = 200,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500)).all()
    return [AuditLogOut.model_validate(r) for r in rows]
