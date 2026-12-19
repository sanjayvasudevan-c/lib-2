"""Published packs and ambient audio. The manifest is the Publisher's (`meta/manifest`), so what was published is what
is served."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response

from app.auth import CurrentUser, require_user
from app.cms.deps import get_pack_storage, get_publisher
from app.packs.disk_storage import PackMissing
from app.packs.publisher import Publisher

router = APIRouter()


@router.get("/manifest")
def get_manifest(response: Response, _: CurrentUser = Depends(require_user), publisher: Publisher = Depends(get_publisher)):
    response.headers["Cache-Control"] = "private, max-age=60"
    return publisher.manifest()


@router.get("/ambient/{name}")
def get_ambient(name: str, _: CurrentUser = Depends(require_user), storage=Depends(get_pack_storage)):
    try:
        data = storage.get_ambient(name)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid_pack_name")
    if data is None:
        raise HTTPException(status_code=404, detail="clip_not_found")
    return Response(content=data, media_type="audio/mp4", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/{name}")
def get_pack(name: str, v: int | None = None, _: CurrentUser = Depends(require_user),
             publisher: Publisher = Depends(get_publisher), storage=Depends(get_pack_storage)):
    """The pack JSON (sent gzip-encoded, so HTTP clients inflate it). `v` defaults to the current version."""
    current = publisher.manifest().get("packs", {}).get(name)
    if current is None:
        raise HTTPException(status_code=404, detail="pack_not_found")
    version = v if v is not None else current["v"]
    try:
        data = storage.read(name, version)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid_pack_name")
    except (PackMissing, KeyError):
        raise HTTPException(status_code=404, detail="pack_not_found")
    headers = {"Content-Encoding": "gzip", "Cache-Control": "private, max-age=31536000, immutable" if v is not None else "private, max-age=60"}
    if version == current["v"]:
        headers["ETag"] = f'"{current["sha256"]}"'
        headers["X-Pack-SHA256"] = current["sha256"]
    return Response(content=data, media_type="application/json", headers=headers)
