# Quick start (copy & paste)

You need: **Python 3.10+**, and **Docker Desktop** (easiest way to get PostgreSQL).
Open a terminal in this folder (the one that contains `backend/` and `frontend/`).

## 1. One-time setup

```bash
python -m venv .venv
source .venv/bin/activate            # Windows (PowerShell):  .venv\Scripts\activate
pip install -r requirements.txt

python make_env.py                   # asks for your admin e-mail + password, writes .env for you

docker compose up -d db              # starts PostgreSQL
```

## 2. Start the backend (Terminal 1 - keep it open)

```bash
uvicorn backend.main:app --reload --port 8000
```
It creates the tables and your admin account automatically. API docs: http://localhost:8000/docs

## 3. Load your sales data (Terminal 2, once)

```bash
source .venv/bin/activate            # Windows: .venv\Scripts\activate
python -m backend.scripts.import_dataset data/data.csv
```
Takes about a minute. (Add `--demo-payments` if you want sample payment methods.)

## 4. Start the dashboard (Terminal 2)

```bash
streamlit run frontend/app.py
```
Open **http://localhost:8501** and sign in with the admin e-mail/password you chose.
New visitors can click **Create an account** (they become *Customers*).

## Every day after that
```bash
docker compose up -d db
uvicorn backend.main:app --port 8000        # Terminal 1
streamlit run frontend/app.py               # Terminal 2
```

## No Docker?
Install PostgreSQL (macOS: `brew install postgresql@16 && brew services start postgresql@16`), then:
```bash
psql postgres -c "CREATE USER arzadzz_user WITH PASSWORD 'PASTE_THE_PASSWORD_FROM_.env';"
psql postgres -c "CREATE DATABASE arzadzz OWNER arzadzz_user;"
```
(The database password is the part between `arzadzz_user:` and `@localhost` in `DATABASE_URL` inside `.env`.)

## Problems?
| You see | Do this |
|---|---|
| "Cannot reach the API server" | Terminal 1 isn't running - start the backend (step 2) |
| "The database has no sales data yet" | Run the import (step 3) |
| `password authentication failed` | The database password in `.env` doesn't match PostgreSQL's - recreate the DB user with that password |
| `connection refused` on port 5432 | PostgreSQL isn't running: `docker compose up -d db` |
| Forgot your admin password | Use "Forgot password?" on the login screen (dev mode shows the reset token for you) |
