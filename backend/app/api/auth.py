from datetime import datetime, timedelta, timezone
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.session import get_db
from app.models.models import PasswordResetToken, User
from app.schemas.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    RefreshTokenRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserLoginRequest,
    UserOut,
    UserProfileUpdateRequest,
    UserRegisterRequest,
)
from app.security import (
    create_access_token,
    create_notification,
    create_refresh_token,
    decode_token,
    get_current_user,
    hash_password,
    hash_token,
    log_audit,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest, request: Request, db: Session = Depends(get_db)):
    email_norm = payload.email.strip().lower()
    username_norm = payload.username.strip()

    if db.query(User).filter(User.email == email_norm).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    if db.query(User).filter(User.username == username_norm).first():
        raise HTTPException(status_code=409, detail="This username is already taken.")

    user = User(
        email=email_norm,
        username=username_norm,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role="user",
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    log_audit(
        db,
        action="USER_REGISTER",
        user=user,
        resource_type="user",
        resource_id=user.id,
        status="success",
        request=request,
    )
    create_notification(
        db,
        user_id=user.id,
        title="Welcome to Privacy Document Protector",
        message="Your account is active. Upload a document to run AI PII detection, redaction, and AES-256 encryption.",
        category="auth",
        severity="success",
    )

    settings = get_settings()
    return TokenResponse(
        access_token=create_access_token(user.id, user.email, user.role),
        refresh_token=create_refresh_token(user.id),
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserOut.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: UserLoginRequest, request: Request, db: Session = Depends(get_db)):
    email_norm = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email_norm).first()

    if not user or not verify_password(payload.password, user.password_hash):
        log_audit(
            db,
            action="USER_LOGIN_FAILED",
            user=user,
            user_email=email_norm,
            resource_type="auth",
            status="failure",
            request=request,
            details={"reason": "Invalid credentials"},
        )
        if user:
            create_notification(
                db,
                user_id=user.id,
                title="Failed Login Attempt",
                message="A failed login attempt was detected on your account. If this was not you, change your password immediately.",
                category="auth",
                severity="warning",
            )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    if not user.is_active:
        log_audit(
            db,
            action="USER_LOGIN_BLOCKED",
            user=user,
            resource_type="auth",
            status="denied",
            request=request,
            details={"reason": "Account deactivated"},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is deactivated. Contact an administrator.",
        )

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)

    log_audit(
        db,
        action="USER_LOGIN",
        user=user,
        resource_type="auth",
        resource_id=user.id,
        status="success",
        request=request,
    )

    settings = get_settings()
    return TokenResponse(
        access_token=create_access_token(user.id, user.email, user.role),
        refresh_token=create_refresh_token(user.id),
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserOut.model_validate(user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_session(payload: RefreshTokenRequest, db: Session = Depends(get_db)):
    decoded = decode_token(payload.refresh_token)
    if decoded.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid refresh token.")
    user = db.query(User).filter(User.id == int(decoded["sub"])).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User unavailable or inactive.")
    settings = get_settings()
    return TokenResponse(
        access_token=create_access_token(user.id, user.email, user.role),
        refresh_token=create_refresh_token(user.id),
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserOut.model_validate(user),
    )


@router.post("/logout")
def logout(request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    log_audit(
        db,
        action="USER_LOGOUT",
        user=current_user,
        resource_type="auth",
        resource_id=current_user.id,
        status="success",
        request=request,
    )
    return {"message": "Logged out successfully."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    email_norm = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email_norm).first()

    response = {
        "message": "If an account exists for that email, a password reset token has been generated."
    }

    if user and user.is_active:
        raw_token = secrets.token_urlsafe(32)
        reset_entry = PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
            used=False,
        )
        db.add(reset_entry)
        db.commit()

        log_audit(
            db,
            action="PASSWORD_RESET_REQUESTED",
            user=user,
            resource_type="auth",
            resource_id=user.id,
            status="success",
            request=request,
        )

        settings = get_settings()
        if settings.APP_ENV == "development" or settings.DEBUG:
            response["dev_reset_token"] = raw_token
            response["dev_notice"] = (
                "Local development mode: no SMTP server is configured, so the single-use reset token is returned directly for verification."
            )

    return response


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    token_digest = hash_token(payload.token.strip())
    token_row = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_digest, PasswordResetToken.used.is_(False))
        .first()
    )
    if not token_row:
        raise HTTPException(status_code=400, detail="Invalid or already used reset token.")

    now = datetime.now(timezone.utc)
    expires_at = token_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < now:
        raise HTTPException(status_code=400, detail="Reset token has expired. Request a new one.")

    user = db.query(User).filter(User.id == token_row.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Associated user not found.")

    user.password_hash = hash_password(payload.new_password)
    token_row.used = True
    db.commit()

    log_audit(
        db,
        action="PASSWORD_RESET_COMPLETED",
        user=user,
        resource_type="auth",
        resource_id=user.id,
        status="success",
        request=request,
    )
    create_notification(
        db,
        user_id=user.id,
        title="Password Reset Successful",
        message="Your account password was reset successfully.",
        category="auth",
        severity="info",
    )
    return {"message": "Password has been reset successfully. You may now log in."}


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return UserOut.model_validate(current_user)


@router.put("/profile", response_model=UserOut)
def update_profile(
    payload: UserProfileUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.username and payload.username.strip() != current_user.username:
        existing = db.query(User).filter(User.username == payload.username.strip(), User.id != current_user.id).first()
        if existing:
            raise HTTPException(status_code=409, detail="Username is already in use.")
        current_user.username = payload.username.strip()

    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.theme_preference is not None:
        current_user.theme_preference = payload.theme_preference
    if payload.custom_sensitive_patterns is not None:
        current_user.custom_sensitive_patterns = [item.model_dump() for item in payload.custom_sensitive_patterns]

    db.commit()
    db.refresh(current_user)

    log_audit(
        db,
        action="PROFILE_UPDATED",
        user=current_user,
        resource_type="user",
        resource_id=current_user.id,
        status="success",
        request=request,
    )
    return UserOut.model_validate(current_user)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        log_audit(
            db,
            action="PASSWORD_CHANGE_FAILED",
            user=current_user,
            resource_type="auth",
            resource_id=current_user.id,
            status="failure",
            request=request,
        )
        raise HTTPException(status_code=400, detail="Current password is incorrect.")

    current_user.password_hash = hash_password(payload.new_password)
    db.commit()

    log_audit(
        db,
        action="PASSWORD_CHANGED",
        user=current_user,
        resource_type="auth",
        resource_id=current_user.id,
        status="success",
        request=request,
    )
    create_notification(
        db,
        user_id=current_user.id,
        title="Password Changed",
        message="Your account password was updated.",
        category="auth",
        severity="info",
    )
    return {"message": "Password changed successfully."}
