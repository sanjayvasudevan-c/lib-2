from datetime import datetime

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.auth import CurrentUser, require_roles, require_user
from app.cms.deps import get_cms_service
from app.ops.deps import get_now
from app.roadmaps import service as roadmap_service
from app.roadmaps import insights as insights_mod
from app.roadmaps import requests as requests_mod
from app.roadmaps.custom import CustomStageError, add_custom_stage

# Routes of lane V8: declare full paths here; mounted under /v1. The lane owns this file.
router = APIRouter()
require_staff = require_roles("admin", "editor")
require_admin = require_roles("admin")


@router.post("/admin/roadmaps/recompute")
def recompute_suggestions(user: CurrentUser = Depends(require_staff), svc=Depends(get_cms_service),
                          now: datetime = Depends(get_now)):
    """Recompute book suggestions and coverage of every roadmap now; returns the per-stage report for the admin screen."""
    return roadmap_service.recompute(svc.store, svc.publisher, now.year, actor=user.uid)


class CustomStageBody(BaseModel):
    roadmapId: str
    title: str
    afterStageId: str | None = None


def _err(exc: CustomStageError) -> JSONResponse:
    headers = {"Retry-After": str(exc.extra["retryAfter"])} if "retryAfter" in exc.extra else None
    return JSONResponse(status_code=exc.status, content={"detail": exc.code, **exc.extra}, headers=headers)


@router.post("/roadmaps/custom-stage")
def custom_stage(body: CustomStageBody, user: CurrentUser = Depends(require_user), svc=Depends(get_cms_service),
                 now: datetime = Depends(get_now)):
    """A student adds a private stage (at most 5 per roadmap) and gets suggested library books with live availability."""
    try:
        return add_custom_stage(svc.store, svc.publisher, user.uid, body.roadmapId, body.title, body.afterStageId, now)
    except CustomStageError as exc:
        return _err(exc)


class RequestBody(BaseModel):
    title: str
    author: str | None = None
    topic: str | None = None
    roadmapStageRef: str | None = None


class StatusBody(BaseModel):
    status: str
    adminNote: str | None = None


class MissesBody(BaseModel):
    terms: list[str] = []
    notHeld: list[str] = []


@router.get("/requests")
def list_requests(all: bool = False, user: CurrentUser = Depends(require_user), svc=Depends(get_cms_service)):
    """Open requests by votes (admins with `all=true`: every status). Never says who asked or voted."""
    return {"requests": requests_mod.list_requests(svc.store, user.uid, everything=all and user.role == "admin")}


@router.post("/requests")
def create_request(body: RequestBody, user: CurrentUser = Depends(require_user), svc=Depends(get_cms_service),
                   now: datetime = Depends(get_now)):
    """Ask the library for a book: rate limited, deduped (the same title counts as a vote), refused if the library holds it."""
    try:
        return requests_mod.create_request(svc.store, svc.publisher, user.uid, body.model_dump(), now)
    except CustomStageError as exc:
        return _err(exc)


@router.get("/requests/mine")
def my_requests(user: CurrentUser = Depends(require_user), svc=Depends(get_cms_service)):
    """The caller's own requests. The requester is kept server-side only, so this is the only way to list them."""
    return {"requests": requests_mod.my_requests(svc.store, user.uid)}


@router.post("/requests/{request_id}/vote")
def vote_request(request_id: str, user: CurrentUser = Depends(require_user), svc=Depends(get_cms_service),
                 now: datetime = Depends(get_now)):
    try:
        return requests_mod.vote(svc.store, user.uid, request_id, now)
    except CustomStageError as exc:
        return _err(exc)


@router.post("/admin/requests/{request_id}/status")
def request_status(request_id: str, body: StatusBody, user: CurrentUser = Depends(require_admin), svc=Depends(get_cms_service),
                   now: datetime = Depends(get_now)):
    try:
        return requests_mod.set_status(svc.store, user.uid, request_id, body.status, body.adminNote, now)
    except CustomStageError as exc:
        return _err(exc)


@router.post("/insights/misses")
def record_misses(body: MissesBody, user: CurrentUser = Depends(require_user), svc=Depends(get_cms_service),
                  now: datetime = Depends(get_now)):
    """Search misses and not-held titles, counted per week with no user id (a student may send 3 batches a day)."""
    try:
        return insights_mod.record(svc.store, user.uid, body.terms, body.notHeld, now)
    except CustomStageError as exc:
        return _err(exc)


@router.get("/admin/insights")
def get_insights(weeks: int = 8, user: CurrentUser = Depends(require_admin), svc=Depends(get_cms_service)):
    return insights_mod.summary(svc.store, weeks)
