"""Вход по логину и изоляция организаций."""
import os
import tempfile

os.environ.setdefault("GLASSCAD_DATA", tempfile.mkdtemp(prefix="glasscad-auth-"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def anon():
    c = TestClient(app)
    c._no_login = True
    return c


def test_login_required_and_wrong_password():
    with anon() as c:
        assert c.get("/api/orders").status_code == 401
        assert c.get("/api/lib/hardware").status_code == 401
        assert c.post("/api/auth/login", json={"login": "admin", "password": "nope"}).status_code == 401
        assert c.get("/api/version").status_code == 200          # публично, без служебных сведений
        assert "data_dir" not in c.get("/api/version").json()
        # входящий webhook — без входа, по секретному ключу
        assert c.post("/api/inbound/nope/nope", json={}).status_code == 404


def test_tenants_are_isolated_and_library_read_only():
    with TestClient(app) as admin:
        me = admin.get("/api/auth/me").json()
        assert me["is_admin"]
        o = admin.post("/api/orders", json={"client": "Клиент админа"}).json()
        tm = {t["data"].get("builtin_key"): t["id"] for t in admin.get("/api/lib/construction_templates").json()}
        prod = admin.post(f"/api/orders/{o['id']}/products", json={"measurement": {"width_top": 1200, "height_left": 2200},
                                                                    "template_id": tm["door_fixed"]}).json()["product"]
        deal = admin.post("/api/crm/deals", json={"name": "Сделка админа", "new_contact": {"name": "Пётр", "phone": "+79990001111"}}).json()
        hw = admin.get("/api/lib/hardware").json()[0]
        r = admin.post("/api/admin/tenants", json={"name": "ООО Партнёр", "login": "partner", "password": "secret123"})
        assert r.status_code == 200, r.text
        partner_tid = next(t["id"] for t in r.json() if t["name"] == "ООО Партнёр")

    with anon() as p:
        assert p.post("/api/auth/login", json={"login": "partner", "password": "secret123"}).status_code == 200
        me = p.get("/api/auth/me").json()
        assert not me["is_admin"] and me["tenant"]["name"] == "ООО Партнёр"
        # чужие данные не видны
        assert p.get("/api/orders").json() == []
        assert p.get(f"/api/orders/{o['id']}").status_code == 404
        assert p.get(f"/api/products/{prod['id']}").status_code == 404
        assert p.put(f"/api/products/{prod['id']}", json={"name": "взлом"}).status_code == 404
        assert p.delete(f"/api/orders/{o['id']}").status_code in (404,)
        assert all(d["name"] != "Сделка админа" for d in p.get("/api/crm/deals").json())
        assert p.get(f"/api/crm/deals/{deal['id']}").status_code == 404
        assert p.get("/api/crm/contacts").json() == []
        # своя стартовая CRM есть
        assert p.get("/api/crm/pipelines").json()
        # общая база: видна, но не редактируется
        items = p.get("/api/lib/hardware").json()
        assert any(x["id"] == hw["id"] for x in items) and not items[0]["editable"]
        assert p.put(f"/api/lib/hardware/{hw['id']}", json={"name": "x"}).status_code == 403
        assert p.delete(f"/api/lib/hardware/{hw['id']}").status_code == 403
        assert p.post("/api/lib/hardware", json={"name": "своя"}).status_code == 403
        assert p.post("/api/lib/manufacturers", json={"name": "свой"}).status_code == 403
        assert p.post("/api/dxf", files={"file": ("a.dxf", b"0\nEOF\n")}).status_code == 403
        assert p.get("/api/admin/tenants").status_code == 403
        assert p.get("/api/backups").status_code == 403
        # свои шаблоны — можно, и они видны только партнёру
        own = p.post("/api/lib/op_templates", json={"name": "Моя схема", "data": {"items": []}}).json()
        assert own["editable"] and own["own"]
        # свой заказ, изделие по общему шаблону и фурнитуре
        po = p.post("/api/orders", json={"client": "Клиент партнёра"}).json()
        assert po["number"] == "1"   # нумерация своя
        pp = p.post(f"/api/orders/{po['id']}/products", json={"measurement": {"width_top": 1000, "height_left": 2000},
                                                              "template_id": tm["door_fixed"]}).json()
        assert len(pp["resolved"]["glasses"]) == 2
        assert p.put("/api/settings", json={"company": {"name": "Партнёр"}}).json()["company"]["name"] == "Партнёр"

    with TestClient(app) as admin:
        assert all(x["name"] != "Моя схема" for x in admin.get("/api/lib/op_templates").json())
        assert all(x["client"] != "Клиент партнёра" for x in admin.get("/api/orders").json())
        assert admin.get("/api/settings").json()["company"].get("name") != "Партнёр"
        # отключение организации выкидывает её пользователей
        admin.put(f"/api/admin/tenants/{partner_tid}", json={"active": False})
    with anon() as p:
        assert p.post("/api/auth/login", json={"login": "partner", "password": "secret123"}).status_code == 401


def test_change_password():
    with TestClient(app) as admin:
        admin.post("/api/admin/tenants", json={"name": "Т2", "login": "t2user", "password": "first-pass"})
    with anon() as u:
        u.post("/api/auth/login", json={"login": "t2user", "password": "first-pass"})
        assert u.post("/api/auth/password", json={"old": "wrong", "new": "second-pass"}).status_code == 400
        assert u.post("/api/auth/password", json={"old": "first-pass", "new": "second-pass"}).status_code == 200
        u.post("/api/auth/logout")
        assert u.get("/api/orders").status_code == 401
        assert u.post("/api/auth/login", json={"login": "t2user", "password": "second-pass"}).status_code == 200
