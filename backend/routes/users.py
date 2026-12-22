from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user, require_admin
from ..database import get_db
from ..security import verify_password
from ..services import user_service
from .utils import PageParams, get_or_404, paginate

router = APIRouter(prefix="/users", tags=["Users"])


# ---------- self-service profile ----------
@router.get("/me", response_model=schemas.UserOut)
def read_me(user: models.User = Depends(get_current_user)):
    return user


@router.put("/me", response_model=schemas.UserOut)
def replace_me(body: schemas.ProfileUpdate, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_service.apply_user_changes(db, user, body.model_dump())


@router.patch("/me", response_model=schemas.UserOut)
def patch_me(body: schemas.ProfilePatch, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return user_service.apply_user_changes(db, user, body.model_dump(exclude_unset=True))


@router.delete("/me", response_model=schemas.Message)
def delete_me(body: schemas.DeleteAccountRequest, user: models.User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    if not verify_password(body.password, user.hashed_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password is incorrect")
    if user.role_name == "admin" and user_service.admin_count(db) <= 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot delete the last administrator")
    db.delete(user)
    db.commit()
    return {"message": "Account deleted"}


# ---------- administration ----------
@router.get("", response_model=schemas.Page[schemas.UserOut], dependencies=[Depends(require_admin)])
def list_users(q: str | None = None, role: schemas.RoleName | None = None, is_active: bool | None = None,
               p: PageParams = Depends(), db: Session = Depends(get_db)):
    stmt = select(models.User).join(models.Role).order_by(models.User.id)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(models.User.email.ilike(like), models.User.full_name.ilike(like)))
    if role:
        stmt = stmt.where(models.Role.name == role)
    if is_active is not None:
        stmt = stmt.where(models.User.is_active == is_active)
    return paginate(db, stmt, p)


@router.post("", response_model=schemas.UserOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_admin)])
def create_user(body: schemas.UserCreateAdmin, db: Session = Depends(get_db)):
    return user_service.create_user(db, email=body.email, full_name=body.full_name, password=body.password,
                                    role=body.role, is_active=body.is_active)


@router.get("/{user_id}", response_model=schemas.UserOut, dependencies=[Depends(require_admin)])
def get_user(user_id: int, db: Session = Depends(get_db)):
    return get_or_404(db, models.User, user_id, "User")


@router.put("/{user_id}", response_model=schemas.UserOut)
def replace_user(user_id: int, body: schemas.UserUpdateAdmin, admin: models.User = Depends(require_admin),
                 db: Session = Depends(get_db)):
    user = get_or_404(db, models.User, user_id, "User")
    return user_service.apply_user_changes(db, user, body.model_dump(), actor_id=admin.id)


@router.patch("/{user_id}", response_model=schemas.UserOut)
def patch_user(user_id: int, body: schemas.UserPatchAdmin, admin: models.User = Depends(require_admin),
               db: Session = Depends(get_db)):
    user = get_or_404(db, models.User, user_id, "User")
    return user_service.apply_user_changes(db, user, body.model_dump(exclude_unset=True), actor_id=admin.id)


@router.delete("/{user_id}", response_model=schemas.Message)
def delete_user(user_id: int, admin: models.User = Depends(require_admin), db: Session = Depends(get_db)):
    user = get_or_404(db, models.User, user_id, "User")
    if user.id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot delete your own account here")
    if user.role_name == "admin" and user_service.admin_count(db) <= 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot delete the last administrator")
    db.delete(user)
    db.commit()
    return {"message": "User deleted"}
