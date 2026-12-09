from collections import Counter
from typing import List, Optional

import httpx
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.session import get_db
from app.models.models import ChatHistory, Document, DocumentScan, User
from app.schemas.schemas import ChatHistoryOut, ChatMessageRequest
from app.security import get_current_user
from app.services.document_access import get_authorized_document

router = APIRouter(prefix="/api/chat", tags=["AI Privacy Chatbot"])


def _build_document_context(doc: Optional[Document], db: Session) -> str:
    if not doc:
        return "No specific document is currently attached to this question."

    latest_scan = (
        db.query(DocumentScan)
        .filter(DocumentScan.document_id == doc.id)
        .order_by(DocumentScan.created_at.desc())
        .first()
    )
    lines = [
        f"Attached Document: '{doc.title}' ({doc.original_filename}, {doc.file_type.upper()})",
        f"Status: encrypted={doc.is_encrypted}, scanned={doc.is_scanned}, redacted={doc.is_redacted}",
    ]
    if latest_scan:
        cat_counts = Counter(e.category for e in latest_scan.entities if e.review_status != "false_positive")
        lines.append(f"Latest Privacy Risk: {latest_scan.risk_score}/100 ({latest_scan.risk_level})")
        lines.append(f"Detected PII Summary (masked counts): {dict(cat_counts)}")
        if latest_scan.recommendations:
            lines.append("Scanner Recommendations: " + " | ".join(latest_scan.recommendations))
    if not doc.is_encrypted and doc.extracted_text:
        lines.append("Document Excerpt (truncated): " + doc.extracted_text[:2500])
    return "\n".join(lines)


def _local_rule_based_reply(user_message: str, doc: Optional[Document], db: Session) -> str:
    q = user_message.lower()
    setup_note = (
        "[Local Rule-Based Assistant — External LLM API key is not configured. "
        "Set `LLM_PROVIDER` and `LLM_API_KEY` in `.env` to enable live LLM responses.]\n\n"
    )

    if doc is not None:
        latest_scan = (
            db.query(DocumentScan)
            .filter(DocumentScan.document_id == doc.id)
            .order_by(DocumentScan.created_at.desc())
            .first()
        )
        if any(k in q for k in ("risk", "score", "safe", "danger", "exposure")):
            if not latest_scan:
                return setup_note + f"Document '{doc.title}' has not been scanned yet. Run an AI Scan in the AI Document Scanner to compute its 0-100 risk score."
            return setup_note + (
                f"**Risk Assessment for '{doc.title}'**: {latest_scan.risk_score}/100 ({latest_scan.risk_level}).\n"
                f"{latest_scan.report_summary}\n\n"
                "**Top Recommendations:**\n- " + "\n- ".join(latest_scan.recommendations)
            )
        if any(k in q for k in ("pii", "detect", "sensitive", "found", "what", "redact")):
            if not latest_scan:
                return setup_note + f"Please scan '{doc.title}' first so I can inspect its detected PII categories."
            counts = Counter(e.category for e in latest_scan.entities if e.review_status != "false_positive")
            if not counts:
                return setup_note + f"No active PII entities were flagged in '{doc.title}'. You can still manually redact custom terms in Redaction Studio."
            breakdown = ", ".join(f"{k}: {v}" for k, v in counts.items())
            return setup_note + (
                f"Detected sensitive categories in '{doc.title}': {breakdown}.\n\n"
                "Recommended actions:\n"
                "1. Open **Redaction Studio** and permanently remove high-severity IDs (AADHAAR, PAN, SSN, CARD_NUMBER, BANK_ACCOUNT) and contact info.\n"
                "2. Verify the exported PDF/DOCX passes the unrecoverable check.\n"
                "3. Encrypt the original file in **Encryption Center** using AES-256-GCM."
            )

    if any(k in q for k in ("encrypt", "decrypt", "aes", "password")):
        return setup_note + (
            "**How Encryption & Decryption Work:**\n"
            "1. Go to **Encryption Center** and select a document.\n"
            "2. Enter a strong document password (recommended) and click **Encrypt (AES-256-GCM)**. "
            "A random 256-bit Data Encryption Key (DEK) encrypts the file and is wrapped using PBKDF2-HMAC-SHA256 + HKDF.\n"
            "3. To decrypt, enter the exact same password to either download the decrypted copy or restore it to your vault."
        )
    if any(k in q for k in ("redact", "remove", "black", "export")):
        return setup_note + (
            "**Permanent Redaction Guide:**\n"
            "Unlike drawing a black box over text, **Redaction Studio** strips underlying PDF text glyphs via PyMuPDF `apply_redactions()` "
            "(or replaces DOCX XML runs) and re-verifies the exported file so sensitive text cannot be copied or searched."
        )
    if any(k in q for k in ("share", "link", "revoke", "permission")):
        return setup_note + (
            "**Secure Sharing Guide:**\n"
            "Use **Secure Sharing** to generate expiring tokens with either `read` (preview only) or `download` permissions. "
            "Every access is logged, and you can revoke any link immediately."
        )

    return setup_note + (
        "I can help explain detected PII categories, transparent 0-100 risk scores, permanent redaction steps, "
        "AES-256-GCM encryption/decryption, or attached document findings. Select a document above to ask context-aware questions."
    )


async def _call_external_llm(user_message: str, context: str, history: List[ChatHistory]) -> tuple[str, str]:
    settings = get_settings()
    provider = (settings.LLM_PROVIDER or "openai").strip().lower()
    api_key = settings.LLM_API_KEY.strip()
    model = settings.LLM_MODEL.strip() or "gpt-4o-mini"

    system_prompt = (
        "You are an AI Privacy & Cybersecurity Assistant inside 'AI-Based Smart Privacy Document Protector'. "
        "Help the user understand detected PII, privacy risk scores (0-100), permanent redaction, AES-256-GCM encryption, "
        "and secure document sharing. Never claim automated PII detection is 100% accurate. "
        "Use the attached document context below when answering.\n\n"
        f"{context}"
    )

    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        contents = []
        for h in history[-8:]:
            contents.append({"role": "user" if h.role == "user" else "model", "parts": [{"text": h.message}]})
        contents.append({"role": "user", "parts": [{"text": user_message}]})
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return text, f"gemini:{model}"

    # Default: OpenAI or OpenAI-compatible
    base_url = (settings.LLM_BASE_URL or "https://api.openai.com/v1").rstrip("/")
    messages = [{"role": "system", "content": system_prompt}]
    for h in history[-8:]:
        messages.append({"role": h.role, "content": h.message})
    messages.append({"role": "user", "content": user_message})

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "messages": messages, "temperature": 0.3},
        )
        resp.raise_for_status()
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return text, f"{provider}:{model}"


@router.get("/status")
def chat_status(current_user: User = Depends(get_current_user)):
    settings = get_settings()
    configured = bool(settings.LLM_API_KEY and settings.LLM_API_KEY.strip())
    return {
        "configured": configured,
        "provider": (settings.LLM_PROVIDER or "openai") if configured else "local_rule_based",
        "model": settings.LLM_MODEL if configured else "rule-based-privacy-assistant",
        "mode": "llm" if configured else "local_rule_based",
        "setup_message": (
            "External LLM API is configured and active."
            if configured
            else "No LLM API key configured. Set LLM_PROVIDER and LLM_API_KEY in .env to enable live LLM responses. Using transparent local rule-based assistant."
        ),
    }


@router.get("/history", response_model=List[ChatHistoryOut])
def get_chat_history(
    session_id: str = Query(default="default"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ChatHistory)
        .filter(ChatHistory.user_id == current_user.id, ChatHistory.session_id == session_id)
        .order_by(ChatHistory.created_at.asc())
        .all()
    )
    return [ChatHistoryOut.model_validate(r) for r in rows]


@router.delete("/history")
def clear_chat_history(
    session_id: str = Query(default="default"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(ChatHistory).filter(
        ChatHistory.user_id == current_user.id,
        ChatHistory.session_id == session_id,
    ).delete()
    db.commit()
    return {"message": "Chat history cleared."}


@router.post("/message", response_model=ChatHistoryOut)
async def send_chat_message(
    payload: ChatMessageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = None
    if payload.document_id is not None:
        doc = get_authorized_document(db, payload.document_id, current_user, require_owner_or_admin=False)

    user_row = ChatHistory(
        user_id=current_user.id,
        document_id=doc.id if doc else None,
        session_id=payload.session_id,
        role="user",
        message=payload.message.strip(),
        provider_used="user",
        is_fallback=False,
    )
    db.add(user_row)
    db.commit()

    prior = (
        db.query(ChatHistory)
        .filter(ChatHistory.user_id == current_user.id, ChatHistory.session_id == payload.session_id)
        .order_by(ChatHistory.created_at.asc())
        .all()
    )

    settings = get_settings()
    is_fallback = False
    provider_used = "local_rule_based"
    if settings.LLM_API_KEY and settings.LLM_API_KEY.strip():
        try:
            context = _build_document_context(doc, db)
            reply_text, provider_used = await _call_external_llm(payload.message.strip(), context, prior[:-1])
        except Exception as exc:
            is_fallback = True
            provider_used = "local_rule_based_error_fallback"
            reply_text = (
                f"[External LLM API call failed: {exc}. Falling back to local rule-based assistant.]\n\n"
                + _local_rule_based_reply(payload.message.strip(), doc, db)
            )
    else:
        is_fallback = True
        reply_text = _local_rule_based_reply(payload.message.strip(), doc, db)

    bot_row = ChatHistory(
        user_id=current_user.id,
        document_id=doc.id if doc else None,
        session_id=payload.session_id,
        role="assistant",
        message=reply_text,
        provider_used=provider_used,
        is_fallback=is_fallback,
    )
    db.add(bot_row)
    db.commit()
    db.refresh(bot_row)
    return ChatHistoryOut.model_validate(bot_row)
