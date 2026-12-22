API = "/api/v1"


# ---------------- registration & login ----------------
def test_register_validation_and_duplicates(client):
    bad = client.post(f"{API}/auth/register", json={"email": "not-an-email", "full_name": "A", "password": "weak"})
    assert bad.status_code == 422 and bad.json()["detail"] == "Validation failed"
    ok = {"email": "Bob@Example.com", "full_name": "Bob Builder", "password": "BobPass#2026"}
    r = client.post(f"{API}/auth/register", json=ok)
    assert r.status_code == 201 and r.json()["role"] == "customer" and r.json()["email"] == "bob@example.com"
    assert "password" not in r.text and "hashed" not in r.text
    assert client.post(f"{API}/auth/register", json=ok).status_code == 409
    # a caller cannot choose their own role
    r = client.post(f"{API}/auth/register", json={**ok, "email": "eve@example.com", "role": "admin"})
    assert r.status_code == 201 and r.json()["role"] == "customer"


def test_login_me_and_protected_routes(client, customer):
    assert client.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    me = client.get(f"{API}/auth/me", headers=customer["headers"])
    assert me.status_code == 200 and me.json()["email"] == customer["email"]
    assert client.post(f"{API}/auth/login", json={"email": customer["email"], "password": "Wrong#Pass1"}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "Wrong#Pass1"}).status_code == 401


def test_password_is_hashed_with_bcrypt():
    from sqlalchemy import select
    from backend.database import SessionLocal
    from backend.models import User
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "jane@example.com"))
        assert u.hashed_password.startswith("$2") and "JanePass" not in u.hashed_password


def test_logout_revokes_token(client):
    client.post(f"{API}/auth/register", json={"email": "lou@example.com", "full_name": "Lou Out", "password": "LouPass#2026"})
    tok = client.post(f"{API}/auth/login", json={"email": "lou@example.com", "password": "LouPass#2026"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert client.get(f"{API}/auth/me", headers=h).status_code == 200
    assert client.post(f"{API}/auth/logout", headers=h).status_code == 200
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401  # token no longer valid


def test_lockout_after_failed_attempts(client):
    client.post(f"{API}/auth/register", json={"email": "lock@example.com", "full_name": "Lock Me", "password": "LockPass#2026"})
    for _ in range(3):
        assert client.post(f"{API}/auth/login", json={"email": "lock@example.com", "password": "Nope#Nope1"}).status_code == 401
    r = client.post(f"{API}/auth/login", json={"email": "lock@example.com", "password": "LockPass#2026"})
    assert r.status_code == 429


# ---------------- password reset / change ----------------
def test_forgot_and_reset_password(client):
    client.post(f"{API}/auth/register", json={"email": "ria@example.com", "full_name": "Ria Reset", "password": "OldPass#2026"})
    unknown = client.post(f"{API}/auth/forgot-password", json={"email": "ghost@example.com"})
    known = client.post(f"{API}/auth/forgot-password", json={"email": "ria@example.com"})
    assert unknown.status_code == known.status_code == 200 and unknown.json()["message"] == known.json()["message"]
    assert unknown.json()["dev_reset_token"] is None
    token = known.json()["dev_reset_token"]
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "weak"}).status_code == 422
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "NewPass#2026"}).status_code == 200
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "Another#2026a"}).status_code == 400  # single use
    assert client.post(f"{API}/auth/login", json={"email": "ria@example.com", "password": "OldPass#2026"}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "ria@example.com", "password": "NewPass#2026"}).status_code == 200


def test_change_password_revokes_other_sessions(client):
    client.post(f"{API}/auth/register", json={"email": "cam@example.com", "full_name": "Cam Change", "password": "CamPass#2026"})
    t1 = client.post(f"{API}/auth/login", json={"email": "cam@example.com", "password": "CamPass#2026"}).json()["access_token"]
    t2 = client.post(f"{API}/auth/login", json={"email": "cam@example.com", "password": "CamPass#2026"}).json()["access_token"]
    h1, h2 = {"Authorization": f"Bearer {t1}"}, {"Authorization": f"Bearer {t2}"}
    assert client.post(f"{API}/auth/change-password", headers=h1,
                       json={"current_password": "wrong", "new_password": "NewCam#2026"}).status_code == 400
    assert client.post(f"{API}/auth/change-password", headers=h1,
                       json={"current_password": "CamPass#2026", "new_password": "NewCam#2026"}).status_code == 200
    assert client.get(f"{API}/auth/me", headers=h1).status_code == 200
    assert client.get(f"{API}/auth/me", headers=h2).status_code == 401
    sessions = client.get(f"{API}/auth/sessions", headers=h1).json()
    assert len(sessions) == 1 and sessions[0]["current"] is True


# ---------------- role-based access control ----------------
def test_rbac(client, admin_h, customer):
    assert client.get(f"{API}/users", headers=customer["headers"]).status_code == 403
    assert client.get(f"{API}/customers", headers=customer["headers"]).status_code == 403
    assert client.get(f"{API}/admin/stats", headers=customer["headers"]).status_code == 403
    assert client.get(f"{API}/users", headers={}).status_code == 401
    r = client.get(f"{API}/users", headers=admin_h)
    assert r.status_code == 200 and r.json()["total"] >= 2
    stats = client.get(f"{API}/admin/stats", headers=admin_h).json()
    assert stats["users"] >= 2 and stats["admins"] == 1


def test_admin_user_crud(client, admin_h):
    r = client.post(f"{API}/users", headers=admin_h, json={"email": "mgr@example.com", "full_name": "Mia Manager",
                                                           "password": "MgrPass#2026", "role": "admin"})
    assert r.status_code == 201 and r.json()["role"] == "admin"
    uid = r.json()["id"]
    r = client.put(f"{API}/users/{uid}", headers=admin_h, json={"email": "mgr@example.com", "full_name": "Mia M.",
                                                                "role": "customer", "is_active": True})
    assert r.status_code == 200 and r.json()["role"] == "customer"
    r = client.patch(f"{API}/users/{uid}", headers=admin_h, json={"is_active": False})
    assert r.json()["is_active"] is False
    assert client.post(f"{API}/auth/login", json={"email": "mgr@example.com", "password": "MgrPass#2026"}).status_code == 403
    assert client.delete(f"{API}/users/{uid}", headers=admin_h).status_code == 200
    assert client.get(f"{API}/users/{uid}", headers=admin_h).status_code == 404


def test_cannot_remove_last_admin(client, admin_h):
    me = client.get(f"{API}/auth/me", headers=admin_h).json()
    assert client.delete(f"{API}/users/{me['id']}", headers=admin_h).status_code == 400
    assert client.patch(f"{API}/users/{me['id']}", headers=admin_h, json={"role": "customer"}).status_code == 400
    assert client.request("DELETE", f"{API}/users/me", headers=admin_h, json={"password": "AdminPass#2026"}).status_code == 400


def test_profile_update(client, customer):
    h = customer["headers"]
    assert client.patch(f"{API}/users/me", headers=h, json={"full_name": "Jane Q. Doe"}).json()["full_name"] == "Jane Q. Doe"
    r = client.put(f"{API}/users/me", headers=h, json={"full_name": "Jane Doe", "email": customer["email"]})
    assert r.status_code == 200
    assert client.patch(f"{API}/users/me", headers=h, json={"email": "admin@example.com"}).status_code == 409


# ---------------- products / orders / payments / sales ----------------
def test_product_crud(client, admin_h, customer):
    body = {"stock_code": "T-001", "description": "Test mug", "category": "Kitchen & Dining", "unit_price": "4.50"}
    assert client.post(f"{API}/products", headers=customer["headers"], json=body).status_code == 403
    r = client.post(f"{API}/products", headers=admin_h, json=body)
    assert r.status_code == 201
    pid = r.json()["id"]
    assert client.post(f"{API}/products", headers=admin_h, json=body).status_code == 409
    assert client.post(f"{API}/products", headers=admin_h, json={**body, "stock_code": "T-2", "unit_price": "-1"}).status_code == 422
    assert client.get(f"{API}/products?q=mug", headers=customer["headers"]).json()["total"] == 1  # customers can read
    assert client.patch(f"{API}/products/{pid}", headers=admin_h, json={"unit_price": "5.00"}).json()["unit_price"] == "5.00"
    r = client.put(f"{API}/products/{pid}", headers=admin_h, json={**body, "description": "Test mug v2", "unit_price": "6.00"})
    assert r.json()["description"] == "Test mug v2"


def test_orders_payments_sales_flow(client, admin_h, customer):
    pid = client.get(f"{API}/products?q=T-001", headers=admin_h).json()["items"][0]["id"]
    # customer places an order for themselves; status/customer_id from the client are ignored
    r = client.post(f"{API}/orders", headers=customer["headers"],
                    json={"status": "Delivered", "customer_id": 999999, "items": [{"product_id": pid, "quantity": 3}]})
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["status"] == "Pending" and float(order["total_amount"]) == 18.0 and order["invoice_no"].startswith("WEB-")
    oid = order["id"]
    # customer sees own order only
    assert client.get(f"{API}/orders", headers=customer["headers"]).json()["total"] == 1
    other = client.post(f"{API}/orders", headers=admin_h, json={"invoice_no": "ADM-1001", "status": "Delivered",
                                                                 "items": [{"product_id": pid, "quantity": 1}]}).json()
    assert client.get(f"{API}/orders/{other['id']}", headers=customer["headers"]).status_code == 404
    assert client.get(f"{API}/orders", headers=admin_h).json()["total"] >= 2
    # customer starts a payment, cannot mark it paid
    r = client.post(f"{API}/payments", headers=customer["headers"],
                    json={"order_id": oid, "method": "UPI", "amount": "18.00", "status": "Paid"})
    assert r.status_code == 201 and r.json()["status"] == "Pending"
    pay_id = r.json()["id"]
    assert client.post(f"{API}/payments", headers=customer["headers"],
                       json={"order_id": other["id"], "method": "UPI", "amount": "1"}).status_code == 404
    assert client.patch(f"{API}/payments/{pay_id}", headers=customer["headers"], json={"status": "Paid"}).status_code == 403
    r = client.patch(f"{API}/payments/{pay_id}", headers=admin_h, json={"status": "Paid"})
    assert r.json()["status"] == "Paid" and r.json()["paid_at"] is not None
    # admin edits sales records -> order total is recomputed
    rec = client.get(f"{API}/orders/{oid}", headers=admin_h).json()["items"][0]
    r = client.patch(f"{API}/sales/{rec['id']}", headers=admin_h, json={"quantity": 5})
    assert float(r.json()["amount"]) == 30.0
    assert float(client.get(f"{API}/orders/{oid}", headers=admin_h).json()["total_amount"]) == 30.0
    r = client.post(f"{API}/sales", headers=admin_h, json={"order_id": oid, "product_id": pid, "quantity": 2})
    assert float(client.get(f"{API}/orders/{oid}", headers=admin_h).json()["total_amount"]) == 42.0
    assert client.delete(f"{API}/sales/{r.json()['id']}", headers=admin_h).status_code == 200
    # admin order status workflow
    assert client.patch(f"{API}/orders/{oid}", headers=admin_h, json={"status": "Delivered"}).json()["status"] == "Delivered"
    assert client.patch(f"{API}/orders/{oid}", headers=admin_h, json={"status": "Lost"}).status_code == 422
    assert client.patch(f"{API}/orders/{oid}", headers=customer["headers"], json={"status": "Cancelled"}).status_code == 403
    assert client.delete(f"{API}/orders/{other['id']}", headers=admin_h).status_code == 200
    assert client.delete(f"{API}/products/{pid}", headers=admin_h).status_code == 409  # has sales records


def test_dataset_endpoint_and_pseudonymisation(client, admin_h, customer):
    import gzip, io
    import pandas as pd
    assert client.get(f"{API}/sales/dataset").status_code == 401
    a = pd.read_csv(io.BytesIO(gzip.decompress(client.get(f"{API}/sales/dataset", headers=admin_h).content)))
    c = pd.read_csv(io.BytesIO(gzip.decompress(client.get(f"{API}/sales/dataset", headers=customer["headers"]).content)))
    assert {"InvoiceNo", "Quantity", "InvoiceDate", "UnitPrice", "CustomerID", "Status"} <= set(a.columns)
    assert len(a) == len(c) and len(a) >= 1
    assert set(a["CustomerID"].dropna()) .isdisjoint(set(c["CustomerID"].dropna()))  # ids are masked for customers
