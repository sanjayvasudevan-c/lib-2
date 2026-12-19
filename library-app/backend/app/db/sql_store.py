"""SQLAlchemy implementation of the `CmsStore` protocol backed by `documents`.

Provides real database transactions with `SELECT ... FOR UPDATE` row locking
for Postgres (and safe serialised transactions on SQLite in lightweight tests).
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.cms.store import BATCH, Where, _match
from app.db.models import Document

T = TypeVar("T")


def _json_safe(value: Any) -> Any:
    """Recursively normalise datetimes/sets so any dict stored via CmsStore fits JSONB."""
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, set):
        return [_json_safe(v) for v in sorted(value, key=str)]
    return value


def _extract_keys(data: dict) -> dict[str, str | None]:
    def _s(v: Any) -> str | None:
        if v is None:
            return None
        if isinstance(v, datetime):
            return v.astimezone(timezone.utc).isoformat()
        return str(v)[:64]

    return {
        "status": _s(data.get("status")),
        "kind": _s(data.get("kind")),
        "club_id": _s(data.get("clubId")),
        "updated_at_key": _s(data.get("updatedAt")),
        "published_at_key": _s(data.get("publishedAt")),
    }


class _SqlTx:
    """Transaction handle passed to `SqlStore.transaction`."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._pending: dict[tuple[str, str], tuple[dict, bool]] = {}

    def get(self, col: str, id: str) -> dict | None:
        if (col, id) in self._pending:
            data, merge = self._pending[(col, id)]
            if not merge:
                return copy.deepcopy(data)
        stmt = select(Document).where(Document.collection == col, Document.id == id)
        if self._session.bind and self._session.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        row = self._session.execute(stmt).scalar_one_or_none()
        if row is None:
            return None
        base = copy.deepcopy(row.body)
        if (col, id) in self._pending:
            data, _ = self._pending[(col, id)]
            base.update(copy.deepcopy(data))
        return base

    def list(self, col: str, *, where: Iterable[Where] = ()) -> list[dict]:
        where_list = list(where)
        stmt = select(Document).where(Document.collection == col)
        for f, op, v in where_list:
            if op == "==" and f == "status":
                stmt = stmt.where(Document.status == v)
            elif op == "==" and f == "kind":
                stmt = stmt.where(Document.kind == v)
            elif op == "==" and f == "clubId":
                stmt = stmt.where(Document.club_id == v)
        rows = self._session.execute(stmt).scalars().all()
        docs = [{"id": r.id, **copy.deepcopy(r.body)} for r in rows]
        for w in where_list:
            docs = [d for d in docs if _match(d, w)]
        docs.sort(key=lambda d: d["id"])
        return docs

    def set(self, col: str, id: str, data: dict, merge: bool = False) -> None:
        clean = _json_safe(copy.deepcopy(data))
        if merge and (col, id) in self._pending:
            prev, prev_merge = self._pending[(col, id)]
            self._pending[(col, id)] = ({**prev, **clean}, prev_merge)
        else:
            self._pending[(col, id)] = (clean, merge)

    def _flush(self) -> None:
        for (col, id), (data, merge) in self._pending.items():
            _upsert_doc(self._session, col, id, data, merge)


def _upsert_doc(session: Session, col: str, id: str, data: dict, merge: bool) -> None:
    clean = _json_safe(data)
    row = session.get(Document, (col, id))
    if row is None:
        keys = _extract_keys(clean)
        row = Document(collection=col, id=id, body=clean, **keys)
        session.add(row)
    else:
        body = {**row.body, **clean} if merge else clean
        row.body = body
        keys = _extract_keys(body)
        row.status = keys["status"]
        row.kind = keys["kind"]
        row.club_id = keys["club_id"]
        row.updated_at_key = keys["updated_at_key"]
        row.published_at_key = keys["published_at_key"]
        row.updated_at = datetime.now(timezone.utc)


class SqlStore:
    """PostgreSQL/SQLAlchemy implementation of `CmsStore`."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def transaction(self, fn: Callable[[_SqlTx], T]) -> T:
        with self._sf() as session:
            with session.begin():
                tx = _SqlTx(session)
                out = fn(tx)
                tx._flush()
                return out

    def get(self, col: str, id: str) -> dict | None:
        with self._sf() as session:
            row = session.get(Document, (col, id))
            return copy.deepcopy(row.body) if row is not None else None

    def get_many(self, col: str, ids: Iterable[str]) -> dict[str, dict]:
        id_list = list(ids)
        if not id_list:
            return {}
        with self._sf() as session:
            stmt = select(Document).where(Document.collection == col, Document.id.in_(id_list))
            rows = session.execute(stmt).scalars().all()
            return {r.id: copy.deepcopy(r.body) for r in rows}

    def set(self, col: str, id: str, data: dict, merge: bool = False) -> None:
        with self._sf() as session:
            with session.begin():
                _upsert_doc(session, col, id, data, merge)

    def commit(self, ops: list[tuple[str, str, dict, bool]]) -> None:
        for i in range(0, len(ops), BATCH):
            with self._sf() as session:
                with session.begin():
                    for col, id, data, merge in ops[i:i + BATCH]:
                        _upsert_doc(session, col, id, data, merge)

    def delete(self, col: str, id: str) -> None:
        with self._sf() as session:
            with session.begin():
                row = session.get(Document, (col, id))
                if row is not None:
                    session.delete(row)

    def list_ids(self, col: str) -> list[str]:
        with self._sf() as session:
            stmt = select(Document.id).where(Document.collection == col).order_by(Document.id)
            return list(session.execute(stmt).scalars().all())

    def list(
        self,
        col: str,
        *,
        where: Iterable[Where] = (),
        order_by: str | None = None,
        limit: int | None = None,
    ) -> list[dict]:
        where_list = list(where)
        with self._sf() as session:
            stmt = select(Document).where(Document.collection == col)
            for f, op, v in where_list:
                if op == "==" and f == "status":
                    stmt = stmt.where(Document.status == v)
                elif op == "==" and f == "kind":
                    stmt = stmt.where(Document.kind == v)
                elif op == "==" and f == "clubId":
                    stmt = stmt.where(Document.club_id == v)
                elif op == "in" and f == "status":
                    stmt = stmt.where(Document.status.in_(list(v)))
            rows = session.execute(stmt).scalars().all()
            docs = [{"id": r.id, **copy.deepcopy(r.body)} for r in rows]
        for w in where_list:
            docs = [d for d in docs if _match(d, w)]
        if order_by:
            desc = order_by.startswith("-")
            key = order_by.lstrip("-")
            docs.sort(key=lambda d: (d.get(key) is None, d.get(key) or ""), reverse=desc)
        else:
            docs.sort(key=lambda d: d["id"])
        return docs[:limit] if limit else docs
