from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import AuthContext, get_auth_context
from ..config import get_settings
from ..database import get_db
from ..security import hash_password, verify_password
from ..services import auth_service, user_service

router = APIRouter(prefix="/auth", tags=["Authentication"])
settings = get_settings()


@router.post("/register", response_model=schemas.UserOut, status_code=status.HTTP_201_CREATED)
def register(body: schemas.RegisterRequest, db: Session = Depends(get_db)):
    """Public sign-up. Always creates a **customer** account (the role cannot be chosen by the caller)."""
    return user_service.create_user(db, email=body.email, full_name=body.full_name, password=body.password,
                                    role="customer")


@router.post("/login", response_model=schemas.TokenResponse)
def login(body: schemas.LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = auth_service.authenticate(db, body.email, body.password)
    token, expires_in = auth_service.issue_session(db, user, request, body.remember_me)
    return schemas.TokenResponse(access_token=token, expires_in=expires_in, user=schemas.UserOut.model_validate(user))


@router.post("/token", include_in_schema=True, summary="OAuth2 form login (used by the Swagger 'Authorize' button)")
def token_form(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = auth_service.authenticate(db, form.username, form.password)
    token, _ = auth_service.issue_session(db, user, request, False)
    return {"access_token": token, "token_type": "bearer"}


@router.post("/logout", response_model=schemas.Message)
def logout(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)):
    """Revokes the current session server-side, so the token stops working immediately."""
    auth_service.revoke_session(db, ctx.session.id)
    return {"message": "Signed out"}


@router.post("/logout-all", response_model=schemas.Message)
def logout_all(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)):
    auth_service.revoke_all_sessions(db, ctx.user.id)
    return {"message": "Signed out of all devices"}


@router.get("/me", response_model=schemas.UserOut)
def me(ctx: AuthContext = Depends(get_auth_context)):
    return ctx.user


@router.get("/sessions", response_model=list[schemas.SessionOut])
def list_sessions(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)):
    rows = auth_service.active_sessions(db, ctx.user.id)
    return [schemas.SessionOut(id=s.id, created_at=s.created_at, expires_at=s.expires_at, user_agent=s.user_agent,
                               ip_address=s.ip_address, current=(s.id == ctx.session.id)) for s in rows]


@router.delete("/sessions/{session_id}", response_model=schemas.Message)
def revoke_one(session_id: str, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)):
    s = db.get(models.UserSession, session_id)
    if s is None or s.user_id != ctx.user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    auth_service.revoke_session(db, session_id)
    return {"message": "Session revoked"}


@router.post("/forgot-password", response_model=schemas.ForgotPasswordResponse)
def forgot_password(body: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)):
    """Always answers the same way, whether or not the e-mail exists (prevents account enumeration)."""
    raw = auth_service.request_password_reset(db, body.email)
    resp = schemas.ForgotPasswordResponse(message="If an account exists for that e-mail, a reset link has been sent.")
    if raw and settings.expose_reset_token and not settings.is_production:
        resp.dev_reset_token = raw
    return resp


@router.post("/reset-password", response_model=schemas.Message)
def reset_password(body: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    auth_service.reset_password(db, body.token, body.new_password)
    return {"message": "Password updated. Please sign in with your new password."}


@router.post("/change-password", response_model=schemas.Message)
def change_password(body: schemas.ChangePasswordRequest, ctx: AuthContext = Depends(get_auth_context),
                    db: Session = Depends(get_db)):
    if not verify_password(body.current_password, ctx.user.hashed_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    ctx.user.hashed_password = hash_password(body.new_password)
    db.commit()
    auth_service.revoke_all_sessions(db, ctx.user.id, except_id=ctx.session.id)  # other devices must sign in again
    return {"message": "Password changed"}
