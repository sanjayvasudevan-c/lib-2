"""Disk-backed pack and ambient audio storage under `PACKS_DIR`.

Preserves manifest versioning, SHA-256 verification, and last-5 history without
Firebase Storage or Firestore bytes documents.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

KEEP_HISTORY = 5
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def default_packs_dir() -> Path:
    env = os.environ.get("PACKS_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[3] / "packs-data"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class DiskPackStorage:
    """Stores versioned packs and ambient clips on disk under `root`."""

    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(root) if root is not None else default_packs_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "history").mkdir(parents=True, exist_ok=True)
        (self.root / "ambient").mkdir(parents=True, exist_ok=True)

    @property
    def manifest_path(self) -> Path:
        return self.root / "manifest.json"

    def _safe_path(self, base: Path, name: str) -> Path:
        if not _SAFE_NAME.match(name) or ".." in name:
            raise ValueError(f"invalid pack name: {name!r}")
        p = (base / name).resolve()
        if base.resolve() not in p.parents:
            raise ValueError(f"path traversal blocked: {name!r}")
        return p

    def get_manifest(self) -> dict:
        if not self.manifest_path.exists():
            return {"schemaVersion": 1, "updatedAt": None, "packs": {}, "ambient": {}}
        return json.loads(self.manifest_path.read_text("utf-8"))

    def save_manifest(self, manifest: dict) -> dict:
        manifest = {**manifest, "updatedAt": datetime.now(timezone.utc).isoformat()}
        tmp = self.manifest_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True), "utf-8")
        tmp.replace(self.manifest_path)
        return manifest

    def put_pack(self, name: str, data: bytes, *, content_type: str = "application/octet-stream") -> dict:
        target = self._safe_path(self.root, name)
        digest = sha256_hex(data)
        manifest = self.get_manifest()
        packs = manifest.setdefault("packs", {})
        prev = packs.get(name, {})
        version = int(prev.get("version", 0)) + 1

        # Archive previous version in history (keep last 5).
        hist_dir = self.root / "history" / name
        hist_dir.mkdir(parents=True, exist_ok=True)
        history = list(prev.get("history", []))
        if target.exists() and prev.get("version"):
            old_ver = prev["version"]
            (hist_dir / f"v{old_ver}.bin").write_bytes(target.read_bytes())
            history.append({"version": old_ver, "sha256": prev.get("sha256"), "size": prev.get("size")})
            history = history[-KEEP_HISTORY:]
            kept = {h["version"] for h in history}
            for f in hist_dir.glob("v*.bin"):
                try:
                    v = int(f.stem.lstrip("v"))
                    if v not in kept:
                        f.unlink()
                except ValueError:
                    pass

        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)

        entry = {
            "name": name,
            "version": version,
            "sha256": digest,
            "size": len(data),
            "contentType": content_type,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            "history": history,
        }
        packs[name] = entry
        self.save_manifest(manifest)
        return entry

    def get_pack(self, name: str) -> tuple[bytes, dict] | None:
        if name.startswith("ambient/"):
            clip = name.split("/", 1)[1]
            p = self._safe_path(self.root / "ambient", clip)
            meta = self.get_manifest().get("ambient", {}).get(clip)
            if not p.exists():
                return None
            return p.read_bytes(), meta or {"name": name, "contentType": "audio/mp4"}
        p = self._safe_path(self.root, name)
        if not p.exists() or not p.is_file():
            return None
        meta = self.get_manifest().get("packs", {}).get(name, {})
        return p.read_bytes(), meta

    def rollback_pack(self, name: str, version: int | None = None) -> dict:
        manifest = self.get_manifest()
        entry = manifest.get("packs", {}).get(name)
        if not entry:
            raise FileNotFoundError(name)
        history = list(entry.get("history", []))
        if not history:
            raise ValueError("no_history")
        chosen = next((h for h in reversed(history) if version is None or h["version"] == version), None)
        if chosen is None:
            raise FileNotFoundError(f"{name}@v{version}")
        hist_file = self.root / "history" / name / f"v{chosen['version']}.bin"
        if not hist_file.exists():
            raise FileNotFoundError(str(hist_file))
        data = hist_file.read_bytes()
        return self.put_pack(name, data, content_type=entry.get("contentType", "application/octet-stream"))

    def put_ambient(self, name: str, data: bytes, *, content_type: str = "audio/mp4") -> dict:
        target = self._safe_path(self.root / "ambient", name)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)
        manifest = self.get_manifest()
        ambient = manifest.setdefault("ambient", {})
        meta = {
            "name": name,
            "sha256": sha256_hex(data),
            "size": len(data),
            "contentType": content_type,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
        }
        ambient[name] = meta
        self.save_manifest(manifest)
        return meta
