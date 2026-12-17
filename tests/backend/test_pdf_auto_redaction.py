import io
import fitz
from PIL import Image, ImageDraw, ImageFont


def _register_and_auth(tc, email="autoredact@example.com", username="autoredact"):
    res = tc.post(
        "/api/auth/register",
        json={
            "email": email,
            "username": username,
            "full_name": "Auto Redact Tester",
            "password": "Password123!",
        },
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_multipage_comprehensive_pii_auto_redact_and_metadata_sanitization(client):
    tc, _ = client
    headers = _register_and_auth(tc, "multi@example.com", "multiuser")

    pdf = fitz.open()
    pdf.set_metadata({"author": "Priya Nair", "subject": "ABCDE1234F confidential"})

    # Page 1: Personal Info + Indian Gov IDs + Table-like layout
    p1 = pdf.new_page()
    lines_p1 = [
        "CONFIDENTIAL EMPLOYEE DOSSIER",
        "Full Name: Priya Nair | Gender: Female | DOB: 14/08/1994",
        "Mobile: 9876543210 | Email: priya.nair@gmail.com",
        "Address: 42 MG Road, Sector 14, Bengaluru - 560001",
        "Aadhaar: 4567 8901 2345   |   PAN: ABCDE1234F",
        "Voter ID: XYZ1234567   |   GSTIN: 29ABCDE1234F1Z5",
        "Public Footer: Company Policy Document v1",
    ]
    y = 60
    for ln in lines_p1:
        p1.insert_text((50, y), ln, fontsize=10)
        y += 22

    # Page 2: Financial + Passport + DL + Confidential Credentials
    p2 = pdf.new_page()
    lines_p2 = [
        "BANKING & ACCESS CREDENTIALS",
        "Bank Account No: 98765432101234",
        "IFSC: HDFC0001234 | UPI: priya.nair@okhdfcbank",
        "Card: 4532 1488 0343 6467 | CVV: 842",
        "Passport No: K1234567 | Driving Licence: KA0120180012345",
        "Employee ID: EMP-44210 | MRN: MRN-88921",
        "API Key: sk-proj1234567890abcdefghij12345 | Password: SuperSecret99!",
    ]
    y = 60
    for ln in lines_p2:
        p2.insert_text((50, y), ln, fontsize=10)
        y += 22

    # Page 3: Rotated 90 degrees with PII
    p3 = pdf.new_page()
    p3.insert_text((100, 120), "Rotated Contact: rotated.secret@corp.org | Phone: 9123456789", fontsize=11)
    p3.set_rotation(90)

    pdf_bytes = pdf.tobytes()
    pdf.close()

    up = tc.post(
        "/api/documents/upload",
        files={"file": ("Employee_Details.pdf", pdf_bytes, "application/pdf")},
        headers=headers,
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Inline original PDF preview works
    prev_orig = tc.get(f"/api/documents/{doc_id}/preview-pdf", headers=headers)
    assert prev_orig.status_code == 200
    assert prev_orig.headers["content-type"] == "application/pdf"

    # Run 1-click AUTO DETECT & HIDE ALL SENSITIVE INFORMATION
    auto_res = tc.post(
        f"/api/documents/{doc_id}/auto-redact",
        json={"replacement_style": "black_box", "target_format": "pdf", "rescan": True},
        headers=headers,
    )
    assert auto_res.status_code == 200, auto_res.text
    payload = auto_res.json()

    assert payload["status"] == "completed"
    summary = payload["summary"]
    assert summary["document_name"] == "Employee_Details_PROTECTED.pdf"
    assert summary["pages_processed"] == 3
    assert summary["verification_status"] == "PASSED"
    assert summary["verified_unrecoverable"] is True

    cats = set(summary["category_counts"].keys())
    for expected in ("AADHAAR", "PAN", "EMAIL", "PHONE", "GSTIN", "VOTER_ID", "IFSC", "UPI_ID", "BANK_ACCOUNT"):
        assert expected in cats, f"Missing category {expected} in {cats}"

    # Verify masked_value in scan entities never exposes full Aadhaar/PAN/Email
    for ent in payload["scan"]["entities"]:
        if ent["category"] == "AADHAAR":
            assert "8901" not in ent["masked_value"]
        if ent["category"] == "EMAIL":
            assert ent["masked_value"].startswith("p***@") or "***@" in ent["masked_value"]

    record_id = payload["record"]["id"]

    # Inline redacted PDF preview works
    prev_red = tc.get(f"/api/documents/{doc_id}/redactions/{record_id}/preview", headers=headers)
    assert prev_red.status_code == 200

    # Download protected PDF and independently verify EVERY sensitive item & metadata is permanently gone
    dl = tc.get(f"/api/documents/{doc_id}/redactions/{record_id}/download", headers=headers)
    assert dl.status_code == 200
    assert "Employee_Details_PROTECTED.pdf" in dl.headers.get("content-disposition", "")

    with fitz.open(stream=dl.content, filetype="pdf") as out_pdf:
        assert len(out_pdf) == 3
        meta_str = str(out_pdf.metadata or {}).lower()
        assert "priya nair" not in meta_str
        assert "abcde1234f" not in meta_str

        full_out_text = "\n".join(p.get_text("text") for p in out_pdf)
        sensitive_terms = [
            "priya.nair@gmail.com",
            "4567 8901 2345",
            "ABCDE1234F",
            "9876543210",
            "XYZ1234567",
            "29ABCDE1234F1Z5",
            "HDFC0001234",
            "priya.nair@okhdfcbank",
            "98765432101234",
            "rotated.secret@corp.org",
            "9123456789",
            "SuperSecret99!",
        ]
        for s in sensitive_terms:
            assert s not in full_out_text, f"Sensitive term leaked in output PDF: {s}"
        assert "Company Policy Document v1" in full_out_text


def test_scanned_image_pdf_ocr_detection_and_pixel_redaction(client):
    tc, _ = client
    headers = _register_and_auth(tc, "scanned@example.com", "scanneduser")

    # Create a high-contrast raster image containing sensitive PII (simulating a scanned PDF page)
    img = Image.new("RGB", (1100, 420), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
    except Exception:
        font = ImageFont.load_default()

    draw.text((40, 40), "SCANNED IDENTITY RECORD", fill=(0, 0, 0), font=font)
    draw.text((40, 110), "Email: scan.victim@gmail.com", fill=(0, 0, 0), font=font)
    draw.text((40, 180), "PAN: PQRST6789K", fill=(0, 0, 0), font=font)
    draw.text((40, 250), "Phone: 9811223344", fill=(0, 0, 0), font=font)
    draw.text((40, 320), "Public Header: Approved Form", fill=(0, 0, 0), font=font)

    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")

    # Embed ONLY as an image in a PDF (no text layer!)
    scanned_pdf = fitz.open()
    page = scanned_pdf.new_page(width=595, height=280)
    page.insert_image(fitz.Rect(0, 0, 595, 280), stream=img_buf.getvalue())
    pdf_bytes = scanned_pdf.tobytes()
    scanned_pdf.close()

    up = tc.post(
        "/api/documents/upload",
        files={"file": ("Scanned_Form.pdf", pdf_bytes, "application/pdf")},
        headers=headers,
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Run auto-detect & hide on the scanned PDF
    auto_res = tc.post(
        f"/api/documents/{doc_id}/auto-redact",
        json={"replacement_style": "black_box", "target_format": "pdf", "rescan": True},
        headers=headers,
    )
    assert auto_res.status_code == 200, auto_res.text
    res_data = auto_res.json()

    assert res_data["summary"]["total_detected"] >= 1
    assert res_data["summary"]["verification_status"] == "PASSED"
    assert res_data["summary"]["verified_unrecoverable"] is True

    # Verify OCR on downloaded redacted scanned PDF cannot read back the redacted PII
    rec_id = res_data["record"]["id"]
    dl = tc.get(f"/api/documents/{doc_id}/redactions/{rec_id}/download", headers=headers)
    assert dl.status_code == 200

    from app.ai.extractor import ocr_image_bytes
    with fitz.open(stream=dl.content, filetype="pdf") as out_pdf:
        pix = out_pdf[0].get_pixmap(dpi=200)
        ocr_after, _ = ocr_image_bytes(pix.tobytes("png"))
        assert "PQRST6789K" not in ocr_after
        assert "scan.victim@gmail.com" not in ocr_after
        assert "9811223344" not in ocr_after


def test_signature_image_detection_and_redaction(client):
    tc, _ = client
    headers = _register_and_auth(tc, "sig@example.com", "siguser")

    # Build a PDF with a text block + small signature-like image at the bottom
    sig_img = Image.new("RGB", (240, 70), color=(250, 250, 250))
    draw = ImageDraw.Draw(sig_img)
    draw.line([(20, 50), (90, 20), (150, 55), (210, 25)], fill=(10, 20, 120), width=4)
    sig_buf = io.BytesIO()
    sig_img.save(sig_buf, format="PNG")

    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 100), "Agreement for Email: signer@company.com", fontsize=11)
    page.insert_text((72, 620), "Authorized Signatory Signature:", fontsize=11)
    page.insert_image(fitz.Rect(72, 635, 240, 685), stream=sig_buf.getvalue())
    pdf_bytes = pdf.tobytes()
    pdf.close()

    up = tc.post(
        "/api/documents/upload",
        files={"file": ("Signed_Contract.pdf", pdf_bytes, "application/pdf")},
        headers=headers,
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    scan = tc.post(f"/api/documents/{doc_id}/scan", headers=headers)
    assert scan.status_code == 200
    cats = {e["category"] for e in scan.json()["entities"]}
    assert "EMAIL" in cats
    assert "SIGNATURE_IMAGE" in cats

    auto_res = tc.post(
        f"/api/documents/{doc_id}/auto-redact",
        json={"replacement_style": "black_box", "target_format": "pdf"},
        headers=headers,
    )
    assert auto_res.status_code == 200
    assert auto_res.json()["summary"]["verified_unrecoverable"] is True
