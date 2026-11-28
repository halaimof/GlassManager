from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, Body, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import VERSION, auth, repo
from ..config import BACKUP_DIR, DATA_DIR, UPLOADS_DIR
from ..db import backup_db, schema_version

router = APIRouter(prefix="/api", tags=["system"])


def _admin():
    if not auth.is_admin():
        raise HTTPException(403, "Доступно только администратору")


@router.get("/version")
def version():
    out = {"app": "GlassManager", "version": VERSION}
    if auth.is_admin():
        out.update({"schema": schema_version(), "data_dir": str(DATA_DIR)})
    return out


# ------------------------------------------------------------------ реквизиты компании (свои у каждой организации)
def _company() -> dict:
    return dict(repo.tenant_setting("company", {}) or {})


@router.get("/settings")
def get_settings():
    return {"company": _company()}


@router.put("/settings")
def put_settings(body: dict = Body(...)):
    if "company" in body:
        cur = _company()
        upd = dict(body["company"] or {})
        upd.pop("logo", None)  # логотип — только через загрузку файла
        cur.update(upd)
        repo.set_tenant_setting("company", cur)
    return get_settings()


@router.post("/settings/logo")
async def upload_logo(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg"):
        raise HTTPException(400, "Логотип: PNG или JPG")
    name = f"logo-{auth.tenant_id()}{ext}"
    with (UPLOADS_DIR / name).open("wb") as f:
        shutil.copyfileobj(file.file, f)
    cur = _company()
    cur["logo"] = name
    repo.set_tenant_setting("company", cur)
    return get_settings()


@router.get("/settings/logo")
def get_logo():
    logo = _company().get("logo")
    if not logo or not (UPLOADS_DIR / Path(logo).name).exists():
        raise HTTPException(404, "Нет логотипа")
    return FileResponse(UPLOADS_DIR / Path(logo).name)


@router.delete("/settings/logo")
def delete_logo():
    cur = _company()
    cur.pop("logo", None)
    repo.set_tenant_setting("company", cur)
    return get_settings()


# ------------------------------------------------------------------ резервные копии (администратор)
@router.post("/backup")
def make_backup():
    _admin()
    return {"file": backup_db("manual")}


@router.get("/backups")
def list_backups():
    _admin()
    return [{"name": f.name, "size": f.stat().st_size} for f in sorted(BACKUP_DIR.glob("*.db"), reverse=True)]


@router.get("/backups/{name}")
def download_backup(name: str):
    _admin()
    f = BACKUP_DIR / Path(name).name
    if not f.exists():
        raise HTTPException(404, "Нет файла")
    return FileResponse(f, filename=f.name)
