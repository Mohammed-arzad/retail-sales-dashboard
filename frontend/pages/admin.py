"""Admin console: platform statistics and management of users, products, orders, payments and customers."""
import pandas as pd
import plotly.express as px
import streamlit as st

from components import session
from components.api import ApiError

ROLES = ["customer", "admin"]
STATUSES = ["Pending", "Delivered", "Cancelled", "Returned"]
METHODS = ["UPI", "Credit/Debit Card", "Cash on Delivery", "Net Banking"]
PAY_STATUSES = ["Paid", "Pending", "Failed", "Refunded"]


def _style(fig, h=320):
    fig.update_layout(template="plotly_white", height=h, margin=dict(l=10, r=10, t=50, b=10), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", title_font=dict(size=16, color="#111827"), legend_title_text="")
    return fig


def _list(api, path, page_size=100, **params):
    return session.call(api.get, path, page=st.session_state.get(f"pg_{path}", 1), page_size=page_size, **params)


def _pager(path, total, page_size=100):
    pages = max(1, -(-total // page_size))
    if pages > 1:
        st.number_input("Page", 1, pages, key=f"pg_{path}", help=f"{total:,} rows in {pages} pages")
    st.caption(f"{total:,} records")


def _df(rows, cols):
    st.dataframe(pd.DataFrame(rows)[cols] if rows else pd.DataFrame(columns=cols), hide_index=True, width="stretch")


def _pick(rows, label_fn, key):
    if not rows:
        return None
    labels = {r["id"]: label_fn(r) for r in rows}
    chosen = st.selectbox("Select a record to edit", list(labels), format_func=labels.get, key=key)
    return next(r for r in rows if r["id"] == chosen)


def render(user: dict) -> None:
    api = session.api()
    st.markdown('<div class="page-head"><h1>Admin console</h1><p>Platform statistics and data management.</p></div>',
                unsafe_allow_html=True)
    tabs = st.tabs(["Overview", "Users", "Products", "Orders", "Payments", "Customers", "System"])

    # ------------------------------------------------------------------ Overview
    with tabs[0]:
        try:
            s = session.call(api.get, "/admin/stats")
        except ApiError as e:
            st.error(str(e))
            return
        cols = st.columns(4)
        for c, (label, val, color) in zip(cols, [
                ("Users", f"{s['users']:,}", "#3B6BE8"), ("Admins", f"{s['admins']:,}", "#6C8CF0"),
                ("New users (30 days)", f"{s['new_users_30d']:,}", "#84CC16"), ("Customers", f"{s['customers']:,}", "#14B8A6")]):
            c.markdown(f'<div class="stat" style="--c:{color}"><div class="n">{val}</div><div class="t">{label}</div></div>',
                       unsafe_allow_html=True)
        st.write("")
        cols = st.columns(4)
        for c, (label, val, color) in zip(cols, [
                ("Products", f"{s['products']:,}", "#3B6BE8"), ("Orders", f"{s['orders']:,}", "#F59E0B"),
                ("Sales records", f"{s['sales_records']:,}", "#6C8CF0"), ("Revenue", f"£{float(s['revenue']):,.0f}", "#84CC16")]):
            c.markdown(f'<div class="stat" style="--c:{color}"><div class="n">{val}</div><div class="t">{label}</div></div>',
                       unsafe_allow_html=True)
        st.write("")
        c1, c2 = st.columns(2)
        sdf = pd.DataFrame({"Status": list(s["orders_by_status"]), "Orders": list(s["orders_by_status"].values())})
        c1.plotly_chart(_style(px.bar(sdf, x="Status", y="Orders", title="Orders by status",
                                      color_discrete_sequence=["#3B6BE8"])), width="stretch")
        if s["signups_by_day"]:
            c2.plotly_chart(_style(px.bar(pd.DataFrame(s["signups_by_day"]), x="day", y="signups",
                                          title="New sign-ups (last 30 days)", color_discrete_sequence=["#A3CF3B"])),
                            width="stretch")
        else:
            c2.info("No sign-ups in the last 30 days.")

    # ------------------------------------------------------------------ Users
    with tabs[1]:
        f1, f2, f3 = st.columns([3, 1, 1])
        q = f1.text_input("Search name or e-mail", key="u_q")
        role = f2.selectbox("Role", ["All"] + ROLES, key="u_role")
        act = f3.selectbox("Status", ["All", "Active", "Inactive"], key="u_act")
        try:
            data = _list(api, "/users", q=q, role=None if role == "All" else role,
                         is_active={"Active": "true", "Inactive": "false"}.get(act))
        except ApiError as e:
            st.error(str(e)); data = {"items": [], "total": 0}
        _pager("/users", data["total"])
        _df(data["items"], ["id", "email", "full_name", "role", "is_active", "created_at", "last_login_at"])

        with st.expander("Create a user"):
            with st.form("new_user", clear_on_submit=True):
                n1, n2 = st.columns(2)
                name = n1.text_input("Full name"); email = n2.text_input("Email")
                p1, p2 = st.columns(2)
                pw = p1.text_input("Temporary password", type="password"); role_new = p2.selectbox("Role", ROLES)
                if st.form_submit_button("Create user", type="primary"):
                    try:
                        session.call(api.post, "/users", {"email": email.strip(), "full_name": name.strip(),
                                                          "password": pw, "role": role_new})
                        st.success("User created."); st.rerun()
                    except ApiError as e:
                        st.error(str(e))

        sel = _pick(data["items"], lambda r: f"#{r['id']} · {r['email']} ({r['role']})", "u_sel")
        if sel:
            st.markdown("##### Edit user")
            with st.form("edit_user"):
                e1, e2 = st.columns(2)
                name = e1.text_input("Full name", value=sel["full_name"])
                email = e2.text_input("Email", value=sel["email"])
                e3, e4, e5 = st.columns(3)
                role_e = e3.selectbox("Role", ROLES, index=ROLES.index(sel["role"]))
                active = e4.checkbox("Active", value=sel["is_active"])
                new_pw = e5.text_input("New password (optional)", type="password")
                if st.form_submit_button("Save changes", type="primary"):
                    payload = {"full_name": name.strip(), "email": email.strip(), "role": role_e, "is_active": active}
                    if new_pw:
                        payload["password"] = new_pw
                    try:
                        session.call(api.patch, f"/users/{sel['id']}", payload)
                        st.success("User updated."); st.rerun()
                    except ApiError as e:
                        st.error(str(e))
            d1, d2 = st.columns([1, 3])
            sure = d2.checkbox("Confirm deletion of this user", key="u_del_ok")
            if d1.button("Delete user", disabled=not sure, key="u_del"):
                try:
                    session.call(api.delete, f"/users/{sel['id']}")
                    st.success("User deleted."); st.rerun()
                except ApiError as e:
                    st.error(str(e))

    # ------------------------------------------------------------------ Products
    with tabs[2]:
        q = st.text_input("Search description or stock code", key="p_q")
        try:
            data = _list(api, "/products", q=q)
        except ApiError as e:
            st.error(str(e)); data = {"items": [], "total": 0}
        _pager("/products", data["total"])
        _df(data["items"], ["id", "stock_code", "description", "category", "unit_price", "is_active"])
        with st.expander("Add a product"):
            with st.form("new_product", clear_on_submit=True):
                a, b = st.columns(2)
                code = a.text_input("Stock code"); desc = b.text_input("Description")
                c, d = st.columns(2)
                cat = c.text_input("Category"); price = d.number_input("Unit price (£)", min_value=0.0, step=0.1, format="%.2f")
                if st.form_submit_button("Create product", type="primary"):
                    try:
                        session.call(api.post, "/products", {"stock_code": code, "description": desc,
                                                             "category": cat or None, "unit_price": f"{price:.2f}"})
                        st.success("Product created."); st.rerun()
                    except ApiError as e:
                        st.error(str(e))
        sel = _pick(data["items"], lambda r: f"#{r['id']} · {r['stock_code']} · {r['description'][:40]}", "p_sel")
        if sel:
            with st.form("edit_product"):
                a, b = st.columns(2)
                desc = a.text_input("Description", value=sel["description"]); cat = b.text_input("Category", value=sel["category"] or "")
                c, d = st.columns(2)
                price = c.number_input("Unit price (£)", min_value=0.0, step=0.1, format="%.2f", value=float(sel["unit_price"]))
                active = d.checkbox("Active", value=sel["is_active"])
                if st.form_submit_button("Save product", type="primary"):
                    try:
                        session.call(api.patch, f"/products/{sel['id']}", {"description": desc, "category": cat or None,
                                                                          "unit_price": f"{price:.2f}", "is_active": active})
                        st.success("Product updated."); st.rerun()
                    except ApiError as e:
                        st.error(str(e))
            d1, d2 = st.columns([1, 3])
            sure = d2.checkbox("Confirm deletion of this product", key="p_del_ok")
            if d1.button("Delete product", disabled=not sure, key="p_del"):
                try:
                    session.call(api.delete, f"/products/{sel['id']}")
                    st.success("Product deleted."); st.rerun()
                except ApiError as e:
                    st.error(str(e))

    # ------------------------------------------------------------------ Orders
    with tabs[3]:
        f1, f2 = st.columns([3, 1])
        inv = f1.text_input("Invoice number contains", key="o_q")
        stt = f2.selectbox("Status", ["All"] + STATUSES, key="o_st")
        try:
            data = _list(api, "/orders", invoice=inv, status_=None if stt == "All" else stt)
        except ApiError as e:
            st.error(str(e)); data = {"items": [], "total": 0}
        _pager("/orders", data["total"])
        _df(data["items"], ["id", "invoice_no", "customer_id", "order_date", "country", "status", "total_amount"])
        sel = _pick(data["items"], lambda r: f"#{r['id']} · {r['invoice_no']} · {r['status']}", "o_sel")
        if sel:
            detail = session.call(api.get, f"/orders/{sel['id']}")
            st.caption(f"{len(detail['items'])} line items · {len(detail['payments'])} payments")
            _df(detail["items"][:50], ["id", "product_id", "quantity", "unit_price", "amount", "sold_at"])
            a, b = st.columns([2, 1], vertical_alignment="bottom")
            new_status = a.selectbox("Order status", STATUSES, index=STATUSES.index(sel["status"]), key="o_new_status")
            if b.button("Update status", type="primary"):
                try:
                    session.call(api.patch, f"/orders/{sel['id']}", {"status": new_status})
                    st.success("Order updated."); st.rerun()
                except ApiError as e:
                    st.error(str(e))
            d1, d2 = st.columns([1, 3])
            sure = d2.checkbox("Confirm deletion of this order and its line items", key="o_del_ok")
            if d1.button("Delete order", disabled=not sure, key="o_del"):
                try:
                    session.call(api.delete, f"/orders/{sel['id']}")
                    st.success("Order deleted."); st.rerun()
                except ApiError as e:
                    st.error(str(e))

    # ------------------------------------------------------------------ Payments
    with tabs[4]:
        try:
            data = _list(api, "/payments")
        except ApiError as e:
            st.error(str(e)); data = {"items": [], "total": 0}
        _pager("/payments", data["total"])
        _df(data["items"], ["id", "order_id", "method", "amount", "status", "paid_at"])
        with st.expander("Record a payment"):
            with st.form("new_payment", clear_on_submit=True):
                a, b, c, d = st.columns(4)
                oid = a.number_input("Order id", min_value=1, step=1); m = b.selectbox("Method", METHODS)
                amt = c.number_input("Amount (£)", min_value=0.0, step=1.0, format="%.2f"); stt = d.selectbox("Status", PAY_STATUSES)
                if st.form_submit_button("Save payment", type="primary"):
                    try:
                        session.call(api.post, "/payments", {"order_id": int(oid), "method": m, "amount": f"{amt:.2f}", "status": stt})
                        st.success("Payment recorded."); st.rerun()
                    except ApiError as e:
                        st.error(str(e))
        sel = _pick(data["items"], lambda r: f"#{r['id']} · order {r['order_id']} · {r['method']} · {r['status']}", "pay_sel")
        if sel:
            a, b, c = st.columns([2, 1, 1], vertical_alignment="bottom")
            ns_ = a.selectbox("Payment status", PAY_STATUSES, index=PAY_STATUSES.index(sel["status"]), key="pay_new")
            if b.button("Update", type="primary", key="pay_upd"):
                try:
                    session.call(api.patch, f"/payments/{sel['id']}", {"status": ns_}); st.rerun()
                except ApiError as e:
                    st.error(str(e))
            if c.button("Delete", key="pay_del"):
                try:
                    session.call(api.delete, f"/payments/{sel['id']}"); st.rerun()
                except ApiError as e:
                    st.error(str(e))

    # ------------------------------------------------------------------ Customers
    with tabs[5]:
        q = st.text_input("Search name or e-mail", key="c_q")
        try:
            data = _list(api, "/customers", q=q)
        except ApiError as e:
            st.error(str(e)); data = {"items": [], "total": 0}
        _pager("/customers", data["total"])
        _df(data["items"], ["id", "customer_code", "name", "email", "country", "user_id"])
        sel = _pick(data["items"], lambda r: f"#{r['id']} · {r['name'] or r['customer_code']} · {r['country'] or '—'}", "c_sel")
        if sel:
            with st.form("edit_customer"):
                a, b, c = st.columns(3)
                name = a.text_input("Name", value=sel["name"] or ""); email = b.text_input("Email", value=sel["email"] or "")
                ctry = c.text_input("Country", value=sel["country"] or "")
                if st.form_submit_button("Save customer", type="primary"):
                    try:
                        session.call(api.patch, f"/customers/{sel['id']}",
                                     {"name": name or None, "email": email or None, "country": ctry or None})
                        st.success("Customer updated."); st.rerun()
                    except ApiError as e:
                        st.error(str(e))

    # ------------------------------------------------------------------ System
    with tabs[6]:
        from components.api import BACKEND_URL, health
        ok = health()
        st.markdown(f"**API server:** {'🟢 online' if ok else '🔴 unreachable'} · `{BACKEND_URL}`")
        st.markdown(f"Interactive API documentation: [{BACKEND_URL}/docs]({BACKEND_URL}/docs)")
        st.code("python -m backend.scripts.import_dataset data/data.csv --reset", language="bash")
        st.caption("Run the command above to (re)load the sales CSV into PostgreSQL.")
        if st.button("Refresh dashboard data cache"):
            st.cache_resource.clear()
            st.success("Cache cleared. The dashboard will reload data on next view.")
