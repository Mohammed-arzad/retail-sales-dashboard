"""Small helpers shared by route modules."""
from fastapi import HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session


class PageParams:
    def __init__(self, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200)):
        self.page, self.page_size = page, page_size


def paginate(db: Session, stmt, p: PageParams, scalars: bool = True):
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    q = stmt.limit(p.page_size).offset((p.page - 1) * p.page_size)
    items = list(db.scalars(q).unique()) if scalars else list(db.execute(q))
    return {"items": items, "total": total, "page": p.page, "page_size": p.page_size}


def get_or_404(db: Session, model, pk, name: str | None = None):
    obj = db.get(model, pk)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{name or model.__name__} not found")
    return obj
