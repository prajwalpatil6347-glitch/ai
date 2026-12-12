# AI-Based Smart Privacy Document Protector

A full-stack, production-ready cybersecurity and AI privacy platform built with **React + Vite + Tailwind CSS** and **Python + FastAPI + SQLAlchemy + PyMuPDF + spaCy + AES-256-GCM**.

---

## Core Capabilities

1. **Authentication & RBAC** (`backend/app/api/auth.py`, `backend/app/security/`):
   - Registration, login, logout, forgot-password, single-use token reset, profile updates, password change.
   - Argon2 password hashing (`argon2-cffi`), JWT access + refresh tokens, session expiration, and `user`/`admin` roles.
2. **AI Document Analysis & OCR** (`backend/app/ai/extractor.py`, `backend/app/ai/detector.py`):
   - Supports PDF, DOCX, TXT, and images (PNG, JPG, JPEG, TIFF, BMP, WEBP).
   - PyMuPDF text extraction with automatic OCR fallback for scanned PDFs/images (`pytesseract` when Tesseract is installed, plus `rapidocr-onnxruntime` fallback).
   - Multi-engine PII detection: spaCy NER (`en_core_web_sm`), optional Hugging Face Transformers NER (`ENABLE_HF_NER=true`), regex + Verhoeff/Luhn checksum detectors (emails, phones, Aadhaar-like, PAN-like, SSN, credit/debit cards, bank accounts/IFSC/IBAN, passports, addresses, secrets), confidential keywords, and user-defined custom patterns.
   - Displays confidence scores where supported by the model and includes manual review/correction + explicit accuracy disclaimer (automated detection is not 100% accurate).
3. **Permanent Smart Redaction** (`backend/app/ai/redactor.py`):
   - Uses PyMuPDF `add_redact_annot()` + `apply_redactions()` to **permanently strip** underlying glyphs/content streams (not black box overlays), scrubs metadata, and re-verifies the exported PDF/DOCX/TXT contains zero recoverable sensitive terms.
4. **AES-256-GCM Document Encryption** (`backend/app/security/encryption.py`):
   - Generates a random 256-bit Data Encryption Key (DEK) per document, encrypts with `AESGCM`, and wraps the DEK using `PBKDF2-HMAC-SHA256` (310,000 iterations) + `HKDF` with the server's `MASTER_ENCRYPTION_KEY`.
   - Encrypted containers are stored outside the public web directory in `storage/encrypted/`.
5. **Explainable Privacy Risk Scanner** (`backend/app/ai/risk_engine.py`):
   - Computes a transparent 0–100 risk score (`Low`, `Medium`, `High`, `Critical`) with exact formula breakdown, category weights, combination exposure, confidential section density, encryption penalty, and redaction mitigation.
6. **AI Privacy Chatbot** (`backend/app/api/chatbot.py`):
   - Supports live **OpenAI**, **Google Gemini**, or **OpenAI-compatible** APIs via environment variables (`LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL`).
   - When no API key is configured, clearly notifies the user and runs a transparent local rule-based assistant.
7. **Secure Document Vault, Expiring Sharing, Notifications, Audit Logs & Admin Console**:
   - Search, filter, sort, rename, delete, and version history.
   - Authenticated expiring share links (`read` or `download`), instant revocation, and access history.
   - Immutable audit logs and role-protected admin governance dashboard.

---

## Project Structure

```text
.
├── backend/
│   ├── alembic/                  # Database migrations (SQLite & PostgreSQL)
│   ├── alembic.ini
│   └── app/
│       ├── ai/                   # Text extraction, OCR, PII detector, risk engine, permanent redactor
│       ├── api/                  # FastAPI routers (auth, documents, encryption, sharing, chat, admin, etc.)
│       ├── database/             # SQLAlchemy session, init_db, admin seed CLI
│       ├── models/               # 12 relational SQLAlchemy models
│       ├── schemas/              # Pydantic v2 validation schemas
│       ├── security/             # Argon2, JWT, AES-256-GCM, magic-byte file validator, audit logger
│       ├── services/             # Access control helpers
│       ├── config.py
│       └── main.py
├── frontend/
│   └── src/
│       ├── components/           # Shared badges, modals, skeletons, empty states
│       ├── context/              # AuthContext, ToastContext
│       ├── layouts/              # Responsive cybersecurity sidebar & top bar
│       ├── pages/                # All 16 full-featured application pages
│       ├── services/             # Axios client with automatic JWT refresh
│       └── test/                 # Vitest + React Testing Library tests
├── storage/                      # Vault, encrypted (.enc), redacted, temporary (outside web root)
├── tests/backend/                # Pytest end-to-end & security test suite
├── .env.example
├── requirements.txt
└── README.md
```

---

## Installation & Local Setup (Windows 10 / 11)

### 1. Configure Environment Variables

Copy `.env.example` to `.env` in the project root:

```powershell
Copy-Item .env.example .env
```

Generate strong cryptographic secrets and set them in `.env`:

```powershell
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python -c "import os, base64; print('MASTER_ENCRYPTION_KEY=' + base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

### 2. Backend Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m spacy download en_core_web_sm
```

Run database migrations (SQLite default, or set `DATABASE_URL` in `.env` for PostgreSQL):

```powershell
cd backend
alembic upgrade head
```

Optional — Create an Administrator account via CLI:

```powershell
cd backend
python -m app.database.seed --email admin@example.com --username sysadmin --full-name "Security Admin" --password "AdminPassword123!"
```

Start the FastAPI backend:

```powershell
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Frontend Setup

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** in your browser. Vite proxies `/api/*` requests directly to `http://127.0.0.1:8000`.

---

## Optional AI & OCR Configuration

### AI Privacy Chatbot (LLM API)
To enable live LLM responses instead of the local rule-based assistant, configure `.env`:

- **OpenAI**:
  ```env
  LLM_PROVIDER=openai
  LLM_API_KEY=sk-...
  LLM_MODEL=gpt-4o-mini
  ```
- **Google Gemini**:
  ```env
  LLM_PROVIDER=gemini
  LLM_API_KEY=AIza...
  LLM_MODEL=gemini-2.0-flash
  ```

### Tesseract OCR (Windows)
Install Tesseract OCR for Windows (e.g., `C:\Program Files\Tesseract-OCR\tesseract.exe`). If it is not on your system `PATH`, set `TESSERACT_CMD` in `.env`. When Tesseract is not installed, `rapidocr-onnxruntime` is used as a built-in OCR fallback (`ENABLE_OCR_FALLBACK=true`).

### Hugging Face Transformers NER (Optional)
Install `transformers` and `torch`, then set `ENABLE_HF_NER=true` and `HF_NER_MODEL=dslim/bert-base-NER` in `.env`.

---

## Running Automated Tests

**Backend Tests (`pytest`):**
```powershell
pytest tests/backend/test_full_platform.py -v
```

**Frontend Tests (`vitest`) & Production Build:**
```powershell
cd frontend
npm test
npm run build
```

---

## Quick Launch on Any Laptop (Windows, macOS, Linux)

### Option A: 1-Command Single-Server Launch (Works on Localhost & LAN)
The FastAPI backend serves the built React app directly on port `8000` so you only need one command:

- **Windows**:
  ```powershell
  .\start.ps1
  ```
- **macOS / Linux**:
  ```bash
  chmod +x start.sh
  ./start.sh
  ```
Then open `http://127.0.0.1:8000` on your laptop (or `http://<your-lan-ip>:8000` from another laptop on the same Wi-Fi).

### Option B: Permanent Public Link (Deploy to Any Laptop Anywhere)
This repository includes a production `Dockerfile` and `render.yaml` Blueprint. Deploy directly from GitHub to get a permanent `https://...` link:

- **1-Click Render Deploy**: `https://render.com/deploy?repo=https://github.com/prajwalpatil6347-glitch/ai`

---

## PostgreSQL & Production Deployment Notes

1. Set `APP_ENV=production`, `DEBUG=false`, and a strong PostgreSQL URL in `.env`:
   ```env
   DATABASE_URL=postgresql+psycopg2://postgres:password@localhost:5432/privacy_protector
   ```
2. Run `alembic upgrade head` inside `backend/`.
3. Build the frontend (`cd frontend; npm run build`) and serve `frontend/dist/` behind Nginx or Caddy with HTTPS, proxying `/api` to Uvicorn/Gunicorn (`uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4`).
4. Ensure `storage/` remains outside the web server's static root and back up `MASTER_ENCRYPTION_KEY` securely—without it, encrypted documents cannot be unwrapped.

---

## Troubleshooting

- **Port 8000 or 5173 already in use**: Stop conflicting processes or adjust `--port` / `vite.config.js`.
- **spaCy model missing**: Run `python -m spacy download en_core_web_sm`.
- **OCR returns empty text on an image**: Verify image resolution/contrast or install Tesseract OCR and set `TESSERACT_CMD` in `.env`.
- **Decryption fails with 403**: Ensure you entered the exact password used during encryption and that `MASTER_ENCRYPTION_KEY` has not changed since encrypting.
