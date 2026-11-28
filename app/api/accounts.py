"""Вход, выход, смена пароля; управление организациями и пользователями (администратор)."""
from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException, Request, Response

from .. import auth
from ..db import TENANT_TABLES, new_id, now_iso, session

router = APIRouter(prefix="/api", tags=["accounts"])


def _me(user: dict) -> dict:
    return {"user": {"id": user["id"], "login": user["login"], "name": user["name"], "role": user["role"]},
            "tenant": {"id": user["tenant_id"], "name": user.get("tenant_name") or ""},
            "is_admin": user["role"] == "admin"}


@router.post("/auth/login")
def login(request: Request, response: Response, body: dict = Body(...)):
    ip = request.client.host if request.client else ""
    key = f"{ip}|{(body.get('login') or '').lower()}"
    if not auth.login_allowed(key):
        raise HTTPException(429, "Слишком много неудачных попыток. Подождите 5 минут.")
    user = auth.authenticate(body.get("login") or "", body.get("password") or "")
    if not user:
        auth.login_failed(key)
        raise HTTPException(401, "Неверный логин или пароль")
    auth.login_ok(key)
    token = auth.create_session(user["id"], ip)
    response.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_DAYS * 86400, httponly=True, samesite="lax", path="/")
    return _me(auth.load_session(token))


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    auth.delete_session(request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me():
    u = auth.current()
    if not u or not u.get("id"):
        raise HTTPException(401, "Требуется вход")
    return _me(u)


@router.post("/auth/password")
def change_password(request: Request, body: dict = Body(...)):
    u = auth.current()
    with session() as c:
        r = c.execute("SELECT password_hash FROM users WHERE id=?", (u["id"],)).fetchone()
        if not r or not auth.verify_password(body.get("old") or "", r["password_hash"]):
            raise HTTPException(400, "Текущий пароль указан неверно")
        try:
            auth.check_new_password(body.get("new") or "")
        except auth.AuthError as e:
            raise HTTPException(400, str(e)) from e
        c.execute("UPDATE users SET password_hash=?, updated_at=? WHERE id=?", (auth.hash_password(body["new"]), now_iso(), u["id"]))
        # остальные сеансы этого пользователя завершаются
        c.execute("DELETE FROM sessions WHERE user_id=? AND token<>?", (u["id"], request.cookies.get(auth.COOKIE) or ""))
    return {"ok": True}


# ------------------------------------------------------------------ администрирование
def _admin() -> dict:
    if not auth.is_admin():
        raise HTTPException(403, "Доступно только администратору")
    return auth.current()


def _tenants(c) -> list[dict]:
    out = []
    for t in c.execute("SELECT * FROM tenants ORDER BY created_at"):
        d = dict(t)
        d["users"] = [dict(u) for u in c.execute(
            "SELECT id, login, name, role, active, last_login, created_at FROM users WHERE tenant_id=? ORDER BY login", (t["id"],))]
        d["orders_count"] = c.execute("SELECT COUNT(*) n FROM orders WHERE tenant_id=?", (t["id"],)).fetchone()["n"]
        d["is_own"] = t["id"] == auth.tenant_id()
        out.append(d)
    return out


@router.get("/admin/tenants")
def tenants():
    _admin()
    with session() as c:
        return _tenants(c)


@router.post("/admin/tenants")
def create_tenant(body: dict = Body(...)):
    _admin()
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Укажите название организации")
    tid = new_id()
    ts = now_iso()
    with session() as c:
        try:
            c.execute("BEGIN")
            c.execute("INSERT INTO tenants(id, name, active, data, created_at, updated_at) VALUES (?,?,1,'{}',?,?)", (tid, name, ts, ts))
            auth.create_user(c, tid, body.get("login") or "", body.get("password") or "", body.get("user_name") or name, "user")
            c.execute("COMMIT")
        except auth.AuthError as e:
            c.execute("ROLLBACK")
            raise HTTPException(400, str(e)) from e
    from ..seed import seed_tenant

    seed_tenant(tid, name)
    with session() as c:
        return _tenants(c)


@router.put("/admin/tenants/{tid}")
def update_tenant(tid: str, body: dict = Body(...)):
    _admin()
    with session() as c:
        t = c.execute("SELECT * FROM tenants WHERE id=?", (tid,)).fetchone()
        if not t:
            raise HTTPException(404, "Организация не найдена")
        if "active" in body and not body["active"] and tid == auth.tenant_id():
            raise HTTPException(400, "Нельзя отключить свою организацию")
        c.execute("UPDATE tenants SET name=?, active=?, updated_at=? WHERE id=?",
                  (body.get("name") or t["name"], int(body.get("active", t["active"])), now_iso(), tid))
        if not int(body.get("active", t["active"])):
            c.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE tenant_id=?)", (tid,))
        return _tenants(c)


@router.delete("/admin/tenants/{tid}")
def delete_tenant(tid: str, confirm: str = ""):
    _admin()
    if tid == auth.tenant_id():
        raise HTTPException(400, "Нельзя удалить свою организацию")
    with session() as c:
        t = c.execute("SELECT * FROM tenants WHERE id=?", (tid,)).fetchone()
        if not t:
            raise HTTPException(404, "Организация не найдена")
        if confirm != t["name"]:
            raise HTTPException(400, "Для удаления подтвердите точное название организации")
        c.execute("BEGIN")
        for table in TENANT_TABLES:
            c.execute(f"DELETE FROM {table} WHERE tenant_id=?", (tid,))
        c.execute("DELETE FROM library WHERE tenant_id=?", (tid,))
        c.execute("DELETE FROM settings WHERE key LIKE ?", (f"%:{tid}",))
        c.execute("DELETE FROM tenants WHERE id=?", (tid,))  # пользователи и сеансы — каскадом
        c.execute("COMMIT")
        return _tenants(c)


@router.post("/admin/tenants/{tid}/users")
def create_user(tid: str, body: dict = Body(...)):
    _admin()
    role = body.get("role") or "user"
    if role == "admin" and tid != auth.tenant_id():
        raise HTTPException(400, "Администраторов можно создавать только в своей организации")
    with session() as c:
        if not c.execute("SELECT 1 FROM tenants WHERE id=?", (tid,)).fetchone():
            raise HTTPException(404, "Организация не найдена")
        try:
            auth.create_user(c, tid, body.get("login") or "", body.get("password") or "", body.get("name") or "", role)
        except auth.AuthError as e:
            raise HTTPException(400, str(e)) from e
        return _tenants(c)


@router.put("/admin/users/{uid}")
def update_user(uid: str, body: dict = Body(...)):
    me_ = _admin()
    with session() as c:
        u = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not u:
            raise HTTPException(404, "Пользователь не найден")
        if uid == me_["id"] and ("active" in body and not body["active"] or body.get("role") == "user"):
            raise HTTPException(400, "Нельзя отключить себя или снять с себя права администратора")
        role = body.get("role") or u["role"]
        if role == "admin" and u["tenant_id"] != auth.tenant_id():
            raise HTTPException(400, "Администратором может быть только пользователь своей организации")
        c.execute("UPDATE users SET name=?, active=?, role=?, updated_at=? WHERE id=?",
                  (body.get("name") or u["name"], int(body.get("active", u["active"])), role, now_iso(), uid))
        if body.get("password"):
            try:
                auth.check_new_password(body["password"])
            except auth.AuthError as e:
                raise HTTPException(400, str(e)) from e
            c.execute("UPDATE users SET password_hash=? WHERE id=?", (auth.hash_password(body["password"]), uid))
            c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        if not int(body.get("active", u["active"])):
            c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        return _tenants(c)


@router.delete("/admin/users/{uid}")
def delete_user(uid: str):
    me_ = _admin()
    if uid == me_["id"]:
        raise HTTPException(400, "Нельзя удалить себя")
    with session() as c:
        c.execute("DELETE FROM users WHERE id=?", (uid,))
        return _tenants(c)
