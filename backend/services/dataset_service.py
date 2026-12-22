"""Builds the flat sales dataset the Streamlit dashboard consumes (same columns as the original CSV)."""
import gzip
import hashlib
import hmac
import time
from threading import Lock

import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import get_settings

settings = get_settings()
_cache: dict[str, tuple[float, bytes]] = {}
_lock = Lock()
TTL_SECONDS = 300

SQL = text("""
SELECT o.invoice_no AS "InvoiceNo", p.stock_code AS "StockCode", p.description AS "Description",
       s.quantity AS "Quantity", s.sold_at AS "InvoiceDate", CAST(s.unit_price AS FLOAT) AS "UnitPrice",
       COALESCE(c.customer_code, 1000000 + c.id) AS "CustomerID", o.country AS "Country",
       p.category AS "Category", o.status AS "Status", pay.method AS "Payment"
FROM sales_records s
JOIN orders o ON o.id = s.order_id
JOIN products p ON p.id = s.product_id
LEFT JOIN customers c ON c.id = o.customer_id
LEFT JOIN (SELECT order_id, MIN(id) AS pid FROM payments GROUP BY order_id) pm ON pm.order_id = o.id
LEFT JOIN payments pay ON pay.id = pm.pid
ORDER BY s.sold_at
""")


def invalidate() -> None:
    with _lock:
        _cache.clear()


def _pseudonymize(ids: pd.Series) -> pd.Series:
    """Stable, non-reversible replacement of customer ids for non-admin viewers."""
    key = settings.jwt_secret_key.encode()
    mapping = {i: int(hmac.new(key, str(int(i)).encode(), hashlib.sha256).hexdigest()[:8], 16)
               for i in ids.dropna().unique()}
    return ids.map(mapping)


def build_gz(db: Session, pseudonymize: bool) -> bytes:
    key = "anon" if pseudonymize else "full"
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < TTL_SECONDS:
            return hit[1]
    df = pd.read_sql(SQL, db.connection())
    for col in ("Category", "Payment"):  # drop columns that carry no information
        if df[col].isna().all():
            df = df.drop(columns=col)
    if pseudonymize:
        df["CustomerID"] = _pseudonymize(df["CustomerID"])
    payload = gzip.compress(df.to_csv(index=False).encode("utf-8"), compresslevel=3)
    with _lock:
        _cache[key] = (now, payload)
    return payload
