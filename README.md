# Arzadzz – Retail Sales Analytics (full-stack)

A Streamlit retail-analytics dashboard upgraded into a secure, database-backed web application:

| Layer | Technology |
|---|---|
| Frontend | Streamlit, Plotly, Matplotlib, Seaborn, HTML/CSS (your existing dashboard, unchanged) |
| Backend | FastAPI, SQLAlchemy 2 ORM, Pydantic v2 |
| Database | PostgreSQL |
| Auth | bcrypt password hashing, JWT access tokens, server-side sessions, roles (admin / customer) |

The dashboard itself (KPIs, charts, filters, reports, analytics, marketing, inventory, settings, sidebar, theme) is
**preserved**: it now lives in `frontend/pages/dashboard.py`, loads its data through the API from PostgreSQL, and is
only reachable after signing in.

> **In a hurry?** Follow `QUICKSTART.md` (copy-paste commands). `python make_env.py` creates your `.env` for you.

---

## 1. Project structure

```
retail_sales_project/
├── frontend/                      Streamlit application
│   ├── app.py                     entry point: login gate -> dashboard
│   ├── pages/
│   │   ├── dashboard.py           YOUR EXISTING DASHBOARD (wrapped in render(); features unchanged)
│   │   ├── login.py  register.py  forgot_password.py (forgot + reset)
│   │   ├── profile.py             user profile, change password, sessions, delete account
│   │   └── admin.py               admin console (users, products, orders, payments, customers, stats)
│   ├── components/
│   │   ├── api.py                 HTTP client for the FastAPI backend
│   │   ├── session.py             login state, remember-me cookie, logout, token revalidation
│   │   ├── data_loader.py         loads sales data from the API (or CSV fallback)
│   │   ├── auth_ui.py  branding.py  styles.py
│   └── assets/                    dashboard.css, auth.css, logo.svg
├── backend/                       FastAPI application
│   ├── main.py                    app, CORS, security headers, error handlers, router registration
│   ├── config.py                  settings from environment variables (.env)
│   ├── database.py                SQLAlchemy engine / session
│   ├── models.py                  ORM models (tables below)
│   ├── schemas.py                 Pydantic request/response models + validation
│   ├── auth.py                    current-user + role-based-access dependencies
│   ├── security.py                bcrypt + JWT helpers
│   ├── routes/                    auth, users, products, customers, orders, payments, sales, admin
│   ├── services/                  user/auth/order logic, dataset export, CSV import, e-mail, categories
│   ├── scripts/import_dataset.py  loads your CSV into PostgreSQL
│   └── tests/                     pytest suite (runs against a real PostgreSQL test database)
├── database/
│   ├── schema.sql                 full PostgreSQL schema (generated from the models)
│   └── setup.sql                  create the database user + database manually
├── data/data.csv                  your original dataset (git-ignored)
├── .streamlit/config.toml         theme + server settings
├── docker-compose.yml             optional PostgreSQL container
├── requirements.txt   .env.example   make_env.py   .gitignore   README.md   QUICKSTART.md
```

### Database tables

`roles` · `users` · `user_sessions` · `password_reset_tokens` · `customers` · `products` · `orders` · `payments` ·
`sales_records`

```
roles ──< users ──< user_sessions
           │  └──< password_reset_tokens
           └──o customers (optional 1:1, set for every self-registered customer)
customers ──< orders ──< sales_records >── products
              orders ──< payments
```
`sales_records` are the line items (one row of your CSV each). Primary keys, foreign keys (with `ON DELETE`
rules), unique constraints and `CHECK` constraints (order status, payment method/status, non-negative price,
non-zero quantity) are defined in `backend/models.py` / `database/schema.sql`.

---

## 2. Installation

**Prerequisites:** Python 3.10+, PostgreSQL 14+ (or Docker), Git.

```bash
# 0. unpack / clone, then from the project root:
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Step 1 – PostgreSQL
Choose **one**:

*Docker*
```bash
cp .env.example .env               # fill in POSTGRES_PASSWORD first (see step 2)
docker compose up -d db
```
*Existing PostgreSQL server*
```bash
# edit the password in database/setup.sql first, then:
psql -U postgres -f database/setup.sql
```

### Step 2 – Environment variables
```bash
cp .env.example .env
```
Edit `.env` and set at least:

| Variable | What to put |
|---|---|
| `DATABASE_URL` | `postgresql+psycopg://arzadzz_user:<password>@localhost:5432/arzadzz` |
| `JWT_SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(64))"` |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | your first administrator (created at first start) |
| `EXPOSE_RESET_TOKEN` | `true` only on your dev machine if you have no SMTP (see §5) |

`.env` is git-ignored. **Never commit it.** The API refuses to start without `DATABASE_URL` and a
`JWT_SECRET_KEY` of at least 32 characters.

### Step 3 – Start the API (creates the tables, roles and the first admin)
```bash
uvicorn backend.main:app --reload --port 8000
```
Interactive API docs: http://localhost:8000/docs (ReDoc: `/redoc`, health check: `/health`).

### Step 4 – Import your sales data into PostgreSQL
Put your CSV at `data/data.csv`, then (in a second terminal, venv active):
```bash
python -m backend.scripts.import_dataset data/data.csv
# python -m backend.scripts.import_dataset data/data.csv --reset          # replace previous import
# python -m backend.scripts.import_dataset data/data.csv --demo-payments  # also generate DEMO payment methods
```
Takes about a minute for the 540,000 rows. Rows with a unit price ≤ 0 are skipped (as the dashboard always did).
The CSV has no payment data, so payments stay empty unless you pass `--demo-payments`; the dashboard's existing
"fill missing fields with demo values" switch (Settings page) still works either way.

### Step 5 – Start the dashboard
```bash
streamlit run frontend/app.py
```
Open http://localhost:8501, sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD`, or click **Create an account** to
register a customer.

---

## 3. Roles and access control

Enforced **on the API** (the UI only mirrors it):

| Capability | Customer | Admin |
|---|:--:|:--:|
| Register, log in/out, forgot/reset/change password, own profile & sessions | ✅ | ✅ |
| Dashboard, Orders, Products, Analytics pages | ✅ | ✅ |
| Customers, Marketing, Inventory, Reports, Settings pages | – | ✅ |
| Admin console (users, products, orders, payments, customers, stats) | – | ✅ |
| `GET /sales/dataset` (analytics data) | ✅ (customer ids pseudonymised) | ✅ |
| Orders / payments | only their own; can place **Pending** orders | all, full CRUD |
| Products | read | full CRUD |
| Users, customers | – | full CRUD (cannot remove the last admin) |

Self-registration **always** creates a `customer`; the role can't be chosen by the caller. Admins are created from
`ADMIN_EMAIL`/`ADMIN_PASSWORD` or by another admin.

## 4. REST API (all under `/api/v1`)

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register` · `POST /auth/login` · `POST /auth/token` (OAuth2 form, for Swagger "Authorize") · `POST /auth/logout` · `POST /auth/logout-all` · `GET /auth/me` · `GET/DELETE /auth/sessions[/{id}]` · `POST /auth/forgot-password` · `POST /auth/reset-password` · `POST /auth/change-password` |
| Users | `GET/PUT/PATCH/DELETE /users/me` · admin: `GET/POST /users`, `GET/PUT/PATCH/DELETE /users/{id}` |
| Products | `GET /products[/{id}]` · admin: `POST`, `PUT`, `PATCH`, `DELETE` |
| Customers | `GET /customers/me` · admin: `GET/POST /customers`, `GET/PUT/PATCH/DELETE /customers/{id}` |
| Orders | `GET/POST /orders`, `GET /orders/{id}` · admin: `PUT/PATCH/DELETE /orders/{id}` |
| Payments | `GET/POST /payments`, `GET /payments/{id}` · admin: `PUT/PATCH/DELETE` |
| Sales records | admin: `GET/POST /sales`, `GET/PUT/PATCH/DELETE /sales/{id}` · `GET /sales/dataset` · `GET /sales/summary` |
| Admin | `GET /admin/stats` |

Errors are JSON: `{"detail": "..."}`; validation errors return `422` with `{"detail": "Validation failed",
"errors": [{"field": ..., "message": ...}]}`. Duplicate data returns `409`, missing auth `401`, wrong role `403`.

## 5. How authentication works

1. **Register** → password validated (≥ 8 chars, upper + lower case + digit, ≤ 72 bytes) → hashed with **bcrypt**
   → stored in `users.hashed_password`. Plain-text passwords are never stored or logged.
2. **Login** → e-mail + password → JWT (`sub`, `role`, `jti`, `exp`) signed with `JWT_SECRET_KEY`. Each token's `jti`
   is saved in `user_sessions`, so **logout revokes the token on the server immediately**; password reset/change also
   revokes sessions. Five failed logins lock the account for 15 minutes (configurable).
3. **Protected routes** → every request needs `Authorization: Bearer <token>`; the API checks signature, expiry,
   session not revoked, user still active.
4. **Streamlit** keeps the token in `st.session_state` (server side). It re-validates it with `/auth/me` at most every
   60 s, so deactivated users, revoked sessions and role changes take effect quickly.
5. **"Keep me signed in"** also stores the token in a browser cookie (7 days) so a page refresh doesn't log you out.
   Because Streamlit sets it with JavaScript the cookie can't be `HttpOnly`; leave the box unticked on shared
   computers. Logout deletes the cookie and revokes the token.
6. **Forgot password** → always answers the same message (no account enumeration) → single-use token (stored only as a
   SHA-256 hash, valid 30 min) is e-mailed as a link `FRONTEND_URL/?reset_token=...`. Without SMTP the link is
   printed in the API log (development). For quick local tests set `EXPOSE_RESET_TOKEN=true`: the UI then fills the
   token in for you. This is refused in production.

## 6. Tests

```bash
createdb arzadzz_test        # or any empty PostgreSQL database dedicated to tests (its tables are dropped!)
TEST_DATABASE_URL=postgresql+psycopg://arzadzz_user:<password>@localhost:5432/arzadzz_test pytest backend/tests -q
```
14 tests cover registration/validation, login, lockout, logout revocation, password reset/change, RBAC, admin CRUD,
last-admin protection, products/orders/payments/sales flows and dataset pseudonymisation.

## 7. Security checklist

* Passwords: bcrypt (cost 12); constant-time-ish login for unknown e-mails; generic error messages.
* Secrets only from environment variables / `.env` (git-ignored); the frontend process never reads the DB URL or JWT
  secret (it only picks up `BACKEND_URL` and `DATA_SOURCE`).
* All input validated by Pydantic (types, lengths, e-mail format, enum values, numeric ranges). SQL goes through the
  SQLAlchemy ORM (parameterised). User-supplied text rendered as HTML in Streamlit is escaped.
* CORS: explicit origin list from `CORS_ORIGINS`, no wildcard; only the methods/headers the app uses.
* Response headers: `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store`.
* Streamlit XSRF protection enabled (`.streamlit/config.toml`).
* Roles checked server-side on every route; customers can only see their own orders/payments (others return 404).

**Before going to production:** serve both apps over HTTPS (reverse proxy), set `APP_ENV=production`,
`EXPOSE_RESET_TOKEN=false`, set `CORS_ORIGINS`/`FRONTEND_URL` to your real domain, remove `ADMIN_PASSWORD` from `.env`
after the first start, add rate limiting on `/auth/forgot-password` and `/auth/register` at the proxy, and manage
schema changes with a migration tool such as Alembic (the API currently uses `create_all`).

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `ValidationError ... database_url / jwt_secret_key` when starting the API | `.env` missing or incomplete (step 2) |
| "Cannot reach the API server" in the UI | start `uvicorn` (step 3) or fix `BACKEND_URL` |
| "The database has no sales data yet" | run the import (step 4) |
| `password authentication failed` | `DATABASE_URL` password differs from the database user's password |
| Reset e-mail never arrives | configure `SMTP_*`, or read the link in the API log / use `EXPOSE_RESET_TOKEN=true` in dev |
| Dashboard shows old data after admin edits | the dashboard caches data for 10 min: Admin → System → *Refresh dashboard data cache* |

## 9. What changed from the original single-file dashboard

* **Preserved:** all charts, KPIs, filters (popover), reports, analytics, marketing/inventory pages, settings, theme and
  sidebar design – moved into `frontend/pages/dashboard.py` and wrapped in a `render()` function; CSS moved to
  `frontend/assets/dashboard.css`.
* **Modified (minimal):** data comes from the API instead of reading the CSV; `compute_kpis` takes the margin
  explicitly; the sidebar navigation is role-aware and gained **Profile**, **Admin** and a user card with **Log out**;
  heavy data preparation is cached once per dataset instead of every rerun.
* **New:** the entire `backend/`, login/register/reset/profile/admin screens, session handling, SQL scripts, tests.
