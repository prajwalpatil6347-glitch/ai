from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


# --- Auth & User Schemas ---

class UserRegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not any(c.isupper() for c in v):
            raise ValueError("Password must include at least one uppercase letter.")
        if not any(c.islower() for c in v):
            raise ValueError("Password must include at least one lowercase letter.")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must include at least one digit.")
        return v


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=10)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not any(c.isupper() for c in v) or not any(c.islower() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("Password must include uppercase, lowercase, and numeric characters.")
        return v


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not any(c.isupper() for c in v) or not any(c.islower() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("Password must include uppercase, lowercase, and numeric characters.")
        return v


class CustomPatternItem(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    pattern: str = Field(..., min_length=2, max_length=200)
    is_regex: bool = False
    category: str = Field(default="CUSTOM_PATTERN", max_length=40)


class UserProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    username: Optional[str] = Field(default=None, min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")
    theme_preference: Optional[str] = Field(default=None, pattern=r"^(dark|light)$")
    custom_sensitive_patterns: Optional[List[CustomPatternItem]] = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    username: str
    full_name: str
    role: str
    is_active: bool
    theme_preference: str
    custom_sensitive_patterns: List[Dict[str, Any]] = []
    created_at: datetime
    last_login_at: Optional[datetime] = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserOut


class RefreshTokenRequest(BaseModel):
    refresh_token: str


# --- Document & Vault Schemas ---

class DocumentRenameRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)


class DocumentVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    version_number: int
    stored_filename: str
    file_size: int
    sha256_hash: str
    action_type: str
    notes: Optional[str] = None
    created_at: datetime


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    title: str
    original_filename: str
    file_type: str
    mime_type: str
    file_size: int
    sha256_hash: str
    page_count: int
    is_encrypted: bool
    is_scanned: bool
    is_redacted: bool
    current_version: int
    risk_score: Optional[float] = None
    risk_level: Optional[str] = None
    status: str
    created_at: datetime
    updated_at: datetime


class DocumentDetailOut(DocumentOut):
    extracted_text: Optional[str] = None
    versions: List[DocumentVersionOut] = []


# --- AI Analysis & Risk Scanner Schemas ---

class SensitiveEntityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    scan_id: int
    document_id: int
    category: str
    original_value: str
    masked_value: str
    confidence_score: Optional[float] = None
    page_number: int
    start_offset: int
    end_offset: int
    line_number: int
    context_snippet: Optional[str] = None
    detection_source: str
    bbox: Optional[List[float]] = None
    review_status: str
    is_selected_for_redaction: bool


class EntityReviewUpdateRequest(BaseModel):
    review_status: Optional[str] = Field(default=None, pattern=r"^(pending|confirmed|false_positive|redacted)$")
    is_selected_for_redaction: Optional[bool] = None
    category: Optional[str] = Field(default=None, min_length=2, max_length=60)


class ManualEntityCreateRequest(BaseModel):
    category: str = Field(..., min_length=2, max_length=60)
    original_value: str = Field(..., min_length=1, max_length=500)
    page_number: int = Field(default=1, ge=1)
    start_offset: int = Field(default=0, ge=0)
    end_offset: int = Field(default=0, ge=0)


class DocumentScanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    scan_engine: str
    entity_count: int
    risk_score: float
    risk_level: str
    score_breakdown: Dict[str, Any]
    confidential_sections: List[Dict[str, Any]]
    recommendations: List[str]
    report_summary: str
    accuracy_disclaimer: str
    created_at: datetime
    entities: List[SensitiveEntityOut] = []


# --- Redaction Schemas ---

class RedactionApplyRequest(BaseModel):
    entity_ids: Optional[List[int]] = None
    manual_terms: List[str] = Field(default_factory=list)
    categories: Optional[List[str]] = None
    target_format: str = Field(default="pdf", pattern=r"^(pdf|docx|txt)$")
    replacement_text: str = Field(default="[REDACTED]", min_length=1, max_length=40)
    replacement_style: str = Field(default="redacted_text", pattern=r"^(redacted_text|black_box)$")


class AutoRedactRequest(BaseModel):
    categories: Optional[List[str]] = None
    entity_ids: Optional[List[int]] = None
    manual_terms: List[str] = Field(default_factory=list)
    replacement_text: str = Field(default="[REDACTED]", min_length=1, max_length=40)
    replacement_style: str = Field(default="black_box", pattern=r"^(redacted_text|black_box)$")
    target_format: str = Field(default="pdf", pattern=r"^(pdf|docx|txt)$")
    rescan: bool = False


class RedactionRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    scan_id: Optional[int] = None
    redaction_mode: str
    redacted_items_count: int
    target_format: str
    output_filename: str
    verified_unrecoverable: bool
    pages_processed: int = 1
    verification_details: Dict[str, Any] = {}
    created_at: datetime


# --- Encryption Schemas ---

class EncryptDocumentRequest(BaseModel):
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)


class DecryptDocumentRequest(BaseModel):
    password: Optional[str] = None
    persist_decrypted: bool = False


class EncryptionRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    algorithm: str
    key_wrap_method: str
    password_protected: bool
    is_active: bool
    created_at: datetime
    decrypted_at: Optional[datetime] = None


# --- Sharing Schemas ---

class ShareCreateRequest(BaseModel):
    document_id: int
    shared_with_email: Optional[EmailStr] = None
    permission_level: str = Field(default="read", pattern=r"^(read|download)$")
    expires_in_hours: int = Field(default=24, ge=1, le=720)


class ShareOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    shared_by: int
    shared_with_user_id: Optional[int] = None
    shared_with_email: Optional[str] = None
    permission_level: str
    expires_at: datetime
    is_revoked: bool
    access_count: int
    last_accessed_at: Optional[datetime] = None
    access_history: List[Dict[str, Any]] = []
    created_at: datetime


# --- Chatbot Schemas ---

class ChatMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    document_id: Optional[int] = None
    session_id: str = Field(default="default", min_length=1, max_length=80)


class ChatHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    document_id: Optional[int] = None
    session_id: str
    role: str
    message: str
    provider_used: Optional[str] = None
    is_fallback: bool
    created_at: datetime


# --- Notification & Audit Log Schemas ---

class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    title: str
    message: str
    category: str
    severity: str
    is_read: bool
    related_document_id: Optional[int] = None
    created_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: Optional[int] = None
    user_email: Optional[str] = None
    action: str
    resource_type: str
    resource_id: Optional[str] = None
    status: str
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    details: Dict[str, Any] = {}
    created_at: datetime


# --- Admin Schemas ---

class AdminUserStatusUpdate(BaseModel):
    is_active: bool
    role: Optional[str] = Field(default=None, pattern=r"^(user|admin)$")
