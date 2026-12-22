from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import models, schemas
from ..auth import get_current_user, require_admin
from ..database import get_db
from ..services import dataset_service, order_service
from .utils import PageParams, get_or_404, paginate

router = APIRouter(prefix="/orders", tags=["Orders"])


def _own_order(db: Session, user: models.User, order_id: int) -> models.Order:
    order = db.scalar(select(models.Order).options(selectinload(models.Order.items), selectinload(models.Order.payments))
                      .where(models.Order.id == order_id))
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    if user.role_name != "admin" and not (user.customer and order.customer_id == user.customer.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")  # don't reveal other users' orders
    return order


@router.get("", response_model=schemas.Page[schemas.OrderOut])
def list_orders(status_: schemas.OrderStatus | None = None, customer_id: int | None = None, country: str | None = None,
                date_from: date | None = None, date_to: date | None = None, invoice: str | None = None,
                p: PageParams = Depends(), user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Admins see all orders; customers see only their own."""
    stmt = select(models.Order).order_by(models.Order.order_date.desc(), models.Order.id.desc())
    if user.role_name != "admin":
        if user.customer is None:
            return {"items": [], "total": 0, "page": p.page, "page_size": p.page_size}
        stmt = stmt.where(models.Order.customer_id == user.customer.id)
    elif customer_id:
        stmt = stmt.where(models.Order.customer_id == customer_id)
    if status_:
        stmt = stmt.where(models.Order.status == status_)
    if country:
        stmt = stmt.where(models.Order.country == country)
    if date_from:
        stmt = stmt.where(models.Order.order_date >= date_from)
    if date_to:
        stmt = stmt.where(models.Order.order_date < date_to.fromordinal(date_to.toordinal() + 1))
    if invoice:
        stmt = stmt.where(models.Order.invoice_no.ilike(f"%{invoice.strip()}%"))
    return paginate(db, stmt, p)


@router.get("/{order_id}", response_model=schemas.OrderDetail)
def get_order(order_id: int, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _own_order(db, user, order_id)


@router.post("", response_model=schemas.OrderDetail, status_code=status.HTTP_201_CREATED)
def create_order(body: schemas.OrderCreate, user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """Admins can create any order. Customers can only place **Pending** orders for themselves."""
    is_admin = user.role_name == "admin"
    if not is_admin and user.customer is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No customer record linked to this account")
    order = order_service.create_order(db, body, user.customer, body.status if is_admin else "Pending",
                                       force_customer=not is_admin)
    dataset_service.invalidate()
    return _own_order(db, user, order.id)


@router.put("/{order_id}", response_model=schemas.OrderOut, dependencies=[Depends(require_admin)])
def replace_order(order_id: int, body: schemas.OrderUpdate, db: Session = Depends(get_db)):
    order = get_or_404(db, models.Order, order_id, "Order")
    if body.customer_id and not db.get(models.Customer, body.customer_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "customer_id does not exist")
    for k, v in body.model_dump().items():
        setattr(order, k, v.replace(tzinfo=None) if k == "order_date" else v)
    db.commit()
    dataset_service.invalidate()
    return order


@router.patch("/{order_id}", response_model=schemas.OrderOut, dependencies=[Depends(require_admin)])
def patch_order(order_id: int, body: schemas.OrderPatch, db: Session = Depends(get_db)):
    order = get_or_404(db, models.Order, order_id, "Order")
    data = body.model_dump(exclude_unset=True)
    if data.get("customer_id") and not db.get(models.Customer, data["customer_id"]):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "customer_id does not exist")
    for k, v in data.items():
        setattr(order, k, v.replace(tzinfo=None) if k == "order_date" and v else v)
    db.commit()
    dataset_service.invalidate()
    return order


@router.delete("/{order_id}", response_model=schemas.Message, dependencies=[Depends(require_admin)])
def delete_order(order_id: int, db: Session = Depends(get_db)):
    order = get_or_404(db, models.Order, order_id, "Order")
    db.delete(order)  # cascades to its sales records and payments
    db.commit()
    dataset_service.invalidate()
    return {"message": "Order deleted"}
