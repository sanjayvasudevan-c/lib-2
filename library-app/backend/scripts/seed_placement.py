#!/usr/bin/env python3
"""First placement of every copy (design-v2 6.5): plan, review as CSV, apply.

    # 1. plan (touches nothing): writes placement-out/placement-<run>.csv + .summary.json, prints coverage
    python backend/scripts/seed_placement.py
    # 2. edit the CSV in Excel, then check it (still touches nothing):
    python backend/scripts/seed_placement.py --from-csv placement-out/placement-<run>.csv
    # 3. apply to the database (DATABASE_URL):
    python backend/scripts/seed_placement.py --apply

Idempotent: a second --apply of the same input writes nothing. Copies a librarian already placed (loc.source other
than 'seed') are left alone unless --reseed-confirmed. Geometry and the department table come from
seed/shelf-config.json (edit and re-run).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
from collections import Counter
from datetime import datetime, timezone

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parent))

import import_catalog as ic  # noqa: E402
from app.shelf.config import load_config, rules_document, shelf_documents, slot_key  # noqa: E402
from app.shelf.csvio import read_csv, validate_rows, write_csv  # noqa: E402
from app.shelf.placement import call_ranges_for, plan_placement  # noqa: E402

REPO = HERE.parents[3]
DEFAULT_CONFIG = HERE.parents[2] / "seed" / "shelf-config.json"
DEFAULT_OUT = HERE.parents[2] / "placement-out"
BATCH = 400


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--xlsx", default=str(ic.DEFAULT_XLSX))
    p.add_argument("--config", default=str(DEFAULT_CONFIG))
    p.add_argument("--out", default=str(DEFAULT_OUT))
    p.add_argument("--run-id")
    p.add_argument("--from-csv")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--reseed-confirmed", action="store_true")
    return p.parse_args(argv)


def load_inputs(xlsx):
    docs = ic.build_documents(ic.read_workbook(xlsx), set())
    return list(docs.copies.values()), docs.titles


def summarize(assign: dict, cfg, plan_summary: dict | None = None) -> dict:
    out = {}
    for s in cfg.shelves:
        n = sum(1 for v in assign.values() if v[0] == s.shelf_id)
        out[s.shelf_id] = {"copies": n, "hardCap": s.capacity, "fillPct": round(100.0 * n / s.capacity, 1)}
        if plan_summary:
            out[s.shelf_id].update({k: v for k, v in plan_summary[s.shelf_id].items() if k not in out[s.shelf_id]})
    return out


def make_plan(args, cfg):
    copies, titles = load_inputs(args.xlsx)
    by_id = {c["id"]: c for c in copies}
    plan = plan_placement(copies, titles, cfg)
    draft = {r.copy_id: (r.shelf_id, r.bay, r.row) for r in plan.rows}
    rep = {"copies": len(copies), "planned": len(plan.rows), "unplaced": plan.unplaced, "cseSplit": plan.cse_split}
    if not args.from_csv:
        rep["rejected"] = []
        return plan.rows, draft, plan.call_ranges, summarize(draft, cfg, plan.summary), rep, by_id
    res = validate_rows(read_csv(args.from_csv), cfg, by_id, draft)
    assign = {a["copyId"]: (a["shelfId"], a["bay"], a["row"]) for a in res.accepted}
    order = {s.shelf_id: s.order for s in cfg.shelves}
    ranges = call_ranges_for(((a["shelfId"], a["bay"], by_id[a["copyId"]].get("callNo")) for a in res.accepted), order)
    rep.update({"csv": args.from_csv, "accepted": len(res.accepted), "rejected": res.rejected, "movedVsDraft": res.moved,
                "overflowSlots": res.overflow_slots})
    return None, assign, ranges, summarize(assign, cfg), rep, by_id


def run_id_for(assign: dict, given: str | None) -> str:
    if given:
        return given
    h = hashlib.sha256(json.dumps(sorted(assign.items()), separators=(",", ":")).encode()).hexdigest()
    return h[:10]


def apply_to_db(db, cfg, assign, call_ranges, by_id, run_id, csv_path, summary, *, reseed_confirmed=False, now=None) -> dict:
    now = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    ids = sorted(by_id)
    existing = db.get_many("books", ids)
    final: dict = {}
    skipped = 0
    book_ops = []
    for cid in ids:
        old = (existing.get(cid) or {}).get("loc") or None
        want = assign.get(cid)
        if old and old.get("shelfId") and old.get("source") != "seed" and not reseed_confirmed:
            final[cid] = (old["shelfId"], old["bay"], old["row"])
            if want and want != final[cid]:
                skipped += 1
            continue
        if want is None:
            if old and old.get("shelfId"):
                final[cid] = (old["shelfId"], old["bay"], old["row"])
            continue
        final[cid] = want
        if old and (old.get("shelfId"), old.get("bay"), old.get("row"), old.get("source")) == (*want, "seed"):
            continue
        loc = {"shelfId": want[0], "bay": want[1], "row": want[2], "confirmedAt": now, "confirmedBy": "seed", "source": "seed"}
        book_ops.append(("books", cid, {"loc": loc, "shelfId": want[0], "row": want[2]}, ["loc", "shelfId", "row"]))

    ops, written = [], Counter()
    used: dict = {}
    for cid, (sh, bay, row) in final.items():
        used.setdefault(sh, Counter())[slot_key(bay, row)] += 1
    old_shelves = db.get_many("shelves", [s.shelf_id for s in cfg.shelves])
    for sid, doc in shelf_documents(cfg, {k: dict(v) for k, v in used.items()}).items():
        if old_shelves.get(sid) != doc:
            ops.append(("shelves", sid, doc, False))
            written["shelves"] += 1

    old_rules = db.get_many("config", ["shelfRules"]).get("shelfRules")
    new_rules = rules_document(cfg, call_ranges, (old_rules or {}).get("v", 0) or 1)
    if old_rules is None or {k: v for k, v in old_rules.items() if k != "v"} != {k: v for k, v in new_rules.items() if k != "v"}:
        new_rules["v"] = ((old_rules or {}).get("v", 0)) + 1
        ops.append(("config", "shelfRules", new_rules, False))
        written["rules"] += 1

    per_title: dict = {}
    for cid, slot in final.items():
        tid = by_id[cid]["titleId"]
        sh, bay, row = slot
        per_title.setdefault(tid, Counter())[f"{sh}:B{bay}:R{row}"] += 1
    old_titles = db.get_many("titles", sorted(per_title))
    for tid, cur in sorted(per_title.items()):
        mem = (old_titles.get(tid) or {}).get("locMemory") or {}
        counts = mem.get("counts") or dict(sorted(cur.items(), key=lambda kv: (-kv[1], kv[0]))[:5])
        home_key = sorted(cur.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        sh, b, r = home_key.rsplit(":", 2)
        home = {"shelfId": sh, "bay": int(b[1:]), "row": int(r[1:])}
        new = {"home": home, "counts": counts, "current": dict(cur), "lastAt": mem.get("lastAt") or now}
        if {k: mem.get(k) for k in ("home", "counts", "current")} != {k: new[k] for k in ("home", "counts", "current")}:
            ops.append(("titles", tid, {"locMemory": new}, ["locMemory"]))
            written["titles"] += 1

    model: dict = {}
    for cid, (sh, bay, _row) in final.items():
        dept = (by_id[cid].get("department") or "").upper()
        if dept:
            model.setdefault(dept, Counter())[f"{sh}:B{bay}"] += 1
    old_model = db.get_many("shelfModel", ["dept"]).get("dept") or {}
    new_counts = {d: dict(c) for d, c in model.items()}
    if old_model.get("counts") != new_counts:
        ops.append(("shelfModel", "dept", {"counts": new_counts, "processedUntil": old_model.get("processedUntil", "")}, False))
        written["shelfModel"] += 1

    if book_ops:
        events = []
        for i in range(0, len(book_ops), BATCH):
            n = min(BATCH, len(book_ops) - i)
            events.append(("locationEvents", f"seed-{run_id}-{i // BATCH}",
                           {"copyId": "(batch)", "from": None, "to": {"shelfId": "(batch)", "bay": 0, "row": 0}, "reason": "seed",
                            "accepted": True, "actorUid": "seed_placement", "at": now, "count": n, "run": run_id}, False))
        have = db.get_many("locationEvents", [e[1] for e in events])
        ops += [e for e in events if e[1] not in have]
        written["events"] = sum(1 for e in events if e[1] not in have)
    if db.get_many("placementRuns", [run_id]).get(run_id) is None and (book_ops or ops):
        ops.append(("placementRuns", run_id, {"createdAt": now, "by": "seed_placement", "status": "applied", "csvPath": str(csv_path),
                                              "summary": summary, "diffCounts": {"booksWritten": len(book_ops), "skippedConfirmed": skipped}}, False))
        written["run"] = 1

    allops = book_ops + ops
    for i in range(0, len(allops), BATCH):
        db.commit(allops[i:i + BATCH])
    written["books"] = len(book_ops)
    return {"written": dict(written), "skippedConfirmed": skipped, "totalWrites": len(allops)}


def main(argv=None) -> int:
    args = parse_args(argv)
    cfg = load_config(args.config)
    rows, assign, ranges, summary, rep, by_id = make_plan(args, cfg)
    run_id = run_id_for(assign, args.run_id)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    csv_path = pathlib.Path(args.from_csv) if args.from_csv else out / f"placement-{run_id}.csv"
    if rows is not None:
        write_csv(rows, csv_path)
    total = rep["copies"]
    placed = len(assign)
    report = {"runId": run_id, "csv": str(csv_path), "coveragePct": round(100.0 * placed / total, 2) if total else 100.0,
              "placed": placed, "totalCopies": total, "summary": summary, "plan": rep, "callRanges": len(ranges), "applied": False}
    (out / f"placement-{run_id}.summary.json").write_text(json.dumps(report, indent=2, sort_keys=True))
    if args.apply:
        report["applied"] = apply_to_db(ic.open_store(), cfg, assign, ranges, by_id, run_id, csv_path, summary,
                                        reseed_confirmed=args.reseed_confirmed)
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
