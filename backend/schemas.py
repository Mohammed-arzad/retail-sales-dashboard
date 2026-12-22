"""Pydantic schemas: request validation and response models."""
import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import (AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator, model_validator)

T = TypeVar("T")

OrderStatus = Literal["Pending", "Delivered", "Cancelled", "Returned"]
PaymentMethod = Literal["UPI", "Credit/Debit Card", "Cash on Delivery", "Net Banking"]
PaymentStatus = Literal["Paid", "Pending", "Failed", "Refunded"]
RoleName = Literal["admin", "customer"]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


def _non_zero(v: int) -> int:
    if v == 0:
        raise ValueError("quantity must not be zero (use a negative number for returns/cancellations)")
    return v


Quantity = Annotated[int, Field(ge=-100000, le=100000), AfterValidator(_non_zero)]

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _clean(v: str) -> str:
    if _CONTROL.search(v):
        raise ValueError("must not contain control characters")
    return v


def validate_password_strength(pw: str) -> str:
    if len(pw.encode("utf-8")) > 72:
        raise ValueError("password must be at most 72 bytes")
    if len(pw) < 8:
        raise ValueError("password must be at least 8 characters")
    if not (re.search(r"[a-z]", pw) and re.search(r"[A-Z]", pw) and re.search(r"\d", pw)):
        raise ValueError("password must contain an upper-case letter, a lower-case letter and a digit")
    return pw


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class Message(BaseModel):
    message: str


# ---------------- auth / users ----------------
class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: Name
    password: str

    @field_validator("full_name")
    @classmethod
    def _n(cls, v): return _clean(v)

    @field_validator("password")
    @classmethod
    def _p(cls, v): return validate_password_strength(v)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    remember_me: bool = False


class UserOut(ORMModel):
    id: int
    email: EmailStr
    full_name: str
    role: str = Field(validation_alias="role_name")
    is_active: bool
    created_at: datetime | None = None
    last_login_at: datetime | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds
    user: UserOut


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ForgotPasswordResponse(BaseModel):
    message: str
    dev_reset_token: str | None = None  # only populated when EXPOSE_RESET_TOKEN=true (development)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _p(cls, v): return validate_password_strength(v)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _p(cls, v): return validate_password_strength(v)


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdate(BaseModel):  # PUT /users/me (all fields required)
    full_name: Name
    email: EmailStr

    @field_validator("full_name")
    @classmethod
    def _n(cls, v): return _clean(v)


class ProfilePatch(BaseModel):  # PATCH /users/me
    full_name: Name | None = None
    email: EmailStr | None = None

    @field_validator("full_name")
    @classmethod
    def _n(cls, v): return _clean(v) if v else v


class UserCreateAdmin(BaseModel):
    email: EmailStr
    full_name: Name
    password: str
    role: RoleName = "customer"
    is_active: bool = True

    @field_validator("password")
    @classmethod
    def _p(cls, v): return validate_password_strength(v)


class UserUpdateAdmin(BaseModel):  # PUT /users/{id}
    email: EmailStr
    full_name: Name
    role: RoleName
    is_active: bool


class UserPatchAdmin(BaseModel):  # PATCH /users/{id}
    email: EmailStr | None = None
    full_name: Name | None = None
    role: RoleName | None = None
    is_active: bool | None = None
    password: str | None = None

    @field_validator("password")
    @classmethod
    def _p(cls, v): return validate_password_strength(v) if v else v


class SessionOut(ORMModel):
    id: str
    created_at: datetime
    expires_at: datetime
    user_agent: str | None = None
    ip_address: str | None = None
    current: bool = False


# ---------------- products ----------------
class ProductBase(BaseModel):
    stock_code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30,
                                                 pattern=r"^[A-Za-z0-9._\- ]+$")]
    description: ShortText
    category: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None
    unit_price: Money
    is_active: bool = True


class ProductCreate(ProductBase):
    pass


class ProductUpdate(ProductBase):  # PUT
    pass


class ProductPatch(BaseModel):
    description: ShortText | None = None
    category: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None
    unit_price: Money | None = None
    is_active: bool | None = None


class ProductOut(ORMModel, ProductBase):
    id: int
    created_at: datetime | None = None


# ---------------- customers ----------------
class CustomerBase(BaseModel):
    name: Name | None = None
    email: EmailStr | None = None
    country: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None


class CustomerCreate(CustomerBase):
    customer_code: int | None = Field(default=None, ge=1)
    user_id: int | None = None


class CustomerUpdate(CustomerBase):  # PUT
    pass


class CustomerOut(ORMModel, CustomerBase):
    id: int
    customer_code: int | None = None
    user_id: int | None = None
    created_at: datetime | None = None


# ---------------- sales records ----------------
class SalesRecordCreate(BaseModel):
    order_id: int
    product_id: int
    quantity: Quantity
    unit_price: Money | None = None  # defaults to the product's current price
    sold_at: datetime | None = None  # defaults to the order date


class SalesRecordUpdate(BaseModel):  # PUT
    product_id: int
    quantity: Quantity
    unit_price: Money
    sold_at: datetime


class SalesRecordPatch(BaseModel):
    product_id: int | None = None
    quantity: Quantity | None = None
    unit_price: Money | None = None
    sold_at: datetime | None = None


class SalesRecordOut(ORMModel):
    id: int
    order_id: int
    product_id: int
    quantity: int
    unit_price: Decimal
    amount: Decimal
    sold_at: datetime


# ---------------- orders ----------------
class OrderItemIn(BaseModel):
    product_id: int
    quantity: Quantity
    unit_price: Money | None = None


class OrderCreate(BaseModel):
    invoice_no: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=30,
                                                 pattern=r"^[A-Za-z0-9\-_]+$")] | None = None
    customer_id: int | None = None
    order_date: datetime | None = None
    country: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    status: OrderStatus = "Pending"
    items: list[OrderItemIn] = Field(min_length=1, max_length=200)


class OrderUpdate(BaseModel):  # PUT (header fields)
    customer_id: int | None
    order_date: datetime
    country: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None
    status: OrderStatus


class OrderPatch(BaseModel):
    customer_id: int | None = None
    order_date: datetime | None = None
    country: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    status: OrderStatus | None = None


class PaymentBase(BaseModel):
    method: PaymentMethod
    amount: Money
    status: PaymentStatus = "Pending"
    transaction_ref: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None


class PaymentCreate(PaymentBase):
    order_id: int


class PaymentUpdate(PaymentBase):  # PUT
    pass


class PaymentPatch(BaseModel):
    method: PaymentMethod | None = None
    amount: Money | None = None
    status: PaymentStatus | None = None
    transaction_ref: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None


class PaymentOut(ORMModel, PaymentBase):
    id: int
    order_id: int
    paid_at: datetime | None = None
    created_at: datetime | None = None


class OrderOut(ORMModel):
    id: int
    invoice_no: str
    customer_id: int | None = None
    order_date: datetime
    country: str | None = None
    status: OrderStatus
    total_amount: Decimal


class OrderDetail(OrderOut):
    items: list[SalesRecordOut] = []
    payments: list[PaymentOut] = []


# ---------------- admin ----------------
class AdminStats(BaseModel):
    users: int
    admins: int
    customers: int
    products: int
    orders: int
    sales_records: int
    payments: int
    revenue: Decimal
    new_users_30d: int
    orders_by_status: dict[str, int]
    signups_by_day: list[dict]
