"""Write planning shared by the import script and the admin register import."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.catalog.importer import CatalogDocs, compute_availability

DEMO_ID = re.compile(r"^LIB1:[A-Z]+\d+-\d+$")
BATCH = 400
COPY_CATALOG_FIELDS = ("accNo", "titleId", "title", "author", "category", "department", "resourceType",
                       "callNo", "availDept", "dataFlags")


@dataclass
class WritePlan:
    ops: list = field(default_factory=list)  # (collection, id, data, merge)
    stats: dict = field(default_factory=dict)


def _changed(existing: dict | None, wanted: dict) -> bool:
    return existing is None or any(existing.get(k) != v for k, v in wanted.items())


def load_existing(db, docs: CatalogDocs) -> dict:
    return {
        "titles": db.get_many("titles", list(docs.titles)),
        "books": db.get_many("books", list(docs.copies)),
        "availability": db.get_many("availability", list(docs.availability)),
        "meta": db.get_many("meta", ["accession"]),
    }


def plan_writes(docs: CatalogDocs, existing: dict | None) -> WritePlan:
    ex = existing or {"titles": {}, "books": {}, "availability": {}, "meta": {}}
    plan = WritePlan()
    st = {"creates": 0, "updates": 0, "unchanged": 0}

    def add(col, doc_id, data, merge, old, wanted):
        if _changed(old, wanted):
            plan.ops.append((col, doc_id, data, merge))
            st["creates" if old is None else "updates"] += 1
        else:
            st["unchanged"] += 1

    for tid, t in docs.titles.items():
        add("titles", tid, t, True, ex["titles"].get(tid), t)
    merged_copies = []
    for cid, c in docs.copies.items():
        old = ex["books"].get(cid)
        if old is None:
            add("books", cid, c, False, None, c)
            merged_copies.append(c)
        else:
            wanted = {k: c[k] for k in COPY_CATALOG_FIELDS}
            add("books", cid, wanted, True, old, wanted)
            merged_copies.append({**c, "status": old.get("status", "on_shelf")})
    avail = compute_availability(docs.titles, merged_copies)
    for slug, a in avail.items():
        old = ex["availability"].get(slug)
        old_back = (old or {}).get("backOn", {})
        a["backOn"] = {t: v for t, v in old_back.items() if a["counts"].get(t, 0) == 0 and t in docs.titles}
        add("availability", slug, a, False, old, a)
    nxt = max(docs.max_acc_no + 1, (ex["meta"].get("accession") or {}).get("next", 0))
    add("meta", "accession", {"next": nxt}, False, ex["meta"].get("accession"), {"next": nxt})
    plan.stats = st | {"ops": len(plan.ops)}
    return plan


def apply_plan(db, plan: WritePlan, batch_size: int = BATCH) -> dict:
    for i in range(0, len(plan.ops), batch_size):
        db.commit(plan.ops[i:i + batch_size])
    return {"written": len(plan.ops)}


def purge_demo(db) -> dict:
    removed = {}
    for col in ("books", "bookCustody"):
        ids = [i for i in db.list_ids(col) if DEMO_ID.match(i)]
        for i in range(0, len(ids), BATCH):
            db.delete(col, ids[i:i + BATCH])
        removed[col] = sorted(ids)
    return removed
