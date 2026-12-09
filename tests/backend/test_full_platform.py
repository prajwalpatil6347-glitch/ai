import io
import os
from datetime import datetime, timedelta, timezone

import fitz
from docx import Document as DocxDocument
from PIL import Image, ImageDraw


def _register_and_login(test_client, email, username, full_name, password="Password123!"):
    res = test_client.post(
        "/api/auth/register",
        json={
            "email": email,
            "username": username,
            "full_name": full_name,
            "password": password,
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]


def _make_sample_pdf_bytes(lines):
    pdf = fitz.open()
    page = pdf.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=11)
        y += 20
    data = pdf.tobytes()
    pdf.close()
    return data


def _make_sample_docx_bytes(lines):
    doc = DocxDocument()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_auth_registration_login_reset_and_rbac(client):
    tc, SessionLocal = client

    # Weak password rejected
    bad_reg = tc.post(
        "/api/auth/register",
        json={
            "email": "weak@example.com",
            "username": "weakuser",
            "full_name": "Weak User",
            "password": "password",
        },
    )
    assert bad_reg.status_code == 422

    headers, user = _register_and_login(tc, "alice@example.com", "alice", "Alice Tester")
    assert user["role"] == "user"

    # Wrong password rejected & failed notification logged
    bad_login = tc.post("/api/auth/login", json={"email": "alice@example.com", "password": "WrongPassword1!"})
    assert bad_login.status_code == 401

    # Ordinary user cannot access admin endpoints
    admin_denied = tc.get("/api/admin/overview", headers=headers)
    assert admin_denied.status_code == 403

    # Forgot password + reset flow
    forgot = tc.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
    assert forgot.status_code == 200
    reset_token = forgot.json()["dev_reset_token"]

    reset = tc.post(
        "/api/auth/reset-password",
        json={"token": reset_token, "new_password": "NewPassword456!"},
    )
    assert reset.status_code == 200

    relogin = tc.post("/api/auth/login", json={"email": "alice@example.com", "password": "NewPassword456!"})
    assert relogin.status_code == 200

    # Promote an admin in DB and verify admin governance
    _, bob = _register_and_login(tc, "admin@example.com", "sysadmin", "Admin User")
    from app.models.models import User

    db = SessionLocal()
    admin_row = db.query(User).filter(User.id == bob["id"]).first()
    admin_row.role = "admin"
    db.commit()
    db.close()

    admin_login = tc.post("/api/auth/login", json={"email": "admin@example.com", "password": "Password123!"})
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    ov = tc.get("/api/admin/overview", headers=admin_headers)
    assert ov.status_code == 200
    assert ov.json()["metrics"]["total_users"] >= 2

    # Admin deactivates Alice -> Alice is blocked from API
    deact = tc.patch(
        f"/api/admin/users/{user['id']}",
        json={"is_active": False},
        headers=admin_headers,
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    alice_blocked = tc.get("/api/auth/me", headers=headers)
    assert alice_blocked.status_code == 403


def test_file_validation_rejects_spoofed_and_invalid_uploads(client):
    tc, _ = client
    headers, _ = _register_and_login(tc, "val@example.com", "validator", "Validator User")

    # Unsupported extension
    bad_ext = tc.post(
        "/api/documents/upload",
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
        headers=headers,
    )
    assert bad_ext.status_code == 400

    # Spoofed PDF header
    spoof_pdf = tc.post(
        "/api/documents/upload",
        files={"file": ("fake.pdf", b"not a real pdf document", "application/pdf")},
        headers=headers,
    )
    assert spoof_pdf.status_code == 400

    # Empty file
    empty_txt = tc.post(
        "/api/documents/upload",
        files={"file": ("empty.txt", b"", "text/plain")},
        headers=headers,
    )
    assert empty_txt.status_code == 400


def test_ai_pii_detection_permanent_pdf_and_docx_redaction_unrecoverable(client):
    tc, _ = client
    headers, _ = _register_and_login(tc, "pii@example.com", "piitester", "PII Tester")

    sensitive_lines = [
        "CONFIDENTIAL EMPLOYEE RECORD",
        "Name: Rahul Sharma",
        "Email: rahul.sharma@example.com",
        "Phone: +91 9876543210",
        "PAN: ABCDE1234F",
        "Aadhaar: 4567 8901 2345",
        "Account No: 123456789012",
        "Public Notice: Annual engineering conference schedule.",
    ]
    pdf_bytes = _make_sample_pdf_bytes(sensitive_lines)

    up = tc.post(
        "/api/documents/upload",
        files={"file": ("employee_record.pdf", pdf_bytes, "application/pdf")},
        headers=headers,
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # AI Scan
    scan = tc.post(f"/api/documents/{doc_id}/scan", headers=headers)
    assert scan.status_code == 200
    scan_data = scan.json()
    categories = {e["category"] for e in scan_data["entities"]}
    assert "EMAIL" in categories
    assert "PAN" in categories
    assert "AADHAAR" in categories
    assert "BANK_ACCOUNT" in categories
    assert scan_data["risk_score"] >= 50
    assert scan_data["risk_level"] in {"High", "Critical"}
    assert "not 100% accurate" in scan_data["accuracy_disclaimer"]

    # Preview Redaction
    preview = tc.post(
        f"/api/documents/{doc_id}/redact/preview",
        json={"target_format": "pdf", "replacement_text": "[REDACTED]"},
        headers=headers,
    )
    assert preview.status_code == 200
    assert "rahul.sharma@example.com" not in preview.json()["preview_text"]

    # Apply Permanent PDF Redaction
    redact = tc.post(
        f"/api/documents/{doc_id}/redact",
        json={"target_format": "pdf", "replacement_text": "[REDACTED]"},
        headers=headers,
    )
    assert redact.status_code == 200
    red_data = redact.json()
    assert red_data["verified_unrecoverable"] is True

    # Download redacted PDF and verify via PyMuPDF that sensitive content cannot be extracted
    dl = tc.get(f"/api/documents/{doc_id}/redactions/{red_data['id']}/download", headers=headers)
    assert dl.status_code == 200
    with fitz.open(stream=dl.content, filetype="pdf") as redacted_pdf:
        extracted = "\n".join(page.get_text("text") for page in redacted_pdf)
    assert "rahul.sharma@example.com" not in extracted
    assert "ABCDE1234F" not in extracted
    assert "4567 8901 2345" not in extracted
    assert "123456789012" not in extracted
    assert "Annual engineering conference schedule." in extracted

    # DOCX redaction unrecoverability test
    docx_bytes = _make_sample_docx_bytes(sensitive_lines)
    up_docx = tc.post(
        "/api/documents/upload",
        files={
            "file": (
                "hr_file.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=headers,
    )
    assert up_docx.status_code == 201
    docx_id = up_docx.json()["id"]
    assert tc.post(f"/api/documents/{docx_id}/scan", headers=headers).status_code == 200

    red_docx = tc.post(
        f"/api/documents/{docx_id}/redact",
        json={"target_format": "docx", "replacement_text": "[REDACTED]"},
        headers=headers,
    )
    assert red_docx.status_code == 200
    assert red_docx.json()["verified_unrecoverable"] is True

    dl_docx = tc.get(
        f"/api/documents/{docx_id}/redactions/{red_docx.json()['id']}/download",
        headers=headers,
    )
    assert dl_docx.status_code == 200
    parsed_docx = DocxDocument(io.BytesIO(dl_docx.content))
    docx_text = "\n".join(p.text for p in parsed_docx.paragraphs)
    assert "rahul.sharma@example.com" not in docx_text
    assert "ABCDE1234F" not in docx_text
    assert "Annual engineering conference schedule." in docx_text


def test_aes256_encryption_decryption_and_error_handling(client):
    tc, _ = client
    headers, _ = _register_and_login(tc, "enc@example.com", "enctester", "Enc Tester")

    secret_payload = b"Top Secret Financial Statement: Routing 021000021, Account 9988776655."
    up = tc.post(
        "/api/documents/upload",
        files={"file": ("secret_notes.txt", secret_payload, "text/plain")},
        headers=headers,
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Encrypt with password
    enc = tc.post(
        f"/api/encryption/{doc_id}/encrypt",
        json={"password": "StrongDocPassword!9"},
        headers=headers,
    )
    assert enc.status_code == 200
    assert enc.json()["algorithm"] == "AES-256-GCM"
    assert enc.json()["password_protected"] is True

    # Encrypted download (.enc) does NOT contain plaintext
    dl_enc = tc.get(f"/api/encryption/{doc_id}/download-encrypted", headers=headers)
    assert dl_enc.status_code == 200
    assert b"Top Secret Financial Statement" not in dl_enc.content

    # Plaintext download blocked while encrypted
    blocked_dl = tc.get(f"/api/documents/{doc_id}/download", headers=headers)
    assert blocked_dl.status_code == 400

    # Wrong decryption password fails with 403
    wrong_dec = tc.post(
        f"/api/encryption/{doc_id}/decrypt",
        json={"password": "WrongPassword", "persist_decrypted": False},
        headers=headers,
    )
    assert wrong_dec.status_code == 403

    # Correct password decrypts identically
    ok_dec = tc.post(
        f"/api/encryption/{doc_id}/decrypt",
        json={"password": "StrongDocPassword!9", "persist_decrypted": False},
        headers=headers,
    )
    assert ok_dec.status_code == 200
    assert ok_dec.content == secret_payload

    # Restore decrypted file to vault
    restore = tc.post(
        f"/api/encryption/{doc_id}/decrypt",
        json={"password": "StrongDocPassword!9", "persist_decrypted": True},
        headers=headers,
    )
    assert restore.status_code == 200
    assert restore.json()["is_encrypted"] is False


def test_secure_sharing_permissions_revocation_audit_and_chatbot(client):
    tc, SessionLocal = client
    owner_headers, _ = _register_and_login(tc, "owner@example.com", "owner", "Doc Owner")
    peer_headers, _ = _register_and_login(tc, "peer@example.com", "peer", "Doc Peer")

    up = tc.post(
        "/api/documents/upload",
        files={"file": ("shared_plan.txt", b"Confidential Strategy: Email cfo@corp.com", "text/plain")},
        headers=owner_headers,
    )
    doc_id = up.json()["id"]

    # Peer cannot directly access owner's document
    assert tc.get(f"/api/documents/{doc_id}", headers=peer_headers).status_code == 403

    # Create read-only share for peer
    share_res = tc.post(
        "/api/sharing",
        json={
            "document_id": doc_id,
            "shared_with_email": "peer@example.com",
            "permission_level": "read",
            "expires_in_hours": 12,
        },
        headers=owner_headers,
    )
    assert share_res.status_code == 201
    token = share_res.json()["share_token"]
    share_id = share_res.json()["id"]

    # Peer can view via token, but download is denied (403)
    view_res = tc.get(f"/api/sharing/access/{token}", headers=peer_headers)
    assert view_res.status_code == 200
    assert "cfo@corp.com" in view_res.json()["document"]["preview_text"]

    dl_denied = tc.get(f"/api/sharing/access/{token}/download", headers=peer_headers)
    assert dl_denied.status_code == 403

    # Revoke share -> access immediately blocked
    rev = tc.post(f"/api/sharing/{share_id}/revoke", headers=owner_headers)
    assert rev.status_code == 200
    assert tc.get(f"/api/sharing/access/{token}", headers=peer_headers).status_code == 403

    # Chatbot local rule-based fallback works honestly without pretending LLM API
    chat_status = tc.get("/api/chat/status", headers=owner_headers)
    assert chat_status.status_code == 200
    assert chat_status.json()["configured"] is False

    chat_msg = tc.post(
        "/api/chat/message",
        json={"message": "Explain AES-256 encryption", "document_id": doc_id},
        headers=owner_headers,
    )
    assert chat_msg.status_code == 200
    assert chat_msg.json()["is_fallback"] is True

    # Audit logs recorded and user dashboard uses real counts
    logs = tc.get("/api/audit-logs", headers=owner_headers)
    assert logs.status_code == 200
    actions = {l["action"] for l in logs.json()}
    assert "DOCUMENT_UPLOAD" in actions
    assert "DOCUMENT_SHARE_CREATED" in actions
    assert "DOCUMENT_SHARE_REVOKED" in actions

    dash = tc.get("/api/dashboard/summary", headers=owner_headers)
    assert dash.status_code == 200
    assert dash.json()["stats"]["total_documents"] == 1


def test_image_upload_and_ocr_pipeline(client):
    tc, _ = client
    headers, _ = _register_and_login(tc, "ocr@example.com", "ocrtester", "OCR Tester")

    # Generate valid PNG image
    img = Image.new("RGB", (600, 180), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((30, 50), "Contact: ocr.user@example.com", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    up = tc.post(
        "/api/documents/upload",
        files={"file": ("scan_card.png", buf.getvalue(), "image/png")},
        headers=headers,
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    scan = tc.post(f"/api/documents/{doc_id}/scan", headers=headers)
    assert scan.status_code == 200
    assert "ocr" in scan.json()["scan_engine"].lower() or "tesseract" in scan.json()["scan_engine"].lower()
