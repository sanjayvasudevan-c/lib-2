from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.cms.audit import audit
from app.auth import CurrentUser, require_admin
from app.cms.deps import get_publisher, get_store
from app.cms.store import CmsStore
from app.packs.publisher import NothingToRollBack, PackNotInHistory, Publisher
from app.packs.rebuild import UnknownPack, build_named_pack, is_known
from app.roadmaps.service import publish_pending_with_suggestions

router = APIRouter()


class RollbackBody(BaseModel):
    toVersion: int | None = None


@router.get("/packs")
def pack_status(_: CurrentUser = Depends(require_admin), pub: Publisher = Depends(get_publisher)):
    return pub.status()


@router.post("/packs/publish-pending")
def publish_pending(user: CurrentUser = Depends(require_admin), pub: Publisher = Depends(get_publisher),
                    store: CmsStore = Depends(get_store)):
    # No scheduler locally: roadmap suggestions are recomputed from the packs just published.
    out = publish_pending_with_suggestions(pub, store, lambda n: build_named_pack(n, store), datetime.now(timezone.utc).year, actor=user.uid)
    audit(store, {"actorUid": user.uid, "action": "pack.publish_pending", "target": "packs",
                 "summary": ",".join(r["name"] for r in out["published"])})
    return out


@router.post("/packs/{name}/rebuild")
def rebuild(name: str, user: CurrentUser = Depends(require_admin), pub: Publisher = Depends(get_publisher),
            store: CmsStore = Depends(get_store)):
    if not is_known(name):
        raise HTTPException(status_code=404, detail=UnknownPack.code)
    res = pub.publish_pack(name, build_named_pack(name, store))
    audit(store, {"actorUid": user.uid, "action": "pack.rebuild", "target": name, "summary": f"v{res['v']} changed={res['changed']}"})
    return res


@router.post("/packs/{name}/rollback")
def rollback(name: str, body: RollbackBody | None = None, user: CurrentUser = Depends(require_admin),
             pub: Publisher = Depends(get_publisher), store: CmsStore = Depends(get_store)):
    try:
        res = pub.rollback(name, body.toVersion if body else None)
    except PackNotInHistory:
        raise HTTPException(status_code=404, detail=PackNotInHistory.code)
    except NothingToRollBack:
        raise HTTPException(status_code=409, detail=NothingToRollBack.code)
    audit(store, {"actorUid": user.uid, "action": "pack.rollback", "target": name, "summary": f"to v{res['v']}"})
    return res
