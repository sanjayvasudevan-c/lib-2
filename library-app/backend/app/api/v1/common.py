"""Small helpers shared by the app-data routes."""
from __future__ import annotations

from fastapi import HTTPException


def fail(status: int, code: str) -> HTTPException:
    return HTTPException(status_code=status, detail=code)


def csv_ids(raw: str | None, cap: int = 100) -> list[str]:
    ids = list(dict.fromkeys(i.strip() for i in (raw or "").split(",") if i.strip()))
    if len(ids) > cap:
        raise fail(400, "too_many_ids")
    return ids
