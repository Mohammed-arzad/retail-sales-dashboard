"""FastAPI dependencies: current user, active session and role-based access control."""
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from . import models
from .database import get_db
from .security import decode_access_token, utcnow
from .services.auth_service import aware

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)


@dataclass
class AuthContext:
    user: models.User
    session: models.UserSession


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


def get_auth_context(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> AuthContext:
    if not token:
        raise _unauthorized()
    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Session expired, please sign in again")
    except jwt.PyJWTError:
        raise _unauthorized("Invalid authentication token")
    session = db.get(models.UserSession, payload["jti"])
    if session is None or session.revoked_at is not None or aware(session.expires_at) <= utcnow():
        raise _unauthorized("Session expired or revoked, please sign in again")
    user = db.get(models.User, int(payload["sub"]))
    if user is None or session.user_id != user.id:
        raise _unauthorized("Invalid authentication token")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been deactivated")
    return AuthContext(user=user, session=session)


def get_current_user(ctx: AuthContext = Depends(get_auth_context)) -> models.User:
    return ctx.user


def require_roles(*roles: str):
    """Role-based access control: `Depends(require_roles("admin"))`."""
    def checker(user: models.User = Depends(get_current_user)) -> models.User:
        if user.role_name not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to perform this action")
        return user
    return checker


require_admin = require_roles("admin")
