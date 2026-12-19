"""Rebuild a named pack from the current published documents."""
from __future__ import annotations

from app.cms.store import CmsStore
from app.packs import content as C
from app.packs.catalog import build_catalog_pack
from app.packs.hub import hub_rows

KNOWN = ("catalog", "content", "chapters", "topics", "hub", "reels", "roadmaps", "assistant")


class UnknownPack(Exception):
    code = "unknown_pack"


def is_known(name: str) -> bool:
    return name in KNOWN or (name.startswith("weekly-") and len(name) > 7)


def build_named_pack(name: str, store: CmsStore) -> dict:
    if name == "catalog":
        return build_catalog_pack(store.list("titles"))
    if name == "content":
        return C.build_pack("content", C.content_rows(store.list("titleContent")))
    if name == "chapters":
        return C.build_pack("chapters", C.chapters_rows(store.list("titleContent")))
    if name == "topics":
        return C.build_pack("topics", C.topics_rows(store.list("topics")))
    if name == "hub":
        return C.build_pack("hub", hub_rows(store.list("clubs"), store.list("posts")))
    if name == "reels":
        return C.build_pack("reels", C.reels_rows(store.list("reels")))
    if name == "roadmaps":
        return C.build_pack("roadmaps", C.roadmaps_rows(store.list("roadmaps")))
    if name == "assistant":  # the intent classifier's weights, trained from the other packs' documents
        from app.assistant.packbuild import build_assistant_pack, source_packs

        return build_assistant_pack(source_packs(store))
    if name.startswith("weekly-") and len(name) > 7:
        return C.build_pack("weekly", C.weekly_rows(store.get("weeklyIssues", name[7:])))
    raise UnknownPack(name)
