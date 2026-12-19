"""Publish packs: upload first, then re-point the manifest; keep the last 5 versions for rollback."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Protocol

from app.cms.store import CmsStore
from app.packs.builder import PackBlob, encode_pack, history_entry

KEEP = 5


class PackNotInHistory(Exception):
    code = "version_not_in_history"


class NothingToRollBack(Exception):
    code = "no_previous_version"


class PackStorage(Protocol):
    def upload(self, name: str, v: int, blob: PackBlob) -> str: ...
    def read(self, name: str, v: int) -> bytes: ...


class MemoryPackStorage:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, int], PackBlob] = {}
        self.calls: list[tuple[str, str, int]] = []
        self.fail = False

    def upload(self, name, v, blob):
        self.calls.append(("upload", name, v))
        if self.fail:
            raise RuntimeError("upload failed")
        self.objects[(name, v)] = blob
        return f"mem://packs/{name}.v{v}.json.gz"

    def read(self, name, v):
        return self.objects[(name, v)].gz


class PublishResult(dict):
    """{name, v, changed, rows, bytes, gz}"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Publisher:
    def __init__(self, store: CmsStore, storage: PackStorage, now: Callable[[], str] = _now) -> None:
        self.store, self.storage, self.now = store, storage, now

    # ---- reads ----
    def manifest(self) -> dict:
        return self.store.get("meta", "manifest") or {"packs": {}}

    @staticmethod
    def _shape(h: dict | None) -> dict:
        h = h or {}
        return {"nextV": dict(h.get("nextV", {})), "history": {k: list(v) for k, v in h.get("history", {}).items()},
                "last": dict(h.get("last", {}))}

    def status(self) -> dict:
        m, h = self.manifest(), self._shape(self.store.get("meta", "packHistory"))
        names = sorted(set(m.get("packs", {})) | set(h["history"]))
        return {"packs": {n: {"current": m.get("packs", {}).get(n), "history": h["history"].get(n, [])} for n in names},
                "dirty": list((self.store.get("meta", "cmsDirty") or {}).get("names", [])), "configV": m.get("configV", 0)}

    # ---- writes: every read-modify-write is one store transaction, so API workers and admin tools serialise ----
    def publish_pack(self, name: str, pack: dict) -> PublishResult:
        blob = encode_pack(pack)

        def body(tx) -> PublishResult:
            m = tx.get("meta", "manifest") or {"packs": {}}
            h = self._shape(tx.get("meta", "packHistory"))
            cur = m.get("packs", {}).get(name)
            if cur and cur.get("sha256") == blob.sha256:
                return PublishResult(name=name, v=cur["v"], changed=False, rows=blob.rows, bytes=blob.bytes, gz=len(blob.gz))
            hist = h["history"].get(name, [])
            if cur and all(e["v"] != cur["v"] for e in hist):
                hist.insert(0, cur)  # a pack published before history existed
            cands = [h["nextV"].get(name, 1)] + ([cur["v"] + 1] if cur else []) + [e["v"] + 1 for e in hist]
            v = max(cands)
            # Object first: the manifest never points at a missing file. Safe to repeat if the transaction retries.
            url = self.storage.upload(name, v, blob)
            entry = history_entry(v, url, blob, self.now())
            h["history"][name] = [entry, *hist][:KEEP]
            h["nextV"][name] = v + 1
            packs = {**m.get("packs", {}), name: {k: entry[k] for k in ("v", "url", "sha256", "bytes", "rows", "publishedAt")}}
            tx.set("meta", "manifest", {**m, "packs": packs})
            tx.set("meta", "packHistory", h)
            return PublishResult(name=name, v=v, changed=True, rows=blob.rows, bytes=blob.bytes, gz=len(blob.gz))

        return self.store.transaction(body)

    def rollback(self, name: str, to_version: int | None = None) -> PublishResult:
        def body(tx) -> PublishResult:
            m = tx.get("meta", "manifest") or {"packs": {}}
            h = self._shape(tx.get("meta", "packHistory"))
            cur = m.get("packs", {}).get(name)
            hist = h["history"].get(name, [])
            if cur is None:
                raise NothingToRollBack()
            if to_version is None:
                older = [e for e in hist if e["v"] < cur["v"]]
                if not older:
                    raise NothingToRollBack()
                target = max(older, key=lambda e: e["v"])
            else:
                found = [e for e in hist if e["v"] == to_version]
                if not found:
                    raise PackNotInHistory()
                target = found[0]
            if target["v"] == cur["v"]:
                return PublishResult(name=name, v=cur["v"], changed=False, rows=cur["rows"], bytes=cur["bytes"], gz=target.get("gz", 0))
            packs = {**m["packs"], name: {k: target[k] for k in ("v", "url", "sha256", "bytes", "rows", "publishedAt")}}
            h["last"][name] = {"action": "rollback", "from": cur["v"], "to": target["v"], "at": self.now()}
            tx.set("meta", "manifest", {**m, "packs": packs})
            tx.set("meta", "packHistory", h)
            return PublishResult(name=name, v=target["v"], changed=True, rows=target["rows"], bytes=target["bytes"], gz=target.get("gz", 0))

        return self.store.transaction(body)

    # ---- deferred rebuilds ----
    def _dirty(self, change: Callable[[set[str]], set[str]]) -> None:
        def body(tx) -> None:
            cur = set((tx.get("meta", "cmsDirty") or {}).get("names", []))
            tx.set("meta", "cmsDirty", {"names": sorted(change(cur))})

        self.store.transaction(body)

    def mark_dirty(self, names: list[str]) -> None:
        self._dirty(lambda cur: cur | set(names))

    def publish_pending(self, build: Callable[[str], dict]) -> list[PublishResult]:
        names = list((self.store.get("meta", "cmsDirty") or {}).get("names", []))
        out = [self.publish_pack(n, build(n)) for n in names]  # a failed build leaves every name dirty
        if names:
            self._dirty(lambda cur: cur - set(names))  # keeps names marked while these were building
        return out


def bump_config_version(pub: "Publisher") -> int:
    def body(tx) -> int:
        m = tx.get("meta", "manifest") or {"packs": {}}
        v = int(m.get("configV", 0)) + 1
        tx.set("meta", "manifest", {**m, "configV": v})
        return v

    return pub.store.transaction(body)
