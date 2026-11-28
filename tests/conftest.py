import os

os.environ.setdefault("GLASSCAD_NO_POLLER", "1")
os.environ.setdefault("GLASSCAD_ADMIN_PASSWORD", "admin-test-pass")

import fastapi.testclient as _ftc  # noqa: E402

ADMIN = ("admin", os.environ["GLASSCAD_ADMIN_PASSWORD"])
_orig_enter = _ftc.TestClient.__enter__


def _enter_and_login(self):
    """Тестовый клиент сразу входит под администратором (как раньше, когда входа не было)."""
    client = _orig_enter(self)
    if not getattr(self, "_no_login", False):
        client.post("/api/auth/login", json={"login": ADMIN[0], "password": ADMIN[1]})
    return client


_ftc.TestClient.__enter__ = _enter_and_login
