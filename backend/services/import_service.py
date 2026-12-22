"""Bulk-load the retail CSV into PostgreSQL (products, customers, orders, sales_records, optional demo payments)."""
import logging
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from .. import models
from .categories import categorize

log = logging.getLogger("arzadzz.import")
CHUNK = 20_000
COUNTRY_FIX = {"EIRE": "Ireland", "RSA": "South Africa", "USA": "United States", "Czech Republic": "Czechia"}


def _chunks(rows: list[dict]):
    for i in range(0, len(rows), CHUNK):
        yield rows[i:i + CHUNK]


def import_csv(db: Session, path: str | Path, *, reset: bool = False, simulate_payments: bool = False,
               limit: int | None = None) -> dict:
    has_data = db.scalar(select(func.count()).select_from(models.SalesRecord))
    if has_data and not reset:
        raise RuntimeError("sales_records is not empty. Re-run with --reset to replace the imported data.")
    if reset:
        for model in (models.SalesRecord, models.Payment, models.Order, models.Product):
            db.execute(delete(model))
        db.execute(delete(models.Customer).where(models.Customer.user_id.is_(None)))
        db.commit()

    log.info("Reading %s", path)
    df = pd.read_csv(path, encoding="latin1", nrows=limit)
    df = df[df["UnitPrice"] > 0].copy()
    df["InvoiceNo"] = df["InvoiceNo"].astype(str)
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"], format="mixed")
    df["Description"] = df["Description"].fillna("UNKNOWN").str.strip().str.upper().str.slice(0, 255)
    df["StockCode"] = df["StockCode"].astype(str).str.strip().str.slice(0, 30)
    df["Country"] = df["Country"].replace(COUNTRY_FIX).str.slice(0, 80)
    df["Amount"] = (df["Quantity"] * df["UnitPrice"]).round(2)

    # ---- products ----
    g = df.groupby("StockCode")
    desc = g["Description"].agg(lambda s: s.mode().iat[0])
    price = g["UnitPrice"].median().round(2)
    products = [{"stock_code": sc, "description": desc[sc], "category": categorize(desc[sc]),
                 "unit_price": float(price[sc]), "is_active": True} for sc in desc.index]
    for part in _chunks(products):
        db.execute(insert(models.Product), part)
    db.commit()
    product_id = dict(db.execute(select(models.Product.stock_code, models.Product.id)).all())

    # ---- customers ----
    known = df.dropna(subset=["CustomerID"]).copy()
    known["CustomerID"] = known["CustomerID"].astype(int)
    country = known.groupby("CustomerID")["Country"].agg(lambda s: s.mode().iat[0])
    customers = [{"customer_code": int(cid), "country": c} for cid, c in country.items()]
    for part in _chunks(customers):
        db.execute(insert(models.Customer), part)
    db.commit()
    customer_id = dict(db.execute(select(models.Customer.customer_code, models.Customer.id)
                                  .where(models.Customer.customer_code.is_not(None))).all())

    # ---- orders ----
    og = df.groupby("InvoiceNo")
    first = og.agg(order_date=("InvoiceDate", "min"), country=("Country", "first"), cust=("CustomerID", "first"),
                   total=("Amount", "sum"))
    orders = []
    for inv, r in first.iterrows():
        cid = None if pd.isna(r["cust"]) else customer_id.get(int(r["cust"]))
        orders.append({"invoice_no": inv[:30], "customer_id": cid, "order_date": r["order_date"].to_pydatetime(),
                       "country": r["country"], "status": "Cancelled" if inv.startswith("C") else "Delivered",
                       "total_amount": round(float(r["total"]), 2)})
    for part in _chunks(orders):
        db.execute(insert(models.Order), part)
    db.commit()
    order_id = dict(db.execute(select(models.Order.invoice_no, models.Order.id)).all())

    # ---- sales records ----
    rows = [{"order_id": order_id[i[:30]], "product_id": product_id[s], "quantity": int(q), "unit_price": float(u),
             "amount": float(a), "sold_at": t.to_pydatetime()}
            for i, s, q, u, a, t in zip(df["InvoiceNo"], df["StockCode"], df["Quantity"], df["UnitPrice"],
                                        df["Amount"], df["InvoiceDate"])]
    for n, part in enumerate(_chunks(rows), 1):
        db.execute(insert(models.SalesRecord), part)
        log.info("sales_records: %s / %s", min(n * CHUNK, len(rows)), len(rows))
    db.commit()

    # ---- optional demo payments (the CSV has no payment data) ----
    n_pay = 0
    if simulate_payments:
        rng = np.random.RandomState(42)
        methods = ["UPI", "Credit/Debit Card", "Cash on Delivery", "Net Banking"]
        live = [(order_id[i[:30]], float(r["total"]), r["order_date"]) for i, r in first.iterrows()
                if not i.startswith("C")]
        picks = rng.choice(methods, size=len(live), p=[0.35, 0.30, 0.20, 0.15])
        pays = [{"order_id": oid, "method": m, "amount": round(total, 2), "status": "Paid",
                 "paid_at": dt.to_pydatetime()} for (oid, total, dt), m in zip(live, picks)]
        for part in _chunks(pays):
            db.execute(insert(models.Payment), part)
        db.commit()
        n_pay = len(pays)

    return {"products": len(products), "customers": len(customers), "orders": len(orders),
            "sales_records": len(rows), "payments": n_pay}
