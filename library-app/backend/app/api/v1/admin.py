"""Admin role management backed by PostgreSQL (replaces Firebase custom claims)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, email_in_domain, require_admin
from app.db.base import get_db
from app.db.models import AuditLog, User
from app.settings import Settings, get_settings

router = APIRouter()


class RoleRequest(BaseModel):
    email: str | None = None
    uid: str | None = None
    role: Literal["admin", "editor", "club_owner", "student"]
    clubId: str | None = None


@router.get("/roles")
def list_team_roles(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(select(User).order_by(User.email)).scalars().all()
    return [
        {
            "uid": u.uid,
            "email": u.email,
            "role": u.role,
            "clubId": u.club_id,
            "name": u.name,
            "department": u.department,
            "emailVerified": u.email_verified,
        }
        for u in rows
    ]


@router.post("/roles")
def set_role(
    body: RoleRequest,
    user: CurrentUser = Depends(require_admin),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
):
    """Admin-only: grant or revoke a role in PostgreSQL. Never changes own role."""
    if not body.uid and not body.email:
        raise HTTPException(status_code=400, detail="uid_or_email_required")
    if body.role == "club_owner" and not (body.clubId and body.clubId.strip()):
        raise HTTPException(status_code=400, detail="club_id_required")

    target: User | None = None
    if body.uid:
        target = db.get(User, body.uid)
    elif body.email:
        target = db.execute(select(User).where(User.email == body.email.strip().lower())).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="user_not_found")
    if target.uid == user.uid:
        raise HTTPException(status_code=403, detail="cannot_change_own_role")
    if not email_in_domain(target.email, settings.college_domain):
        raise HTTPException(status_code=400, detail="domain_not_allowed")

    target.role = body.role
    target.club_id = body.clubId.strip() if body.role == "club_owner" and body.clubId else None
    db.add(
        AuditLog(
            id=str(uuid.uuid4()),
            actor_uid=user.uid,
            action="role.set",
            target=target.uid,
            summary=f"role={target.role}" + (f" club={target.club_id}" if target.club_id else ""),
            data={"role": target.role, "clubId": target.club_id},
            at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    return {
        "uid": target.uid,
        "email": target.email,
        "role": target.role,
        **({"clubId": target.club_id} if target.club_id else {}),
    }
