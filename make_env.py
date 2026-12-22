"""Creates your .env file for you (random JWT secret, database URL, first admin account).

    python make_env.py

Run it once. It never overwrites an existing .env.
"""
import getpass
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
target, template = ROOT / ".env", ROOT / ".env.example"

if target.exists():
    sys.exit(".env already exists - delete it first if you want to create a new one.")


def ask_password(label: str) -> str:
    while True:
        pw = getpass.getpass(f"{label} (min 8 chars, upper + lower case + a number): ")
        if len(pw) >= 8 and re.search(r"[a-z]", pw) and re.search(r"[A-Z]", pw) and re.search(r"\d", pw):
            return pw
        print("  Too weak, try again.")


db_pw = secrets.token_urlsafe(16)  # random password for the database user
admin_email = input("Admin e-mail (you will log in with this): ").strip() or "admin@example.com"
admin_pw = ask_password("Admin password")

env = template.read_text()
repl = {
    "DATABASE_URL=": f"DATABASE_URL=postgresql+psycopg://arzadzz_user:{db_pw}@localhost:5432/arzadzz",
    "POSTGRES_PASSWORD=": f"POSTGRES_PASSWORD={db_pw}",
    "JWT_SECRET_KEY=": f"JWT_SECRET_KEY={secrets.token_urlsafe(64)}",
    "ADMIN_EMAIL=": f"ADMIN_EMAIL={admin_email}",
    "ADMIN_PASSWORD=": f"ADMIN_PASSWORD={admin_pw}",
    "EXPOSE_RESET_TOKEN=": "EXPOSE_RESET_TOKEN=true",  # local development convenience (no e-mail server needed)
}
lines = []
for line in env.splitlines():
    for key, new in repl.items():
        if line.startswith(key):
            line = new
            break
    lines.append(line)
target.write_text("\n".join(lines) + "\n")
print("\n.env created. Database user: arzadzz_user  |  database password saved inside .env")
print("Next: start PostgreSQL with  docker compose up -d db   (see QUICKSTART.md)")
