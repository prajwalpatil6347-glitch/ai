from collections import Counter
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.models import AuditLog, Document, User
from app.schemas.schemas import AuditLogOut, DocumentOut
from app.security import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["User Dashboard"])


@router.get("/summary")
def get_user_dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    docs = (
        db.query(Document)
        .filter(Document.owner_id == current_user.id)
        .order_by(Document.created_at.desc())
        .all()
    )

    total_documents = len(docs)
    scanned_documents = sum(1 for d in docs if d.is_scanned)
    protected_documents = sum(1 for d in docs if d.is_encrypted or d.is_redacted)
    high_risk_documents = sum(1 for d in docs if d.risk_level in {"High", "Critical"})

    risk_counts = Counter(d.risk_level or "Unscanned" for d in docs)
    risk_chart = [
        {"name": level, "value": risk_counts.get(level, 0)}
        for level in ["Low", "Medium", "High", "Critical", "Unscanned"]
    ]

    type_counts = Counter(d.file_type.upper() for d in docs)
    type_chart = [{"name": k, "value": v} for k, v in sorted(type_counts.items())]

    recent_activities = (
        db.query(AuditLog)
        .filter(AuditLog.user_id == current_user.id)
        .order_by(AuditLog.created_at.desc())
        .limit(10)
        .all()
    )

    return {
        "welcome_name": current_user.full_name,
        "stats": {
            "total_documents": total_documents,
            "scanned_documents": scanned_documents,
            "protected_documents": protected_documents,
            "high_risk_documents": high_risk_documents,
        },
        "recent_documents": [DocumentOut.model_validate(d) for d in docs[:5]],
        "recent_activities": [AuditLogOut.model_validate(a) for a in recent_activities],
        "risk_chart": risk_chart,
        "document_type_chart": type_chart,
    }
