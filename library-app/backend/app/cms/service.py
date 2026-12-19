"""CMS service: validate, publish, unpublish, approve, scheduled publish, sample removal, settings."""
from __future__ import annotations

import gzip
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from app.cms.audit import audit
from app.cms.registry import COLLECTIONS, TYPE_INFO, collection_for, packs_for, type_of_doc
from app.cms.specs import SPECS
from app.cms.store import CmsStore
from app.cms.types import Ctx, Issue
from app.cms.validate import parse_iso, validate
from app.packs.publisher import Publisher, bump_config_version
from app.packs.rebuild import build_named_pack

# Which reference sets a type's validation needs (others are skipped, so a publish does not scan everything).
NEEDS = {
    "article": {"topic", "title", "club"}, "podcast": {"topic", "title", "club"}, "event": {"topic", "title", "club"},
    "titleContent": {"title"}, "reel": {"title", "topic", "stage", "post", "issue"},
    "roadmap": {"title", "topic"}, "weeklyIssue": {"title", "topic"}, "club": set(), "topic": set(), "settings": set(), "loanRules": set(),
}


class ContentInvalid(Exception):
    code = "content_invalid"

    def __init__(self, issues: list[Issue]):
        super().__init__("content_invalid")
        self.issues = issues


class DocNotFound(Exception):
    code = "doc_not_found"


class UnknownTopic(Exception):
    code = "unknown_topic"

    def __init__(self, slugs: list[str]):
        super().__init__("unknown_topic")
        self.slugs = slugs


@dataclass
class PublishOutcome:
    id: str
    status: str
    packs: list[dict] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    ok: bool = True


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def title_ids_from_catalog_pack(publisher: Publisher, store: CmsStore) -> set[str]:
    """Title ids from the current catalog pack in Storage (no per-title reads); falls back to the titles collection."""
    entry = publisher.manifest().get("packs", {}).get("catalog")
    if entry:
        try:
            pack = json.loads(gzip.decompress(publisher.storage.read("catalog", entry["v"])))
            col = pack["cols"].index("id")
            return {r[col] for r in pack["rows"]}
        except Exception:  # missing object or bad pack: use the collection
            pass
    return {t["id"] for t in store.list("titles")}


class CmsService:
    def __init__(self, store: CmsStore, publisher: Publisher, title_ids: Callable[[], set[str]] | None = None,
                 now: Callable[[], str] = _now) -> None:
        self.store, self.publisher, self.now = store, publisher, now
        self._title_ids = title_ids or (lambda: title_ids_from_catalog_pack(publisher, store))

    # ---- context and validation ----
    def validation_ctx(self, type_: str, publishing: bool = False) -> Ctx:
        need = NEEDS.get(type_, set())
        ctx = Ctx(now=self.now(), publishing=publishing)
        if "title" in need:
            ctx.title_ids = self._title_ids()
        if "topic" in need:
            ctx.topic_slugs = {r["id"] for r in self.store.list("topics")}
        if "club" in need:
            ctx.club_ids = {r["id"] for r in self.store.list("clubs")}
        if "post" in need:
            ctx.post_ids = {r["id"] for r in self.store.list("posts")}
        if "stage" in need:
            ctx.stage_ids = {f"{r.get('slug', r['id'])}/{s.get('id')}" for r in self.store.list("roadmaps") for s in r.get("stages", [])}
        if "issue" in need:
            ctx.issue_ids = {r["id"] for r in self.store.list("weeklyIssues")}
        return ctx

    def validate_doc(self, type_: str, value: dict, publishing: bool = False) -> list[Issue]:
        return validate(SPECS[type_], value, self.validation_ctx(type_, publishing))

    # ---- low-level doc access ----
    def load(self, type_: str, id_: str) -> dict:
        col = collection_for(type_)
        doc = self.store.get(col, id_)
        if doc is None or (col == "posts" and doc.get("kind", type_) != type_):
            raise DocNotFound(id_)
        return {**doc, "id": id_}

    def write_doc(self, type_: str, id_: str, doc: dict) -> None:
        data = {k: v for k, v in doc.items() if k != "id"}
        if collection_for(type_) == "posts":
            data["kind"] = type_
        self.store.set(collection_for(type_), id_, data)

    # ---- publish / unpublish ----
    def _check_publishable(self, type_: str, doc: dict) -> list[Issue]:
        issues = self.validate_doc(type_, doc, publishing=True)
        if type_ in ("article", "podcast", "event"):
            club = self.store.get("clubs", doc.get("clubId", ""))
            if club is not None and club.get("status") != "published":
                issues = sorted(set(issues) | {("clubId", "club_not_published")})
        return issues

    def _publish_docs(self, type_: str, ids: list[str], actor: str, action: str) -> tuple[list[PublishOutcome], set[str]]:
        outcomes, affected = [], set()
        for id_ in ids:
            try:
                doc = self.load(type_, id_)
            except DocNotFound:
                outcomes.append(PublishOutcome(id_, "missing", issues=[("", "doc_not_found")], ok=False))
                continue
            issues = self._check_publishable(type_, doc)
            if issues:
                outcomes.append(PublishOutcome(id_, doc.get("status", "draft"), issues=issues, ok=False))
                continue
            now = self.now()
            new = {**doc, "status": "published", "publishedAt": now, "publishedBy": actor, "version": int(doc.get("version", 0)) + 1}
            new.pop("publishAt", None)
            new.pop("scheduleError", None)
            self.write_doc(type_, id_, new)
            if type_ == "titleContent" and self.store.get("titles", id_) is not None:
                self.store.set("titles", id_, {"hasContent": True}, merge=True)
            audit(self.store, {"actorUid": actor, "action": action, "target": f"{type_}/{id_}", "summary": f"v{new['version']}"})
            affected.update(packs_for(type_, new))
            outcomes.append(PublishOutcome(id_, "published"))
        return outcomes, affected

    def _rebuild(self, names: set[str], defer: bool) -> list[dict]:
        names = set(names)
        results: list[dict] = []
        if "catalog" in names:  # 4k+ title reads: always left to "publish pending"
            self.publisher.mark_dirty(["catalog"])
            names.discard("catalog")
        if defer:
            self.publisher.mark_dirty(sorted(names))
            return results
        for n in sorted(names):
            results.append(dict(self.publisher.publish_pack(n, build_named_pack(n, self.store))))
        return results

    def publish(self, type_: str, id_: str, actor: str, defer: bool = False) -> PublishOutcome:
        outs, affected = self._publish_docs(type_, [id_], actor, "content.publish")
        out = outs[0]
        if not out.ok:
            if out.issues == [("", "doc_not_found")]:
                raise DocNotFound(id_)
            raise ContentInvalid(out.issues)
        out.packs = self._rebuild(affected, defer)
        return out

    def approve(self, type_: str, ids: list[str], actor: str) -> list[PublishOutcome]:
        outs, affected = self._publish_docs(type_, ids, actor, "content.approve")
        packs = self._rebuild(affected, False) if affected else []
        for o in outs:
            if o.ok:
                o.packs = packs
        return outs

    def unpublish(self, type_: str, id_: str, actor: str, defer: bool = False) -> PublishOutcome:
        doc = self.load(type_, id_)
        new = {**doc, "status": "draft", "unpublishedAt": self.now(), "version": int(doc.get("version", 0)) + 1}
        self.write_doc(type_, id_, new)
        if type_ == "titleContent" and self.store.get("titles", id_) is not None:
            self.store.set("titles", id_, {"hasContent": False}, merge=True)
        audit(self.store, {"actorUid": actor, "action": "content.unpublish", "target": f"{type_}/{id_}", "summary": f"v{new['version']}"})
        return PublishOutcome(id_, "draft", packs=self._rebuild(set(packs_for(type_, new)), defer))

    # ---- scheduled publish ----
    def publish_due(self, actor: str = "scheduler") -> list[PublishOutcome]:
        now_ms = parse_iso(self.now())
        done: list[PublishOutcome] = []
        affected: set[str] = set()
        for col in COLLECTIONS:
            for doc in self.store.list(col, where=[("publishAt", "<=", self.now())]):
                at = parse_iso(doc["publishAt"]) if isinstance(doc.get("publishAt"), str) else None
                if doc.get("status") != "draft" or at is None or now_ms is None or at > now_ms:
                    continue
                type_ = type_of_doc(col, doc)
                outs, aff = self._publish_docs(type_, [doc["id"]], actor, "content.publish")
                if outs[0].ok:
                    affected |= aff
                else:
                    self.store.set(col, doc["id"], {"scheduleError": [list(i) for i in outs[0].issues]}, merge=True)
                done.append(outs[0])
        if affected:
            self._rebuild(affected, False)
        return done

    # ---- sample content ----
    def remove_samples(self, actor: str) -> dict:
        archived, affected = 0, set()
        for col in COLLECTIONS:
            for doc in self.store.list(col, where=[("isMock", "==", True)]):
                if doc.get("status") == "archived":
                    continue
                type_ = type_of_doc(col, doc)
                new = {k: v for k, v in doc.items() if k != "id"}
                new.update(status="archived", version=int(doc.get("version", 0)) + 1, archivedAt=self.now())
                self.store.set(col, doc["id"], new)
                if type_ == "titleContent" and self.store.get("titles", doc["id"]) is not None:
                    self.store.set("titles", doc["id"], {"hasContent": False}, merge=True)
                affected.update(packs_for(type_, doc))
                archived += 1
        packs = self._rebuild(affected, False) if affected else []
        audit(self.store, {"actorUid": actor, "action": "content.remove_samples", "target": "all", "summary": f"archived={archived}"})
        return {"archived": archived, "packs": packs}

    # ---- settings ----
    def save_settings(self, value: dict, actor: str) -> dict:
        issues = validate(SPECS["settings"], value, Ctx(now=self.now()))
        if issues:
            raise ContentInvalid(issues)
        v = value
        doc = {
            "quietHours": {"start": v["quietStart"], "end": v["quietEnd"]},
            "reelSessionSize": v["reelSessionSize"], "reelSessionsPerDay": v["reelSessionsPerDay"],
            "assistantDailyLimit": v["assistantDailyLimit"], "xpWeeklyCap": v["xpWeeklyCap"], "ambientDefault": v["ambientDefault"],
        }
        # merge=True keeps any field an earlier save stored.
        for k in ("opusPerUserPerDay", "assistantMonthlyBudgetUsd"):
            if k in v:
                doc[k] = v[k]
        if "modelCheap" in v and "modelDeep" in v:
            doc["models"] = {"cheap": v["modelCheap"], "deep": v["modelDeep"]}
        self.store.set("config", "app", doc, merge=True)
        config_v = bump_config_version(self.publisher)
        audit(self.store, {"actorUid": actor, "action": "settings.save", "target": "config/app", "summary": f"configV={config_v}"})
        return {"configV": config_v, "config": doc}

    def save_loan_rules(self, value: dict, actor: str) -> dict:
        """config/rules: read directly by the renew and reminder code, so no config version bump."""
        issues = validate(SPECS["loanRules"], value, Ctx(now=self.now()))
        if issues:
            raise ContentInvalid(issues)
        doc = {f["key"]: value[f["key"]] for f in SPECS["loanRules"].fields}
        self.store.set("config", "rules", doc, merge=True)
        audit(self.store, {"actorUid": actor, "action": "loanRules.save", "target": "config/rules",
                           "summary": ",".join(f"{k}={v}" for k, v in doc.items())})
        return {"rules": doc}

    # ---- title topics (human edits always win over the tagger) ----
    def set_title_topics(self, title_id: str, add: list[str], remove: list[str], actor: str) -> list[dict]:
        from app.topics.tagger import _sort_key

        title = self.store.get("titles", title_id)
        if title is None:
            raise DocNotFound(title_id)
        known = {r["id"] for r in self.store.list("topics")}
        unknown = sorted({s for s in [*add, *remove] if s not in known})
        if unknown:
            raise UnknownTopic(unknown)
        overlap = sorted(set(add) & set(remove))
        if overlap:
            raise UnknownTopic(overlap)
        topics = [e for e in title.get("topics") or [] if e["slug"] not in set(add) | set(remove)]
        topics += [{"slug": s, "source": "admin"} for s in sorted(set(add))]
        removed = (set(title.get("topicsRemoved") or []) | set(remove)) - set(add)
        topics.sort(key=_sort_key)
        self.store.set("titles", title_id, {"topics": topics, "topicsRemoved": sorted(removed)}, merge=True)
        self.publisher.mark_dirty(["catalog"])
        audit(self.store, {"actorUid": actor, "action": "title.topics", "target": f"titles/{title_id}",
                           "summary": f"add={len(add)} remove={len(remove)}"})
        return topics

    @staticmethod
    def new_id() -> str:
        return uuid.uuid4().hex[:20]
