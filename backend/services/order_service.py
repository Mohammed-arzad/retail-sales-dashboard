"""Order / sales-record business logic."""
import secrets
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models, schemas

CENT = Decimal("0.01")


def money(v: Decimal | float) -> Decimal:
    return Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


def recalc_total(db: Session, order: models.Order) -> None:
    db.flush()
    total = db.scalar(select(func.coalesce(func.sum(models.SalesRecord.amount), 0))
                      .where(models.SalesRecord.order_id == order.id))
    order.total_amount = money(total)


def new_invoice_no() -> str:
    return f"WEB-{datetime.utcnow():%y%m%d%H%M%S}-{secrets.token_hex(2).upper()}"


def create_order(db: Session, body: schemas.OrderCreate, customer: models.Customer | None,
                 status_: str, force_customer: bool) -> models.Order:
    invoice = body.invoice_no or new_invoice_no()
    if db.scalar(select(models.Order.id).where(models.Order.invoice_no == invoice)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An order with this invoice number already exists")
    customer_id = customer.id if force_customer and customer else body.customer_id
    if customer_id and not db.get(models.Customer, customer_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "customer_id does not exist")
    order_date = body.order_date or datetime.utcnow()
    order_date = order_date.replace(tzinfo=None)
    country = body.country or (customer.country if customer else None)
    order = models.Order(invoice_no=invoice, customer_id=customer_id, order_date=order_date, country=country,
                         status=status_)
    db.add(order)
    db.flush()
    for it in body.items:
        product = db.get(models.Product, it.product_id)
        if product is None or not product.is_active:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Product {it.product_id} not found or inactive")
        price = it.unit_price if it.unit_price is not None else product.unit_price
        db.add(models.SalesRecord(order_id=order.id, product_id=product.id, quantity=it.quantity,
                                  unit_price=price, amount=money(price * it.quantity), sold_at=order_date))
    recalc_total(db, order)
    db.commit()
    db.refresh(order)
    return order
