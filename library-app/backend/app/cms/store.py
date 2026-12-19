"""Store port for CMS documents: a Protocol, an in-memory fake for tests (PostgreSQL: app/db/sql_store.py)."""
from __future__ import annotations

import copy
import threading
from typing import Any, Callable, Iterable, Protocol, TypeVar

Where = tuple[str, str, Any]
Op = tuple[str, str, dict, bool]  # (collection, id, data, merge)
BATCH = 400
T = TypeVar("T")


class StoreTx(Protocol):
    """Handle passed to `CmsStore.transaction`. Do all reads first; writes apply together when the function returns."""

    def get(self, col: str, id: str) -> dict | None: ...
    def list(self, col: str, *, where: Iterable[Where] = ()) -> list[dict]: ...
    def set(self, col: str, id: str, data: dict, merge: bool = False) -> None: ...
    def delete(self, col: str, id: str) -> None: ...


class CmsStore(Protocol):
    def transaction(self, fn: Callable[[StoreTx], T]) -> T: ...
    def get(self, col: str, id: str) -> dict | None: ...
    def get_many(self, col: str, ids: Iterable[str]) -> dict[str, dict]: ...
    def set(self, col: str, id: str, data: dict, merge: bool = False) -> None: ...
    def commit(self, ops: list[Op]) -> None: ...
    def delete(self, col: str, id: str) -> None: ...
    def list_ids(self, col: str) -> list[str]: ...
    def list(self, col: str, *, where: Iterable[Where] = (), order_by: str | None = None, limit: int | None = None) -> list[dict]: ...


def _match(doc: dict, w: Where) -> bool:
    f, op, v = w
    cur = doc.get(f)
    if op == "==":
        return cur == v
    if op == "in":
        return cur in v
    if op == "<=":
        return cur is not None and cur <= v
    if op == ">=":
        return cur is not None and cur >= v
    raise ValueError(f"unsupported operator {op}")


class _MemoryTx:
    def __init__(self, store: "MemoryStore") -> None:
        self._store, self.ops = store, []

    def get(self, col, id):
        return self._store.get(col, id)

    def list(self, col, *, where=()):
        return self._store.list(col, where=where)

    def set(self, col, id, data, merge=False):
        self.ops.append((col, id, copy.deepcopy(data), merge))

    def delete(self, col, id):
        self.ops.append((col, id, None, False))


class MemoryStore:
    """In-memory CmsStore. Counts writes and commits so tests can assert 'nothing was written'."""

    def __init__(self) -> None:
        self.data: dict[str, dict[str, dict]] = {}
        self.writes = 0
        self.commits = 0
        self._tx_lock = threading.RLock()

    def transaction(self, fn):
        """Serialised (one at a time) and all-or-nothing: writes are buffered and dropped if `fn` raises."""
        with self._tx_lock:
            tx = _MemoryTx(self)
            out = fn(tx)
            for col, id, data, merge in tx.ops:
                if data is None:
                    self.delete(col, id)
                else:
                    self.set(col, id, data, merge)
            return out

    def get(self, col, id):
        d = self.data.get(col, {}).get(id)
        return copy.deepcopy(d) if d is not None else None

    def get_many(self, col, ids):
        return {i: d for i in ids if (d := self.get(col, i)) is not None}

    def set(self, col, id, data, merge=False):
        self.writes += 1
        cur = self.data.setdefault(col, {})
        cur[id] = {**cur.get(id, {}), **copy.deepcopy(data)} if merge and id in cur else copy.deepcopy(data)

    def commit(self, ops):
        for i in range(0, len(ops), BATCH):
            self.commits += 1
            for col, id, data, merge in ops[i:i + BATCH]:
                self.set(col, id, data, merge)

    def delete(self, col, id):
        self.writes += 1
        self.data.get(col, {}).pop(id, None)

    def list_ids(self, col):
        return sorted(self.data.get(col, {}))

    def list(self, col, *, where=(), order_by=None, limit=None):
        rows = [{"id": i, **copy.deepcopy(d)} for i, d in self.data.get(col, {}).items()]
        for w in where:
            rows = [r for r in rows if _match(r, w)]
        if order_by:
            desc = order_by.startswith("-")
            key = order_by.lstrip("-")
            rows.sort(key=lambda r: (r.get(key) is None, r.get(key) or ""), reverse=desc)
        else:
            rows.sort(key=lambda r: r["id"])
        return rows[:limit] if limit else rows
