from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user, require_admin
from ..database import get_db
from ..services import dataset_service
from .utils import PageParams, get_or_404, paginate

router = APIRouter(prefix="/products", tags=["Products"])


@router.get("", response_model=schemas.Page[schemas.ProductOut], dependencies=[Depends(get_current_user)])
def list_products(q: str | None = None, category: str | None = None, is_active: bool | None = None,
                  p: PageParams = Depends(), db: Session = Depends(get_db)):
    stmt = select(models.Product).order_by(models.Product.id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(models.Product.description.ilike(like), models.Product.stock_code.ilike(like)))
    if category:
        stmt = stmt.where(models.Product.category == category)
    if is_active is not None:
        stmt = stmt.where(models.Product.is_active == is_active)
    return paginate(db, stmt, p)


@router.get("/{product_id}", response_model=schemas.ProductOut, dependencies=[Depends(get_current_user)])
def get_product(product_id: int, db: Session = Depends(get_db)):
    return get_or_404(db, models.Product, product_id, "Product")


@router.post("", response_model=schemas.ProductOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_admin)])
def create_product(body: schemas.ProductCreate, db: Session = Depends(get_db)):
    if db.scalar(select(models.Product.id).where(models.Product.stock_code == body.stock_code)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A product with this stock code already exists")
    obj = models.Product(**body.model_dump())
    db.add(obj)
    db.commit()
    dataset_service.invalidate()
    return obj


@router.put("/{product_id}", response_model=schemas.ProductOut, dependencies=[Depends(require_admin)])
def replace_product(product_id: int, body: schemas.ProductUpdate, db: Session = Depends(get_db)):
    obj = get_or_404(db, models.Product, product_id, "Product")
    clash = db.scalar(select(models.Product.id).where(models.Product.stock_code == body.stock_code,
                                                      models.Product.id != product_id))
    if clash:
        raise HTTPException(status.HTTP_409_CONFLICT, "A product with this stock code already exists")
    for k, v in body.model_dump().items():
        setattr(obj, k, v)
    db.commit()
    dataset_service.invalidate()
    return obj


@router.patch("/{product_id}", response_model=schemas.ProductOut, dependencies=[Depends(require_admin)])
def patch_product(product_id: int, body: schemas.ProductPatch, db: Session = Depends(get_db)):
    obj = get_or_404(db, models.Product, product_id, "Product")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(obj, k, v)
    db.commit()
    dataset_service.invalidate()
    return obj


@router.delete("/{product_id}", response_model=schemas.Message, dependencies=[Depends(require_admin)])
def delete_product(product_id: int, db: Session = Depends(get_db)):
    obj = get_or_404(db, models.Product, product_id, "Product")
    if db.scalar(select(models.SalesRecord.id).where(models.SalesRecord.product_id == product_id).limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "This product has sales records and cannot be deleted. Mark it inactive instead.")
    db.delete(obj)
    db.commit()
    dataset_service.invalidate()
    return {"message": "Product deleted"}
