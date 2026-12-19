"""FastAPI dependency seams for the CMS routes (tests override these)."""
from __future__ import annotations

from fastapi import Depends

from app.cms.store import CmsStore
from app.db.base import get_session_factory
from app.db.sql_store import SqlStore
from app.packs.disk_storage import DiskPackStorage
from app.packs.publisher import PackStorage, Publisher
from app.settings import Settings, get_settings


class _DiskPublisherAdapter:
    """Minimal PackStorage adapter backed by `DiskPackStorage` for Publisher."""

    def __init__(self, root: str | None = None) -> None:
        self._disk = DiskPackStorage(root)

    def put(self, name: str, data: bytes, content_type: str = "application/octet-stream") -> dict:
        return self._disk.put_pack(name, data, content_type=content_type)

    def get(self, name: str) -> bytes | None:
        found = self._disk.get_pack(name)
        return found[0] if found else None

    def put_manifest(self, manifest: dict) -> dict:
        return self._disk.save_manifest(manifest)

    def get_manifest(self) -> dict:
        return self._disk.get_manifest()

    def exists(self, name: str) -> bool:
        return self._disk.get_pack(name) is not None


def get_store(settings: Settings = Depends(get_settings)) -> CmsStore:
    return SqlStore(get_session_factory(settings.database_url))


def get_pack_storage(settings: Settings = Depends(get_settings), store: CmsStore = Depends(get_store)) -> PackStorage:
    return _DiskPublisherAdapter(settings.packs_dir or None)  # type: ignore[return-value]


def get_publisher(store: CmsStore = Depends(get_store), storage: PackStorage = Depends(get_pack_storage)) -> Publisher:
    return Publisher(store, storage)


def get_cms_service(store: CmsStore = Depends(get_store), publisher: Publisher = Depends(get_publisher)):
    from app.cms.service import CmsService

    return CmsService(store, publisher)


def get_optional_cms_service(settings: Settings = Depends(get_settings), store: CmsStore = Depends(get_store)):
    from app.cms.service import CmsService

    try:
        publisher = Publisher(store, get_pack_storage(settings, store))
    except Exception:
        return None
    return CmsService(store, publisher)
