"""Local development helpers. Registered by `create_app` only when APP_ENV=dev (404 elsewhere); admin only."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from app.auth import require_admin
from app.cms.deps import get_optional_cms_service, get_store
from app.ops.deps import get_notifier, get_now
from app.ops.service import publish_due_step, run_morning, run_nightly_stats
from app.samples.clear import clear_samples
from app.samples.content import SeedError, load_content
from app.samples.loans import ensure_sample_loans
from app.settings import Settings, get_settings

router = APIRouter(dependencies=[Depends(require_admin)])
STEPS = ("content", "packs", "loans")


def _probe(fn) -> dict:
    try:
        return {"ok": True, "detail": fn()}
    except Exception as exc:  # noqa: BLE001 - one failed probe must not hide the others
        return {"ok": False, "detail": type(exc).__name__}


@router.get("/health")
def health(settings: Settings = Depends(get_settings), store=Depends(get_store)):
    def db():
        store.list_ids("meta")
        return "reachable"

    def packs():
        m = store.get("meta", "manifest")
        return {k: v.get("v") for k, v in (m or {}).get("packs", {}).items()} or None

    return {"appEnv": settings.app_env, "database": _probe(db), "packs": _probe(packs)}


@router.post("/jobs/{name}")
def run_job(name: str, store=Depends(get_store), notifier=Depends(get_notifier), now: datetime = Depends(get_now),
            cms=Depends(get_optional_cms_service)):
    if name == "morning":
        return {**run_morning(store, notifier, now), "publishDue": publish_due_step(cms)}
    if name == "nightly":
        return {**run_nightly_stats(store, now), "publishDue": publish_due_step(cms)}
    if name == "publish-due":
        return {"publishDue": publish_due_step(cms)}
    raise HTTPException(status_code=404, detail="unknown_job")


@router.post("/samples/step/{name}")
def sample_step(name: str, store=Depends(get_store), cms=Depends(get_optional_cms_service), now: datetime = Depends(get_now)):
    if name not in STEPS:
        raise HTTPException(status_code=404, detail="unknown_step")
    try:
        if name == "loans":
            return {"step": name, "result": ensure_sample_loans(store, now)}
        if cms is None:
            raise SeedError("storage_not_configured")
        if name == "content":
            return {"step": name, "result": load_content(cms, apply=True)}
        from app.packs.rebuild import build_named_pack

        cms.publisher.mark_dirty(["catalog"])
        done = cms.publisher.publish_pending(lambda n: build_named_pack(n, store))
        return {"step": name, "result": {"published": len(done)}}
    except SeedError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/samples/clear")
def sample_clear(store=Depends(get_store), cms=Depends(get_optional_cms_service)):
    return clear_samples(store, cms)
