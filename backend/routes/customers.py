from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user, require_admin
from ..database import get_db
from ..services import dataset_service
from .utils import PageParams, get_or_404, paginate

router = APIRouter(prefix="/customers", tags=["Customers"])


@router.get("/me", response_model=schemas.CustomerOut)
def my_customer_record(user: models.User = Depends(get_current_user)):
    if user.customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No customer record linked to this account")
    return user.customer


@router.get("", response_model=schemas.Page[schemas.CustomerOut], dependencies=[Depends(require_admin)])
def list_customers(q: str | None = None, country: str | None = None, p: PageParams = Depends(),
                   db: Session = Depends(get_db)):
    stmt = select(models.Customer).order_by(models.Customer.id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(models.Customer.name.ilike(like), models.Customer.email.ilike(like)))
    if country:
        stmt = stmt.where(models.Customer.country == country)
    return paginate(db, stmt, p)


@router.get("/{customer_id}", response_model=schemas.CustomerOut, dependencies=[Depends(require_admin)])
def get_customer(customer_id: int, db: Session = Depends(get_db)):
    return get_or_404(db, models.Customer, customer_id, "Customer")


@router.post("", response_model=schemas.CustomerOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_admin)])
def create_customer(body: schemas.CustomerCreate, db: Session = Depends(get_db)):
    if body.customer_code and db.scalar(select(models.Customer.id).where(models.Customer.customer_code == body.customer_code)):
        raise HTTPException(status.HTTP_409_CONFLICT, "customer_code already exists")
    if body.user_id and not db.get(models.User, body.user_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "user_id does not exist")
    obj = models.Customer(**body.model_dump())
    db.add(obj)
    db.commit()
    return obj


@router.put("/{customer_id}", response_model=schemas.CustomerOut, dependencies=[Depends(require_admin)])
def replace_customer(customer_id: int, body: schemas.CustomerUpdate, db: Session = Depends(get_db)):
    obj = get_or_404(db, models.Customer, customer_id, "Customer")
    for k, v in body.model_dump().items():
        setattr(obj, k, v)
    db.commit()
    dataset_service.invalidate()
    return obj


@router.patch("/{customer_id}", response_model=schemas.CustomerOut, dependencies=[Depends(require_admin)])
def patch_customer(customer_id: int, body: schemas.CustomerBase, db: Session = Depends(get_db)):
    obj = get_or_404(db, models.Customer, customer_id, "Customer")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(obj, k, v)
    db.commit()
    dataset_service.invalidate()
    return obj


@router.delete("/{customer_id}", response_model=schemas.Message, dependencies=[Depends(require_admin)])
def delete_customer(customer_id: int, db: Session = Depends(get_db)):
    obj = get_or_404(db, models.Customer, customer_id, "Customer")
    db.delete(obj)  # orders keep their rows (customer_id becomes NULL)
    db.commit()
    dataset_service.invalidate()
    return {"message": "Customer deleted"}
