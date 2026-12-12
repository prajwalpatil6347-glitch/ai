import os
from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "AI-Based Smart Privacy Document Protector"
    APP_ENV: str = "development"
    DEBUG: bool = True

    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'storage' / 'privacy_protector.db').as_posix()}"

    JWT_SECRET_KEY: str = "dev-only-ephemeral-secret-key-replace-in-env-32bytes"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 1440

    MASTER_ENCRYPTION_KEY: str = "dev-only-master-wrapping-key-replace-in-env-file"

    STORAGE_DIR: str = str(BASE_DIR / "storage")
    ENCRYPTED_STORAGE_DIR: str = str(BASE_DIR / "storage" / "encrypted")
    TEMP_STORAGE_DIR: str = str(BASE_DIR / "storage" / "temporary")
    VAULT_STORAGE_DIR: str = str(BASE_DIR / "storage" / "vault")
    REDACTED_STORAGE_DIR: str = str(BASE_DIR / "storage" / "redacted")

    MAX_UPLOAD_SIZE_MB: int = 25
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    TESSERACT_CMD: str = ""
    ENABLE_OCR_FALLBACK: bool = True

    ENABLE_HF_NER: bool = False
    HF_NER_MODEL: str = "dslim/bert-base-NER"

    LLM_PROVIDER: str = ""
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "gpt-4o-mini"
    LLM_BASE_URL: str = ""

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    def ensure_directories(self) -> None:
        for attr in (
            "STORAGE_DIR",
            "ENCRYPTED_STORAGE_DIR",
            "TEMP_STORAGE_DIR",
            "VAULT_STORAGE_DIR",
            "REDACTED_STORAGE_DIR",
        ):
            p = Path(getattr(self, attr))
            if not p.is_absolute():
                p = (BASE_DIR / p).resolve()
                setattr(self, attr, str(p))
            os.makedirs(p, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.DATABASE_URL.startswith("sqlite:///./"):
        rel = settings.DATABASE_URL.replace("sqlite:///./", "", 1)
        settings.DATABASE_URL = f"sqlite:///{(BASE_DIR / rel).resolve().as_posix()}"
    settings.ensure_directories()
    return settings
