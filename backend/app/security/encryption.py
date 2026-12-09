import base64
import hashlib
import os
from dataclasses import dataclass
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from app.config import get_settings


@dataclass
class EncryptedEnvelope:
    ciphertext: bytes
    salt_b64: str
    wrapped_dek_b64: str
    dek_nonce_b64: str
    data_nonce_b64: str
    key_wrap_method: str
    password_protected: bool


def _get_master_key_bytes() -> bytes:
    settings = get_settings()
    raw = settings.MASTER_ENCRYPTION_KEY.encode("utf-8")
    # Derive a consistent 32-byte master key via SHA-256
    return hashlib.sha256(raw).digest()


def _derive_wrapping_key(salt: bytes, password: Optional[str]) -> tuple[bytes, str]:
    master_key = _get_master_key_bytes()
    if password:
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=310_000,
        )
        user_key = kdf.derive(password.encode("utf-8"))
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            info=b"privacy-doc-protector-password-wrap-v1",
        )
        return hkdf.derive(user_key + master_key), "PBKDF2-HMAC-SHA256+MASTER_HKDF"
    else:
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            info=b"privacy-doc-protector-master-wrap-v1",
        )
        return hkdf.derive(master_key), "MASTER_HKDF_SHA256"


def encrypt_document_bytes(
    plaintext: bytes,
    document_id: int,
    password: Optional[str] = None,
) -> EncryptedEnvelope:
    """Encrypt raw document bytes with AES-256-GCM using a fresh 256-bit DEK."""
    aad = f"doc:{document_id}:aes256gcm:v1".encode("utf-8")
    dek = os.urandom(32)  # 256-bit random Data Encryption Key
    data_nonce = os.urandom(12)  # 96-bit GCM nonce
    dek_nonce = os.urandom(12)
    salt = os.urandom(16)

    ciphertext = AESGCM(dek).encrypt(data_nonce, plaintext, aad)

    wrapping_key, wrap_method = _derive_wrapping_key(salt, password)
    wrapped_dek = AESGCM(wrapping_key).encrypt(dek_nonce, dek, aad)

    return EncryptedEnvelope(
        ciphertext=ciphertext,
        salt_b64=base64.b64encode(salt).decode("ascii"),
        wrapped_dek_b64=base64.b64encode(wrapped_dek).decode("ascii"),
        dek_nonce_b64=base64.b64encode(dek_nonce).decode("ascii"),
        data_nonce_b64=base64.b64encode(data_nonce).decode("ascii"),
        key_wrap_method=wrap_method,
        password_protected=bool(password),
    )


def decrypt_document_bytes(
    ciphertext: bytes,
    document_id: int,
    salt_b64: str,
    wrapped_dek_b64: str,
    dek_nonce_b64: str,
    data_nonce_b64: str,
    password_protected: bool,
    password: Optional[str] = None,
) -> bytes:
    """Authenticate and decrypt AES-256-GCM document bytes."""
    if password_protected and not password:
        raise ValueError("A decryption password is required for this document.")

    aad = f"doc:{document_id}:aes256gcm:v1".encode("utf-8")
    salt = base64.b64decode(salt_b64)
    wrapped_dek = base64.b64decode(wrapped_dek_b64)
    dek_nonce = base64.b64decode(dek_nonce_b64)
    data_nonce = base64.b64decode(data_nonce_b64)

    wrapping_key, _ = _derive_wrapping_key(salt, password if password_protected else None)

    try:
        dek = AESGCM(wrapping_key).decrypt(dek_nonce, wrapped_dek, aad)
        plaintext = AESGCM(dek).decrypt(data_nonce, ciphertext, aad)
        return plaintext
    except InvalidTag as exc:
        raise ValueError("Decryption failed: invalid password or tampered ciphertext.") from exc
