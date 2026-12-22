from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import require_admin
from ..database import get_db
from ..security import utcnow

router = APIRouter(prefix="/admin", tags=["Admin"], dependencies=[Depends(require_admin)])


def _count(db: Session, model) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


@router.get("/stats", response_model=schemas.AdminStats)
def stats(db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=30)
    revenue = db.scalar(select(func.coalesce(func.sum(models.Order.total_amount), 0))
                        .where(models.Order.status.in_(("Delivered", "Pending"))))
    by_status = dict(db.execute(select(models.Order.status, func.count()).group_by(models.Order.status)).all())
    day = func.date(models.User.created_at)
    signups = [{"day": str(d), "signups": n} for d, n in db.execute(
        select(day, func.count()).where(models.User.created_at >= since).group_by(day).order_by(day)).all()]
    return schemas.AdminStats(
        users=_count(db, models.User),
        admins=db.scalar(select(func.count()).select_from(models.User).join(models.Role)
                         .where(models.Role.name == "admin")) or 0,
        customers=_count(db, models.Customer), products=_count(db, models.Product), orders=_count(db, models.Order),
        sales_records=_count(db, models.SalesRecord), payments=_count(db, models.Payment), revenue=revenue,
        new_users_30d=db.scalar(select(func.count()).select_from(models.User).where(models.User.created_at >= since)) or 0,
        orders_by_status=by_status, signups_by_day=signups)
