"""User-related business logic."""
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models
from ..security import hash_password

ROLE_DESCRIPTIONS = {"admin": "Full access, user and data management", "customer": "Standard customer account"}


def ensure_roles(db: Session) -> None:
    existing = {r.name for r in db.scalars(select(models.Role))}
    for name, desc in ROLE_DESCRIPTIONS.items():
        if name not in existing:
            db.add(models.Role(name=name, description=desc))
    db.commit()


def get_role(db: Session, name: str) -> models.Role:
    role = db.scalar(select(models.Role).where(models.Role.name == name))
    if role is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown role '{name}'")
    return role


def get_by_email(db: Session, email: str) -> models.User | None:
    return db.scalar(select(models.User).where(func.lower(models.User.email) == email.lower()))


def create_user(db: Session, *, email: str, full_name: str, password: str, role: str = "customer",
                is_active: bool = True) -> models.User:
    email = email.lower()
    if get_by_email(db, email):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this e-mail already exists")
    user = models.User(email=email, full_name=full_name, hashed_password=hash_password(password),
                       role=get_role(db, role), is_active=is_active)
    db.add(user)
    db.flush()
    if role == "customer":  # every customer account gets a linked customer record
        db.add(models.Customer(user_id=user.id, name=full_name, email=email))
    db.commit()
    db.refresh(user)
    return user


def admin_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(models.User).join(models.Role)
                     .where(models.Role.name == "admin", models.User.is_active.is_(True))) or 0


def apply_user_changes(db: Session, user: models.User, data: dict, actor_id: int | None = None) -> models.User:
    """Shared by admin PUT/PATCH and self-service profile updates."""
    if "email" in data and data["email"] is not None:
        email = data["email"].lower()
        other = get_by_email(db, email)
        if other and other.id != user.id:
            raise HTTPException(status.HTTP_409_CONFLICT, "An account with this e-mail already exists")
        user.email = email
        if user.customer:
            user.customer.email = email
    if data.get("full_name") is not None:
        user.full_name = data["full_name"]
        if user.customer:
            user.customer.name = data["full_name"]
    if data.get("password"):
        user.hashed_password = hash_password(data["password"])
    demoting = (data.get("role") and data["role"] != "admin" and user.role_name == "admin") or \
               (data.get("is_active") is False and user.role_name == "admin")
    if demoting and admin_count(db) <= 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot remove the last active administrator")
    if actor_id == user.id and (data.get("role") not in (None, user.role_name) or data.get("is_active") is False):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot change your own role or deactivate yourself")
    if data.get("role"):
        user.role = get_role(db, data["role"])
    if data.get("is_active") is not None:
        user.is_active = data["is_active"]
    db.commit()
    db.refresh(user)
    return user
