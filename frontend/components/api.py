"""Thin HTTP client for the FastAPI backend. The frontend never talks to the database directly."""
import gzip
import io
import os

import pandas as pd
import requests

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
PREFIX = "/api/v1"
TIMEOUT = 30


class ApiError(Exception):
    def __init__(self, status: int, message: str, errors: list | None = None):
        super().__init__(message)
        self.status, self.message, self.errors = status, message, errors or []

    def __str__(self) -> str:
        if self.errors:
            return "; ".join(f"{e['field']}: {e['message']}" if e.get("field") else e["message"] for e in self.errors)
        return self.message


class AuthExpired(ApiError):
    """The stored token is no longer valid (expired, revoked, user deactivated)."""


class Api:
    def __init__(self, token: str | None = None):
        self.token = token

    # ---- low level ----
    def request(self, method: str, path: str, *, raw: bool = False, **kw):
        headers = kw.pop("headers", {})
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            r = requests.request(method, f"{BACKEND_URL}{PREFIX}{path}", headers=headers, timeout=TIMEOUT, **kw)
        except requests.ConnectionError:
            raise ApiError(503, f"Cannot reach the API server at {BACKEND_URL}. Is the backend running?")
        except requests.Timeout:
            raise ApiError(504, "The API server took too long to respond.")
        if r.status_code >= 400:
            try:
                body = r.json()
            except ValueError:
                body = {}
            msg = body.get("detail", "Request failed") if isinstance(body, dict) else "Request failed"
            if r.status_code == 401 and self.token:
                raise AuthExpired(401, msg if isinstance(msg, str) else "Session expired")
            raise ApiError(r.status_code, msg if isinstance(msg, str) else "Request failed",
                           body.get("errors") if isinstance(body, dict) else None)
        if raw:
            return r
        return r.json() if r.content else None

    def get(self, path, **params):
        return self.request("GET", path, params={k: v for k, v in params.items() if v not in (None, "")})

    def post(self, path, json=None):
        return self.request("POST", path, json=json)

    def put(self, path, json=None):
        return self.request("PUT", path, json=json)

    def patch(self, path, json=None):
        return self.request("PATCH", path, json=json)

    def delete(self, path, json=None):
        return self.request("DELETE", path, json=json)

    # ---- authentication ----
    def register(self, email, full_name, password):
        return self.post("/auth/register", {"email": email, "full_name": full_name, "password": password})

    def login(self, email, password, remember_me=False):
        return self.post("/auth/login", {"email": email, "password": password, "remember_me": remember_me})

    def logout(self):
        return self.post("/auth/logout")

    def me(self):
        return self.get("/auth/me")

    def forgot_password(self, email):
        return self.post("/auth/forgot-password", {"email": email})

    def reset_password(self, token, new_password):
        return self.post("/auth/reset-password", {"token": token, "new_password": new_password})

    def change_password(self, current_password, new_password):
        return self.post("/auth/change-password", {"current_password": current_password, "new_password": new_password})

    # ---- dataset used by the dashboard ----
    def dataset(self) -> pd.DataFrame:
        r = self.request("GET", "/sales/dataset", raw=True)
        return pd.read_csv(io.BytesIO(gzip.decompress(r.content)))


def health() -> bool:
    try:
        return requests.get(f"{BACKEND_URL}/health", timeout=3).ok
    except requests.RequestException:
        return False
