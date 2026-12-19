#!/usr/bin/env python3
"""Validate or load the mock content seeds in seed/content (see seed/content/README.md).

    python backend/scripts/seed_content.py                      # dry run (default): imports into memory, writes nothing
    python backend/scripts/seed_content.py --apply [--publish]  # into DATABASE_URL, same import path as the admin import
Exit code 1 when any row is invalid, not mock, or points to a title that does not exist.
"""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parent))

from app.samples.content import SEED_ROOT, SeedError, check_rows, expand_dirs, load_content, read_seed_dir  # noqa: E402

REPO = HERE.parents[3]
TITLES_CSV = REPO / "data" / "titles.csv"
TOPICS_CSV = SEED_ROOT / "topics" / "topics.csv"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dirs", default=str(SEED_ROOT / "content"))
    p.add_argument("--apply", action="store_true", help="write to the target (default is a dry run)")
    p.add_argument("--publish", action="store_true", help="with --apply: publish instead of importing drafts")
    return p.parse_args(argv)


def catalog_title_ids() -> set[str]:
    with open(TITLES_CSV, encoding="utf-8", newline="") as f:
        return {r["Title_ID"] for r in csv.DictReader(f)}


def memory_service(title_ids: set[str]):
    """A CmsService on in-memory ports, with the real topic vocabulary and catalog ids, for dry runs."""
    from app.cms.service import CmsService
    from app.cms.store import MemoryStore
    from app.packs.publisher import MemoryPackStorage, Publisher

    store = MemoryStore()
    with open(TOPICS_CSV, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            store.set("topics", r["slug"], {"slug": r["slug"], "name": r["name"], "status": "published", "version": 1})
    return CmsService(store, Publisher(store, MemoryPackStorage()), lambda: set(title_ids), lambda: "2026-12-12T00:00:00Z")


def db_service():
    from app.cms.deps import get_pack_storage
    from app.cms.service import CmsService
    from app.db.base import get_session_factory
    from app.db.sql_store import SqlStore
    from app.packs.publisher import Publisher
    from app.settings import get_settings

    store = SqlStore(get_session_factory())
    return CmsService(store, Publisher(store, get_pack_storage(get_settings())), lambda: set(store.list_ids("titles")))


def report_problems(report: dict) -> list[str]:
    out = []
    for type_, e in report.items():
        for r in e.get("rejected", []):
            out.append(f"{type_} row {r.get('row', r.get('key'))} ({r.get('key')}): {r['issues']}")
        for r in e.get("publishFailed", []):
            out.append(f"{type_} not publishable: {r}")
    return out


def main(argv=None) -> int:
    args = parse_args(argv)
    root = pathlib.Path(args.dirs)
    dirs = expand_dirs(root)
    problems: list[str] = []
    try:
        merged: dict[str, list[dict]] = {}
        for d in dirs:
            for t, rows in read_seed_dir(d).items():
                merged.setdefault(t, []).extend(rows)
    except SeedError as exc:
        print(f"seed error: {exc}", file=sys.stderr)
        return 1
    problems += check_rows(merged)

    svc = memory_service(catalog_title_ids())
    report = load_content(svc, dirs, apply=True, require_mock=False, mode="publish")  # in-memory: validates everything
    problems += report_problems(report)
    summary = {t: {"rows": e["rows"]} for t, e in report.items()}
    if problems:
        print(json.dumps({"ok": False, "problems": problems}, indent=2), file=sys.stderr)
        return 1
    if not args.apply:
        print(json.dumps({"dryRun": True, "ok": True, "types": summary}, indent=2))
        return 0

    real = load_content(db_service(), dirs, apply=True, require_mock=True, mode="publish" if args.publish else "draft")
    print(json.dumps({"dryRun": False, "applied": real}, indent=2, default=str))
    return 1 if report_problems(real) else 0


if __name__ == "__main__":
    sys.exit(main())
