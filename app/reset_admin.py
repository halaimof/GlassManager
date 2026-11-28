"""Сброс пароля администратора из консоли сервера:
    python -m app.reset_admin [логин]
Печатает новый случайный пароль; все сеансы этого пользователя завершаются."""
from __future__ import annotations

import secrets
import sys

from . import auth
from .db import migrate, now_iso, session


def main() -> None:
    migrate()
    login = sys.argv[1] if len(sys.argv) > 1 else None
    with session() as c:
        if login:
            u = c.execute("SELECT * FROM users WHERE login=? COLLATE NOCASE", (login,)).fetchone()
        else:
            u = c.execute("SELECT * FROM users WHERE role='admin' ORDER BY created_at LIMIT 1").fetchone()
        if not u:
            sys.exit("Пользователь не найден")
        pw = secrets.token_urlsafe(9)
        c.execute("UPDATE users SET password_hash=?, active=1, updated_at=? WHERE id=?", (auth.hash_password(pw), now_iso(), u["id"]))
        c.execute("UPDATE tenants SET active=1 WHERE id=?", (u["tenant_id"],))
        c.execute("DELETE FROM sessions WHERE user_id=?", (u["id"],))
    print(f"Логин: {u['login']}\nНовый пароль: {pw}")


if __name__ == "__main__":
    main()
