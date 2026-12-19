"""Publish packs: upload first, then re-point the manifest; keep the last 5 versions for rollback."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Callable, Protocol

from app.cms.store import CmsStore
from app.packs.builder import PackBlob, encode_pack, history_entry

KEEP = 5
_LOCK = threading.RLock()  # one writer for manifest + history (read-modify-write)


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

    def _history(self) -> dict:
        h = self.store.get("meta", "packHistory") or {}
        return {"nextV": dict(h.get("nextV", {})), "history": {k: list(v) for k, v in h.get("history", {}).items()},
                "last": dict(h.get("last", {}))}

    def status(self) -> dict:
        m, h = self.manifest(), self._history()
        names = sorted(set(m.get("packs", {})) | set(h["history"]))
        return {"packs": {n: {"current": m.get("packs", {}).get(n), "history": h["history"].get(n, [])} for n in names},
                "dirty": list((self.store.get("meta", "cmsDirty") or {}).get("names", [])), "configV": m.get("configV", 0)}

    # ---- writes ----
    def publish_pack(self, name: str, pack: dict) -> PublishResult:
        blob = encode_pack(pack)
        with _LOCK:
            m, h = self.manifest(), self._history()
            cur = m.get("packs", {}).get(name)
            if cur and cur.get("sha256") == blob.sha256:
                return PublishResult(name=name, v=cur["v"], changed=False, rows=blob.rows, bytes=blob.bytes, gz=len(blob.gz))
            hist = h["history"].get(name, [])
            if cur and all(e["v"] != cur["v"] for e in hist):
                hist.insert(0, cur)  # a pack published before history existed
            cands = [h["nextV"].get(name, 1)] + ([cur["v"] + 1] if cur else []) + [e["v"] + 1 for e in hist]
            v = max(cands)
            url = self.storage.upload(name, v, blob)  # object first: the manifest never points at a missing file
            entry = history_entry(v, url, blob, self.now())
            hist = [entry, *hist][:KEEP]
            h["history"][name] = hist
            h["nextV"][name] = v + 1
            packs = {**m.get("packs", {}), name: {k: entry[k] for k in ("v", "url", "sha256", "bytes", "rows", "publishedAt")}}
            self.store.commit([("meta", "manifest", {**m, "packs": packs}, False),
                               ("meta", "packHistory", h, False)])
            return PublishResult(name=name, v=v, changed=True, rows=blob.rows, bytes=blob.bytes, gz=len(blob.gz))

    def rollback(self, name: str, to_version: int | None = None) -> PublishResult:
        with _LOCK:
            m, h = self.manifest(), self._history()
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
            self.store.commit([("meta", "manifest", {**m, "packs": packs}, False), ("meta", "packHistory", h, False)])
            return PublishResult(name=name, v=target["v"], changed=True, rows=target["rows"], bytes=target["bytes"], gz=target.get("gz", 0))

    # ---- deferred rebuilds ----
    def mark_dirty(self, names: list[str]) -> None:
        with _LOCK:
            cur = (self.store.get("meta", "cmsDirty") or {}).get("names", [])
            self.store.set("meta", "cmsDirty", {"names": sorted(set(cur) | set(names))})

    def publish_pending(self, build: Callable[[str], dict]) -> list[PublishResult]:
        with _LOCK:
            names = list((self.store.get("meta", "cmsDirty") or {}).get("names", []))
            out = [self.publish_pack(n, build(n)) for n in names]
            if names:
                self.store.set("meta", "cmsDirty", {"names": []})
            return out


def bump_config_version(pub: "Publisher") -> int:
    with _LOCK:
        m = pub.manifest()
        v = int(m.get("configV", 0)) + 1
        pub.store.set("meta", "manifest", {**m, "configV": v})
        return v
