"""Pack and ambient audio serving endpoints backed by `DiskPackStorage`."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response

from app.auth import CurrentUser, require_user
from app.packs.disk_storage import DiskPackStorage
from app.settings import Settings, get_settings

router = APIRouter()


def get_disk_storage(settings: Settings = Depends(get_settings)) -> DiskPackStorage:
    return DiskPackStorage(settings.packs_dir or None)


@router.get("/manifest")
def get_manifest(
    response: Response,
    _: CurrentUser = Depends(require_user),
    storage: DiskPackStorage = Depends(get_disk_storage),
):
    response.headers["Cache-Control"] = "private, max-age=60"
    return storage.get_manifest()


@router.get("/{name:path}")
def get_pack_file(
    name: str,
    _: CurrentUser = Depends(require_user),
    storage: DiskPackStorage = Depends(get_disk_storage),
):
    try:
        found = storage.get_pack(name)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid_pack_name")
    if found is None:
        raise HTTPException(status_code=404, detail="pack_not_found")
    data, meta = found
    headers = {
        "Cache-Control": "private, max-age=300",
    }
    if meta.get("sha256"):
        headers["ETag"] = f'"{meta["sha256"]}"'
        headers["X-Pack-SHA256"] = meta["sha256"]
    return Response(content=data, media_type=meta.get("contentType", "application/octet-stream"), headers=headers)
