"""SQLAlchemy implementation of the `CmsStore` protocol backed by `documents`.

Postgres transactions take a per-document advisory lock (so two writers also serialise on a document that does
not exist yet) plus `SELECT ... FOR UPDATE`, and are retried on deadlock/serialisation/duplicate-key errors.
Because of the retry, the function given to `transaction` must not have side effects outside the store.

The `users` collection is a view of the typed `users` table, so services see the one account record.
"""
from __future__ import annotations

import copy
import time
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, TypeVar

from sqlalchemy import select, text, tuple_
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.cms.store import BATCH, Where, _match
from app.db.models import Document, User

ATTEMPTS = 8
RETRY_CODES = {"40001", "40P01", "23505", "55P03"}
_USER_FIELDS = {"name": "name", "department": "department", "email": "email", "role": "role", "clubId": "club_id",
                "pushTokens": "push_tokens", "notificationPrefs": "notification_prefs"}
_USER_WRITABLE = ("name", "department", "pushTokens", "notificationPrefs")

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


def _is_pg(session: Session) -> bool:
    return session.get_bind().dialect.name == "postgresql"


def _lock(session: Session, col: str, id: str) -> None:
    if _is_pg(session):
        session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"{col}/{id}"})


def _row(session: Session, col: str, id: str) -> Document | None:
    """Locked, fresh read of one document (also locks the key when the row does not exist)."""
    _lock(session, col, id)
    stmt = select(Document).where(Document.collection == col, Document.id == id)
    if _is_pg(session):
        stmt = stmt.with_for_update()
    return session.execute(stmt.execution_options(populate_existing=True)).scalar_one_or_none()


def _user_doc(user: User | None) -> dict | None:
    if user is None:
        return None
    return {k: copy.deepcopy(getattr(user, attr)) for k, attr in _USER_FIELDS.items()}


def _write_user(session: Session, uid: str, data: dict) -> None:
    user = session.get(User, uid)
    if user is not None:
        for k in _USER_WRITABLE:
            if k in data:
                setattr(user, _USER_FIELDS[k], data[k])


def _pushdown(stmt, where: list[Where]):
    """Narrow in SQL what SQL can express; `_match` re-checks everything. Returns (stmt, all_pushed)."""
    pg_all = True
    columns = {"status": Document.status, "kind": Document.kind, "clubId": Document.club_id}
    for f, op, v in where:
        values = list(v) if op == "in" else [v]
        if not values or not all(isinstance(x, (str, int, bool)) for x in values):
            pg_all = False
            continue
        if f in columns and op in ("==", "in") and all(isinstance(x, str) and len(x) < 64 for x in values):
            stmt = stmt.where(columns[f].in_(values))
            continue
        first = values[0]
        if isinstance(first, bool):
            expr = Document.body[f].as_boolean()
        elif isinstance(first, int):
            expr = Document.body[f].as_integer()
        else:
            expr = Document.body[f].as_string()
        if op in ("==", "in"):
            stmt = stmt.where(expr.in_(values))
        elif op == "<=":
            stmt = stmt.where(expr <= first)
        elif op == ">=":
            stmt = stmt.where(expr >= first)
        else:
            pg_all = False
    return stmt, pg_all


def _docs(rows, where: list[Where]) -> list[dict]:
    docs = [{"id": r.id, **copy.deepcopy(r.body)} for r in rows]
    for w in where:
        docs = [d for d in docs if _match(d, w)]
    return docs


class _SqlTx:
    """Transaction handle passed to `SqlStore.transaction`."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._pending: dict[tuple[str, str], tuple[dict | None, bool]] = {}  # data None = delete

    def get(self, col: str, id: str) -> dict | None:
        pending = self._pending.get((col, id))
        if pending and not pending[1]:
            return copy.deepcopy(pending[0])
        if col == "users":
            base = _user_doc(self._session.get(User, id))
        else:
            row = _row(self._session, col, id)
            base = copy.deepcopy(row.body) if row is not None else None
        if pending:
            base = {**(base or {}), **copy.deepcopy(pending[0])}
        return base

    def list(self, col: str, *, where: Iterable[Where] = ()) -> list[dict]:
        where_list = list(where)
        stmt, _ = _pushdown(select(Document).where(Document.collection == col), where_list)
        docs = _docs(self._session.execute(stmt).scalars().all(), where_list)
        docs.sort(key=lambda d: d["id"])
        return docs

    def set(self, col: str, id: str, data: dict, merge: bool = False) -> None:
        clean = _json_safe(copy.deepcopy(data))
        prev = self._pending.get((col, id))
        if merge and prev:
            if prev[0] is None:
                self._pending[(col, id)] = (clean, False)
            else:
                self._pending[(col, id)] = ({**prev[0], **clean}, prev[1])
        else:
            self._pending[(col, id)] = (clean, merge)

    def delete(self, col: str, id: str) -> None:
        self._pending[(col, id)] = (None, False)

    def _flush(self) -> None:
        for (col, id), (data, merge) in sorted(self._pending.items()):
            if data is None:
                row = _row(self._session, col, id)
                if row is not None:
                    self._session.delete(row)
            else:
                _upsert_doc(self._session, col, id, data, merge)


def _locked_rows(session: Session, keys: list[tuple[str, str]]) -> dict[tuple[str, str], Document]:
    """`_row` for a whole batch in two round trips."""
    if _is_pg(session):
        session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(k, 0)) FROM unnest(CAST(:keys AS text[])) AS k"),
                        {"keys": [f"{col}/{id}" for col, id in keys]})
    stmt = select(Document).where(tuple_(Document.collection, Document.id).in_(keys))
    if _is_pg(session):
        stmt = stmt.with_for_update()
    rows = session.execute(stmt.execution_options(populate_existing=True)).scalars()
    return {(r.collection, r.id): r for r in rows}


def _upsert_doc(session: Session, col: str, id: str, data: dict, merge: bool,
                rows: dict[tuple[str, str], Document] | None = None) -> None:
    """`rows`: the batch's already locked documents (otherwise the one document is locked and read here)."""
    clean = _json_safe(data)
    if col == "users":
        _write_user(session, id, clean)
        return
    row = _row(session, col, id) if rows is None else rows.get((col, id))
    if row is None:
        keys = _extract_keys(clean)
        row = Document(collection=col, id=id, body=clean, **keys)
        session.add(row)
        if rows is not None:
            rows[(col, id)] = row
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

    def _run(self, fn: Callable[[Session], T]) -> T:
        """One transaction, retried when Postgres asks for it (deadlock, serialisation, lost insert race)."""
        for attempt in range(ATTEMPTS):
            try:
                with self._sf() as session:
                    with session.begin():
                        return fn(session)
            except (OperationalError, IntegrityError) as exc:
                code = getattr(exc.orig, "sqlstate", None)
                retryable = code in RETRY_CODES or "database is locked" in str(exc.orig)
                if not retryable or attempt == ATTEMPTS - 1:
                    raise
                time.sleep(0.01 * (attempt + 1))
        raise AssertionError("unreachable")

    def transaction(self, fn: Callable[[_SqlTx], T]) -> T:
        def body(session: Session) -> T:
            tx = _SqlTx(session)
            out = fn(tx)
            tx._flush()
            return out

        return self._run(body)

    def get(self, col: str, id: str) -> dict | None:
        with self._sf() as session:
            if col == "users":
                return _user_doc(session.get(User, id))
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
        self._run(lambda session: _upsert_doc(session, col, id, data, merge))

    def commit(self, ops: list[tuple[str, str, dict, bool]]) -> None:
        for i in range(0, len(ops), BATCH):
            def body(session: Session, batch=ops[i:i + BATCH]) -> None:
                rows = _locked_rows(session, sorted({(col, id) for col, id, _, _ in batch if col != "users"}))
                for col, id, data, merge in batch:
                    _upsert_doc(session, col, id, data, merge, rows)

            self._run(body)

    def delete(self, col: str, id: str) -> None:
        def body(session: Session) -> None:
            row = _row(session, col, id)
            if row is not None:
                session.delete(row)

        self._run(body)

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
            stmt, all_pushed = _pushdown(select(Document).where(Document.collection == col), where_list)
            # Ordered pages over large collections (books) are cut in SQL; JSONB orders numbers numerically.
            if order_by and limit and all_pushed and _is_pg(session):
                key = Document.body[order_by.lstrip("-")]
                stmt = stmt.order_by(key.desc().nulls_last() if order_by.startswith("-") else key.asc(), Document.id).limit(limit)
            docs = _docs(session.execute(stmt).scalars().all(), where_list)
        if order_by:
            desc = order_by.startswith("-")
            key = order_by.lstrip("-")
            docs.sort(key=lambda d: (d.get(key) is None, d.get(key) or ""), reverse=desc)
        else:
            docs.sort(key=lambda d: d["id"])
        return docs[:limit] if limit else docs
