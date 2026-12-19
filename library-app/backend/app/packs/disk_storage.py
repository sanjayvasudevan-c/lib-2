"""Published packs and ambient clips on disk under `PACKS_DIR` (the `PackStorage` of the Publisher).

The manifest and version history live in the database (`meta/manifest`, `meta/packHistory`); this only holds bytes.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from app.packs.builder import PackBlob

KEEP_FILES = 5  # the Publisher keeps the same number of versions for rollback
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


class PackMissing(Exception):
    pass


def default_packs_dir() -> Path:
    env = os.environ.get("PACKS_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[3] / "packs-data"


class DiskPackStorage:
    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(root) if root else default_packs_dir()

    def _path(self, sub: str, name: str) -> Path:
        if not _SAFE_NAME.match(name) or ".." in name:
            raise ValueError(f"invalid pack name: {name!r}")
        return self.root / sub / name

    def _write(self, path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)

    def upload(self, name: str, v: int, blob: PackBlob) -> str:
        self._write(self._path("packs", f"{name}.v{int(v)}.json.gz"), blob.gz)
        old = self._path("packs", f"{name}.v{int(v) - KEEP_FILES}.json.gz")
        old.unlink(missing_ok=True)
        return f"/v1/packs/{name}?v={int(v)}"

    def read(self, name: str, v: int) -> bytes:
        """Gzipped JSON of one version."""
        path = self._path("packs", f"{name}.v{int(v)}.json.gz")
        if not path.is_file():
            raise PackMissing(f"{name}@v{v}")
        return path.read_bytes()

    def put_ambient(self, name: str, data: bytes) -> str:
        self._write(self._path("ambient", name), data)
        return f"/v1/packs/ambient/{name}"

    def get_ambient(self, name: str) -> bytes | None:
        path = self._path("ambient", name)
        return path.read_bytes() if path.is_file() else None
