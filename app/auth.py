"""Вход по логину и паролю, сессии, текущий пользователь и организация (арендатор).

* Пароли — scrypt (стандартная библиотека), с солью.
* Сессия — случайный токен в cookie (HttpOnly, SameSite=Lax), срок 30 дней.
* Текущий пользователь хранится в contextvar на время запроса; фоновые задачи
  (опрос каналов, входящие webhook) работают от имени организации канала — use_tenant().
"""
from __future__ import annotations

import contextvars
import hashlib
import hmac
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta

from .db import new_id, now_iso, session

COOKIE = "gc_session"
SESSION_DAYS = 30
_current: contextvars.ContextVar[dict | None] = contextvars.ContextVar("gc_user", default=None)


class AuthError(Exception):
    pass


# ------------------------------------------------------------------ пароли
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${h.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, h = stored.split("$")
        if algo != "scrypt":
            return False
        calc = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=len(bytes.fromhex(h)))
        return hmac.compare_digest(calc.hex(), h)
    except (ValueError, TypeError):
        return False


def check_new_password(pw: str) -> None:
    if len(pw or "") < 6:
        raise AuthError("Пароль должен быть не короче 6 символов")


# ------------------------------------------------------------------ текущий пользователь
def current() -> dict | None:
    return _current.get()


def tenant_id() -> str:
    u = _current.get()
    if not u or not u.get("tenant_id"):
        raise RuntimeError("Нет текущей организации")
    return u["tenant_id"]


def is_admin() -> bool:
    u = _current.get()
    return bool(u and u.get("role") == "admin")


def set_current(user: dict | None):
    return _current.set(user)


def reset_current(token) -> None:
    _current.reset(token)


@contextmanager
def use_tenant(tid: str):
    """Работа от имени организации (фоновые задачи, webhook)."""
    tok = _current.set({"id": None, "tenant_id": tid, "role": "system", "login": "system", "name": "Система"})
    try:
        yield
    finally:
        _current.reset(tok)


# ------------------------------------------------------------------ сессии
def create_session(user_id: str, ip: str = "") -> str:
    token = secrets.token_urlsafe(32)
    exp = (datetime.now() + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
    with session() as c:
        c.execute("INSERT INTO sessions(token, user_id, created_at, expires_at, ip) VALUES (?,?,?,?,?)",
                  (token, user_id, now_iso(), exp, ip or ""))
        c.execute("UPDATE users SET last_login=? WHERE id=?", (now_iso(), user_id))
        c.execute("DELETE FROM sessions WHERE expires_at < ?", (now_iso(),))
    return token


def load_session(token: str | None) -> dict | None:
    if not token:
        return None
    with session() as c:
        r = c.execute(
            """SELECT u.id, u.login, u.name, u.role, u.tenant_id, t.name AS tenant_name, s.expires_at
               FROM sessions s JOIN users u ON u.id=s.user_id JOIN tenants t ON t.id=u.tenant_id
               WHERE s.token=? AND u.active=1 AND t.active=1""", (token,)).fetchone()
    if not r or r["expires_at"] < now_iso():
        return None
    return dict(r)


def delete_session(token: str | None) -> None:
    if token:
        with session() as c:
            c.execute("DELETE FROM sessions WHERE token=?", (token,))


# ------------------------------------------------------------------ защита от подбора
_fails: dict[str, list[float]] = {}
_lock = threading.Lock()
MAX_FAILS, WINDOW = 8, 300


def login_allowed(key: str) -> bool:
    now = time.time()
    with _lock:
        arr = [t for t in _fails.get(key, []) if now - t < WINDOW]
        _fails[key] = arr
        return len(arr) < MAX_FAILS


def login_failed(key: str) -> None:
    with _lock:
        _fails.setdefault(key, []).append(time.time())


def login_ok(key: str) -> None:
    with _lock:
        _fails.pop(key, None)


def authenticate(login: str, password: str) -> dict | None:
    with session() as c:
        r = c.execute(
            """SELECT u.*, t.active AS tenant_active FROM users u JOIN tenants t ON t.id=u.tenant_id
               WHERE u.login=? COLLATE NOCASE""", ((login or "").strip(),)).fetchone()
    if not r:
        hash_password("x")  # выравниваем время ответа
        return None
    if not r["active"] or not r["tenant_active"] or not verify_password(password or "", r["password_hash"]):
        return None
    return dict(r)


def create_user(c, tenant_id_: str, login: str, password: str, name: str = "", role: str = "user") -> str:
    check_new_password(password)
    login = (login or "").strip()
    if not login:
        raise AuthError("Укажите логин")
    if c.execute("SELECT 1 FROM users WHERE login=? COLLATE NOCASE", (login,)).fetchone():
        raise AuthError(f"Логин «{login}» уже занят")
    uid = new_id()
    ts = now_iso()
    c.execute("INSERT INTO users(id, tenant_id, login, name, password_hash, role, active, created_at, updated_at) "
              "VALUES (?,?,?,?,?,?,1,?,?)", (uid, tenant_id_, login, name or login, hash_password(password), role, ts, ts))
    return uid
