from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user, require_admin
from ..database import get_db
from ..services import dataset_service
from ..services.order_service import money, recalc_total
from .utils import PageParams, get_or_404, paginate

router = APIRouter(prefix="/sales", tags=["Sales records"])


@router.get("/dataset", summary="Flat sales dataset for the dashboard (gzip-compressed CSV)")
def dataset(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Every authenticated user can load the analytics dataset. Customer ids are pseudonymised for non-admins."""
    payload = dataset_service.build_gz(db, pseudonymize=user.role_name != "admin")
    return Response(payload, media_type="application/gzip", headers={"Cache-Control": "private, max-age=60"})


@router.get("/summary", summary="Headline KPIs computed in the database")
def summary(date_from: date | None = None, date_to: date | None = None, user: models.User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    q = (select(func.coalesce(func.sum(models.SalesRecord.amount), 0), func.count(func.distinct(models.Order.id)),
                func.count(func.distinct(models.Order.customer_id)))
         .join(models.Order, models.Order.id == models.SalesRecord.order_id)
         .where(models.Order.status.in_(("Delivered", "Pending"))))
    if date_from:
        q = q.where(models.SalesRecord.sold_at >= date_from)
    if date_to:
        q = q.where(models.SalesRecord.sold_at < date_to.fromordinal(date_to.toordinal() + 1))
    revenue, orders, customers = db.execute(q).one()
    return {"revenue": revenue, "orders": orders, "customers": customers,
            "avg_order_value": (revenue / orders) if orders else 0}


# ---------- CRUD on individual sales records (admin) ----------
@router.get("", response_model=schemas.Page[schemas.SalesRecordOut], dependencies=[Depends(require_admin)])
def list_sales(order_id: int | None = None, product_id: int | None = None, date_from: date | None = None,
               date_to: date | None = None, p: PageParams = Depends(), db: Session = Depends(get_db)):
    stmt = select(models.SalesRecord).order_by(models.SalesRecord.id.desc())
    if order_id:
        stmt = stmt.where(models.SalesRecord.order_id == order_id)
    if product_id:
        stmt = stmt.where(models.SalesRecord.product_id == product_id)
    if date_from:
        stmt = stmt.where(models.SalesRecord.sold_at >= date_from)
    if date_to:
        stmt = stmt.where(models.SalesRecord.sold_at < date_to.fromordinal(date_to.toordinal() + 1))
    return paginate(db, stmt, p)


@router.get("/{record_id}", response_model=schemas.SalesRecordOut, dependencies=[Depends(require_admin)])
def get_sale(record_id: int, db: Session = Depends(get_db)):
    return get_or_404(db, models.SalesRecord, record_id, "Sales record")


def _check_product(db: Session, product_id: int) -> models.Product:
    product = db.get(models.Product, product_id)
    if product is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "product_id does not exist")
    return product


@router.post("", response_model=schemas.SalesRecordOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_admin)])
def create_sale(body: schemas.SalesRecordCreate, db: Session = Depends(get_db)):
    order = get_or_404(db, models.Order, body.order_id, "Order")
    product = _check_product(db, body.product_id)
    price = body.unit_price if body.unit_price is not None else product.unit_price
    rec = models.SalesRecord(order_id=order.id, product_id=product.id, quantity=body.quantity, unit_price=price,
                             amount=money(price * body.quantity),
                             sold_at=(body.sold_at or order.order_date).replace(tzinfo=None))
    db.add(rec)
    recalc_total(db, order)
    db.commit()
    dataset_service.invalidate()
    return rec


@router.put("/{record_id}", response_model=schemas.SalesRecordOut, dependencies=[Depends(require_admin)])
def replace_sale(record_id: int, body: schemas.SalesRecordUpdate, db: Session = Depends(get_db)):
    rec = get_or_404(db, models.SalesRecord, record_id, "Sales record")
    _check_product(db, body.product_id)
    rec.product_id, rec.quantity, rec.unit_price = body.product_id, body.quantity, body.unit_price
    rec.amount, rec.sold_at = money(body.unit_price * body.quantity), body.sold_at.replace(tzinfo=None)
    recalc_total(db, rec.order)
    db.commit()
    dataset_service.invalidate()
    return rec


@router.patch("/{record_id}", response_model=schemas.SalesRecordOut, dependencies=[Depends(require_admin)])
def patch_sale(record_id: int, body: schemas.SalesRecordPatch, db: Session = Depends(get_db)):
    rec = get_or_404(db, models.SalesRecord, record_id, "Sales record")
    data = body.model_dump(exclude_unset=True)
    if "product_id" in data and data["product_id"] is not None:
        _check_product(db, data["product_id"])
    for k, v in data.items():
        if v is not None:
            setattr(rec, k, v.replace(tzinfo=None) if k == "sold_at" else v)
    rec.amount = money(rec.unit_price * rec.quantity)
    recalc_total(db, rec.order)
    db.commit()
    dataset_service.invalidate()
    return rec


@router.delete("/{record_id}", response_model=schemas.Message, dependencies=[Depends(require_admin)])
def delete_sale(record_id: int, db: Session = Depends(get_db)):
    rec = get_or_404(db, models.SalesRecord, record_id, "Sales record")
    order = rec.order
    db.delete(rec)
    recalc_total(db, order)
    db.commit()
    dataset_service.invalidate()
    return {"message": "Sales record deleted"}
