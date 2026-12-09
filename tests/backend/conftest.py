import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    storage_dir = tmp_path / "storage"
    enc_dir = storage_dir / "encrypted"
    temp_dir = storage_dir / "temporary"
    vault_dir = storage_dir / "vault"
    redacted_dir = storage_dir / "redacted"
    db_file = storage_dir / "test_privacy.db"

    for d in (storage_dir, enc_dir, temp_dir, vault_dir, redacted_dir):
        d.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("ENCRYPTED_STORAGE_DIR", str(enc_dir))
    monkeypatch.setenv("TEMP_STORAGE_DIR", str(temp_dir))
    monkeypatch.setenv("VAULT_STORAGE_DIR", str(vault_dir))
    monkeypatch.setenv("REDACTED_STORAGE_DIR", str(redacted_dir))
    monkeypatch.setenv("JWT_SECRET_KEY", "test-jwt-secret-key-with-more-than-32-chars")
    monkeypatch.setenv("MASTER_ENCRYPTION_KEY", "test-master-encryption-key-32-bytes")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LLM_API_KEY", "")

    from app.config import get_settings
    get_settings.cache_clear()

    # Rebind SQLAlchemy engine to the isolated test DB
    import sqlalchemy
    from sqlalchemy.orm import sessionmaker
    import app.database.session as db_session

    test_engine = sqlalchemy.create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine, future=True)

    monkeypatch.setattr(db_session, "engine", test_engine)
    monkeypatch.setattr(db_session, "SessionLocal", TestSessionLocal)

    from app.models import models  # noqa: F401
    db_session.Base.metadata.create_all(bind=test_engine)

    from app.main import create_app
    app = create_app()

    def override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[db_session.get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client, TestSessionLocal
