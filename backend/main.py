"""FastAPI application entry point.

Run from the project root:  uvicorn backend.main:app --reload
Interactive API docs:       http://localhost:8000/docs
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from . import models  # noqa: F401  (register tables)
from .config import get_settings
from .database import Base, SessionLocal, engine
from .routes import admin, auth, customers, orders, payments, products, sales, users
from .services import auth_service, user_service

settings = get_settings()
log = logging.getLogger("arzadzz")
logging.basicConfig(level=logging.INFO)

TAGS = [
    {"name": "Authentication", "description": "Register, log in/out, sessions and password reset."},
    {"name": "Users", "description": "Own profile (any user) and user administration (admin)."},
    {"name": "Products", "description": "Product catalogue. Read: any user. Write: admin."},
    {"name": "Customers", "description": "Customer records (admin)."},
    {"name": "Orders", "description": "Admins see everything, customers only their own orders."},
    {"name": "Payments", "description": "Payments for orders."},
    {"name": "Sales records", "description": "Order line items and the analytics dataset used by the dashboard."},
    {"name": "Admin", "description": "Platform statistics (admin)."},
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)  # for production schema changes use a migration tool such as Alembic
    with SessionLocal() as db:
        user_service.ensure_roles(db)
        auth_service.bootstrap_admin(db)
    yield


app = FastAPI(title="Arzadzz Retail Sales API", version="1.0.0", lifespan=lifespan, openapi_tags=TAGS,
              description="REST API for the Arzadzz Retail Sales Analytics platform "
                          "(JWT bearer authentication, roles: admin / customer).")

app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Authorization", "Content-Type"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cache-Control", "no-store")
    return response


# ---------- uniform error responses: {"detail": ...} ----------
@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    errors = [{"field": ".".join(str(p) for p in e["loc"] if p not in ("body", "query", "path")),
               "message": e["msg"].removeprefix("Value error, ")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": "Validation failed", "errors": errors})


@app.exception_handler(IntegrityError)
async def integrity_handler(request: Request, exc: IntegrityError):
    log.warning("Integrity error: %s", exc.orig)
    return JSONResponse(status_code=409, content={"detail": "The request conflicts with existing data"})


@app.exception_handler(SQLAlchemyError)
async def db_handler(request: Request, exc: SQLAlchemyError):
    log.exception("Database error")
    return JSONResponse(status_code=503, content={"detail": "Database error, please try again"})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


API = "/api/v1"
for r in (auth.router, users.router, products.router, customers.router, orders.router, payments.router,
          sales.router, admin.router):
    app.include_router(r, prefix=API)


@app.get("/health", tags=["Health"])
def health():
    return {"status": "ok"}
