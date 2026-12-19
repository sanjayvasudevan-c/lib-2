"""FastAPI dependency seams for the CMS routes (tests override these)."""
from __future__ import annotations

from fastapi import Depends

from app.cms.store import CmsStore
from app.db.base import get_session_factory
from app.db.sql_store import SqlStore
from app.packs.disk_storage import DiskPackStorage
from app.packs.publisher import PackStorage, Publisher
from app.settings import Settings, get_settings


def get_store(settings: Settings = Depends(get_settings)) -> CmsStore:
    return SqlStore(get_session_factory(settings.database_url))


def get_pack_storage(settings: Settings = Depends(get_settings)) -> PackStorage:
    return DiskPackStorage(settings.packs_dir or None)


def get_publisher(store: CmsStore = Depends(get_store), storage: PackStorage = Depends(get_pack_storage)) -> Publisher:
    return Publisher(store, storage)


def get_cms_service(store: CmsStore = Depends(get_store), publisher: Publisher = Depends(get_publisher)):
    from app.cms.service import CmsService

    return CmsService(store, publisher)


def get_optional_cms_service(settings: Settings = Depends(get_settings), store: CmsStore = Depends(get_store)):
    from app.cms.service import CmsService

    try:
        publisher = Publisher(store, get_pack_storage(settings))
    except Exception:
        return None
    return CmsService(store, publisher)
