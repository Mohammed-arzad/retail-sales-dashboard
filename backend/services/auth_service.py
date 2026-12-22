"""Authentication logic: login with lockout, sessions (JWT jti), password reset."""
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import models
from ..config import get_settings
from ..security import (DUMMY_HASH, create_access_token, hash_password, hash_token, new_reset_token, utcnow,
                        verify_password)
from . import email_service, user_service

settings = get_settings()
INVALID = HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect e-mail or password",
                        headers={"WWW-Authenticate": "Bearer"})


def aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def authenticate(db: Session, email: str, password: str) -> models.User:
    user = user_service.get_by_email(db, email)
    if user is None:
        verify_password(password, DUMMY_HASH)  # equalise timing, avoid user enumeration
        raise INVALID
    locked = aware(user.locked_until)
    if locked and locked > utcnow():
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many failed attempts. Try again later or reset your password.")
    if not verify_password(password, user.hashed_password):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.max_failed_logins:
            user.locked_until = utcnow() + timedelta(minutes=settings.lockout_minutes)
            user.failed_login_attempts = 0
        db.commit()
        raise INVALID
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been deactivated")
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = utcnow()
    db.commit()
    return user


def issue_session(db: Session, user: models.User, request: Request | None, remember: bool) -> tuple[str, int]:
    minutes = settings.remember_me_expire_minutes if remember else settings.access_token_expire_minutes
    token, jti, expires_at = create_access_token(user.id, user.role_name, timedelta(minutes=minutes))
    db.add(models.UserSession(
        id=jti, user_id=user.id, expires_at=expires_at,
        user_agent=(request.headers.get("user-agent", "")[:255] if request else None),
        ip_address=(request.client.host if request and request.client else None)))
    db.commit()
    return token, minutes * 60


def revoke_session(db: Session, session_id: str) -> None:
    db.execute(update(models.UserSession).where(models.UserSession.id == session_id,
                                                models.UserSession.revoked_at.is_(None))
               .values(revoked_at=utcnow()))
    db.commit()


def revoke_all_sessions(db: Session, user_id: int, except_id: str | None = None) -> None:
    q = update(models.UserSession).where(models.UserSession.user_id == user_id,
                                         models.UserSession.revoked_at.is_(None))
    if except_id:
        q = q.where(models.UserSession.id != except_id)
    db.execute(q.values(revoked_at=utcnow()))
    db.commit()


def active_sessions(db: Session, user_id: int) -> list[models.UserSession]:
    return list(db.scalars(select(models.UserSession).where(
        models.UserSession.user_id == user_id, models.UserSession.revoked_at.is_(None),
        models.UserSession.expires_at > utcnow()).order_by(models.UserSession.created_at.desc())))


def request_password_reset(db: Session, email: str) -> str | None:
    """Creates a single-use token. Returns the raw token (only used for dev exposure); sends e-mail if user exists."""
    user = user_service.get_by_email(db, email)
    if user is None or not user.is_active:
        return None
    db.execute(update(models.PasswordResetToken).where(models.PasswordResetToken.user_id == user.id,
                                                       models.PasswordResetToken.used_at.is_(None))
               .values(used_at=utcnow()))  # invalidate older tokens
    raw, hashed = new_reset_token()
    db.add(models.PasswordResetToken(user_id=user.id, token_hash=hashed,
                                     expires_at=utcnow() + timedelta(minutes=settings.reset_token_expire_minutes)))
    db.commit()
    email_service.send_password_reset(user.email, raw)
    return raw


def reset_password(db: Session, raw_token: str, new_password: str) -> None:
    row = db.scalar(select(models.PasswordResetToken).where(models.PasswordResetToken.token_hash == hash_token(raw_token)))
    if row is None or row.used_at is not None or aware(row.expires_at) < utcnow():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link is invalid or has expired")
    user = db.get(models.User, row.user_id)
    user.hashed_password = hash_password(new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    row.used_at = utcnow()
    db.commit()
    revoke_all_sessions(db, user.id)  # force re-login everywhere


def bootstrap_admin(db: Session) -> None:
    """Create the first admin from ADMIN_EMAIL / ADMIN_PASSWORD (env) if no admin exists."""
    if not (settings.admin_email and settings.admin_password):
        return
    if db.scalar(select(models.User.id).join(models.Role).where(models.Role.name == "admin").limit(1)):
        return
    from ..schemas import validate_password_strength
    validate_password_strength(settings.admin_password)
    user_service.create_user(db, email=settings.admin_email, full_name=settings.admin_name,
                             password=settings.admin_password, role="admin")
