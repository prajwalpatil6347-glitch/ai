from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    username = Column(String(100), unique=True, nullable=False, index=True)
    full_name = Column(String(150), nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="user", index=True)  # 'admin' or 'user'
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    theme_preference = Column(String(20), nullable=False, default="dark")
    custom_sensitive_patterns = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    last_login_at = Column(DateTime(timezone=True), nullable=True)

    documents = relationship("Document", back_populates="owner", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="user", cascade="all, delete-orphan")
    chat_messages = relationship("ChatHistory", back_populates="user", cascade="all, delete-orphan")
    reset_tokens = relationship("PasswordResetToken", back_populates="user", cascade="all, delete-orphan")


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False, unique=True)
    file_path = Column(String(500), nullable=False)
    file_type = Column(String(20), nullable=False, index=True)
    mime_type = Column(String(120), nullable=False)
    file_size = Column(Integer, nullable=False)
    sha256_hash = Column(String(64), nullable=False, index=True)
    extracted_text = Column(Text, nullable=True)
    page_count = Column(Integer, nullable=False, default=1)
    is_encrypted = Column(Boolean, nullable=False, default=False, index=True)
    is_scanned = Column(Boolean, nullable=False, default=False, index=True)
    is_redacted = Column(Boolean, nullable=False, default=False, index=True)
    current_version = Column(Integer, nullable=False, default=1)
    risk_score = Column(Float, nullable=True)
    risk_level = Column(String(20), nullable=True, index=True)
    status = Column(String(40), nullable=False, default="uploaded")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    owner = relationship("User", back_populates="documents")
    versions = relationship("DocumentVersion", back_populates="document", cascade="all, delete-orphan")
    scans = relationship("DocumentScan", back_populates="document", cascade="all, delete-orphan")
    entities = relationship("SensitiveEntity", back_populates="document", cascade="all, delete-orphan")
    redactions = relationship("RedactionRecord", back_populates="document", cascade="all, delete-orphan")
    encryptions = relationship("EncryptionRecord", back_populates="document", cascade="all, delete-orphan")
    shares = relationship("SharingPermission", back_populates="document", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_documents_owner_created", "owner_id", "created_at"),
    )


class DocumentVersion(Base):
    __tablename__ = "document_versions"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number = Column(Integer, nullable=False)
    stored_filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_size = Column(Integer, nullable=False)
    sha256_hash = Column(String(64), nullable=False)
    action_type = Column(String(50), nullable=False)
    notes = Column(String(500), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    document = relationship("Document", back_populates="versions")


class DocumentScan(Base):
    __tablename__ = "document_scans"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    scanned_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    scan_engine = Column(String(120), nullable=False, default="spaCy + Pattern Engine")
    entity_count = Column(Integer, nullable=False, default=0)
    risk_score = Column(Float, nullable=False, default=0.0)
    risk_level = Column(String(20), nullable=False, default="Low")
    score_breakdown = Column(JSON, nullable=False, default=dict)
    confidential_sections = Column(JSON, nullable=False, default=list)
    recommendations = Column(JSON, nullable=False, default=list)
    report_summary = Column(Text, nullable=False, default="")
    accuracy_disclaimer = Column(
        String(500),
        nullable=False,
        default=(
            "Automated AI/NLP detection assists privacy review but is not 100% accurate. "
            "Human verification is recommended before publishing or sharing sensitive files."
        ),
    )
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    document = relationship("Document", back_populates="scans")
    entities = relationship("SensitiveEntity", back_populates="scan", cascade="all, delete-orphan")


class SensitiveEntity(Base):
    __tablename__ = "sensitive_entities"

    id = Column(Integer, primary_key=True, index=True)
    scan_id = Column(Integer, ForeignKey("document_scans.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(60), nullable=False, index=True)
    original_value = Column(Text, nullable=False)
    masked_value = Column(String(255), nullable=False)
    confidence_score = Column(Float, nullable=True)
    page_number = Column(Integer, nullable=False, default=1)
    start_offset = Column(Integer, nullable=False, default=0)
    end_offset = Column(Integer, nullable=False, default=0)
    line_number = Column(Integer, nullable=False, default=1)
    context_snippet = Column(Text, nullable=True)
    detection_source = Column(String(50), nullable=False, default="regex")
    bbox = Column(JSON, nullable=True)
    review_status = Column(String(30), nullable=False, default="pending")  # pending, confirmed, false_positive, redacted
    is_selected_for_redaction = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    scan = relationship("DocumentScan", back_populates="entities")
    document = relationship("Document", back_populates="entities")


class RedactionRecord(Base):
    __tablename__ = "redaction_records"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    scan_id = Column(Integer, ForeignKey("document_scans.id", ondelete="SET NULL"), nullable=True)
    redacted_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    redaction_mode = Column(String(30), nullable=False, default="auto")
    redacted_items_count = Column(Integer, nullable=False, default=0)
    target_format = Column(String(20), nullable=False)
    output_filename = Column(String(255), nullable=False)
    output_file_path = Column(String(500), nullable=False)
    verified_unrecoverable = Column(Boolean, nullable=False, default=True)
    pages_processed = Column(Integer, nullable=False, default=1)
    verification_details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    document = relationship("Document", back_populates="redactions")


class EncryptionRecord(Base):
    __tablename__ = "encryption_records"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    encrypted_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    algorithm = Column(String(40), nullable=False, default="AES-256-GCM")
    key_wrap_method = Column(String(60), nullable=False, default="MASTER_KEY_WRAP")
    salt = Column(String(128), nullable=False)
    wrapped_dek = Column(Text, nullable=False)
    dek_nonce = Column(String(64), nullable=False)
    data_nonce = Column(String(64), nullable=False)
    password_protected = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    encrypted_file_path = Column(String(500), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    decrypted_at = Column(DateTime(timezone=True), nullable=True)

    document = relationship("Document", back_populates="encryptions")


class SharingPermission(Base):
    __tablename__ = "sharing_permissions"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    shared_by = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    shared_with_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    shared_with_email = Column(String(255), nullable=True, index=True)
    share_token_hash = Column(String(128), nullable=False, unique=True, index=True)
    permission_level = Column(String(20), nullable=False, default="read")  # 'read' | 'download'
    expires_at = Column(DateTime(timezone=True), nullable=False)
    is_revoked = Column(Boolean, nullable=False, default=False, index=True)
    access_count = Column(Integer, nullable=False, default=0)
    last_accessed_at = Column(DateTime(timezone=True), nullable=True)
    access_history = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    document = relationship("Document", back_populates="shares")


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    category = Column(String(40), nullable=False, default="system", index=True)
    severity = Column(String(20), nullable=False, default="info")
    is_read = Column(Boolean, nullable=False, default=False, index=True)
    related_document_id = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    user = relationship("User", back_populates="notifications")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    user_email = Column(String(255), nullable=True)
    action = Column(String(80), nullable=False, index=True)
    resource_type = Column(String(50), nullable=False, default="system")
    resource_id = Column(String(100), nullable=True)
    status = Column(String(20), nullable=False, default="success", index=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(300), nullable=True)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class ChatHistory(Base):
    __tablename__ = "chat_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True)
    session_id = Column(String(80), nullable=False, default="default", index=True)
    role = Column(String(20), nullable=False)  # 'user' | 'assistant'
    message = Column(Text, nullable=False)
    provider_used = Column(String(60), nullable=True)
    is_fallback = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    user = relationship("User", back_populates="chat_messages")


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    user = relationship("User", back_populates="reset_tokens")
