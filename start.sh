#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [ ! -f ".env" ]; then
  cp .env.example .env
fi

if [ ! -d "frontend/node_modules" ]; then
  (cd frontend && npm install)
fi

if [ ! -f "frontend/dist/index.html" ]; then
  (cd frontend && npm run build)
fi

cd backend
alembic upgrade head
echo "=============================================================="
echo " AI-Based Smart Privacy Document Protector"
echo " Open: http://127.0.0.1:8000"
echo "=============================================================="
exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
