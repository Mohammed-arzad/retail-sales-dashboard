from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user, require_admin
from ..database import get_db
from ..security import utcnow
from ..services import dataset_service
from .utils import PageParams, get_or_404, paginate

router = APIRouter(prefix="/payments", tags=["Payments"])


def _visible(db: Session, user: models.User, payment: models.Payment) -> models.Payment:
    if user.role_name != "admin" and not (user.customer and payment.order.customer_id == user.customer.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    return payment


def _stamp(p: models.Payment) -> None:
    p.paid_at = utcnow() if p.status == "Paid" else None


@router.get("", response_model=schemas.Page[schemas.PaymentOut])
def list_payments(method: schemas.PaymentMethod | None = None, status_: schemas.PaymentStatus | None = None,
                  order_id: int | None = None, p: PageParams = Depends(),
                  user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(models.Payment).order_by(models.Payment.id.desc())
    if user.role_name != "admin":
        if user.customer is None:
            return {"items": [], "total": 0, "page": p.page, "page_size": p.page_size}
        stmt = stmt.join(models.Order).where(models.Order.customer_id == user.customer.id)
    if method:
        stmt = stmt.where(models.Payment.method == method)
    if status_:
        stmt = stmt.where(models.Payment.status == status_)
    if order_id:
        stmt = stmt.where(models.Payment.order_id == order_id)
    return paginate(db, stmt, p)


@router.get("/{payment_id}", response_model=schemas.PaymentOut)
def get_payment(payment_id: int, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _visible(db, user, get_or_404(db, models.Payment, payment_id, "Payment"))


@router.post("", response_model=schemas.PaymentOut, status_code=status.HTTP_201_CREATED)
def create_payment(body: schemas.PaymentCreate, user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Admins may record any payment. Customers may only start a **Pending** payment on their own order."""
    order = get_or_404(db, models.Order, body.order_id, "Order")
    data = body.model_dump()
    if user.role_name != "admin":
        if not (user.customer and order.customer_id == user.customer.id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
        data["status"] = "Pending"
    payment = models.Payment(**data)
    _stamp(payment)
    db.add(payment)
    db.commit()
    dataset_service.invalidate()
    return payment


@router.put("/{payment_id}", response_model=schemas.PaymentOut, dependencies=[Depends(require_admin)])
def replace_payment(payment_id: int, body: schemas.PaymentUpdate, db: Session = Depends(get_db)):
    payment = get_or_404(db, models.Payment, payment_id, "Payment")
    for k, v in body.model_dump().items():
        setattr(payment, k, v)
    _stamp(payment)
    db.commit()
    dataset_service.invalidate()
    return payment


@router.patch("/{payment_id}", response_model=schemas.PaymentOut, dependencies=[Depends(require_admin)])
def patch_payment(payment_id: int, body: schemas.PaymentPatch, db: Session = Depends(get_db)):
    payment = get_or_404(db, models.Payment, payment_id, "Payment")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(payment, k, v)
    _stamp(payment)
    db.commit()
    dataset_service.invalidate()
    return payment


@router.delete("/{payment_id}", response_model=schemas.Message, dependencies=[Depends(require_admin)])
def delete_payment(payment_id: int, db: Session = Depends(get_db)):
    db.delete(get_or_404(db, models.Payment, payment_id, "Payment"))
    db.commit()
    dataset_service.invalidate()
    return {"message": "Payment deleted"}
