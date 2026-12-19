#!/usr/bin/env python3
"""Import the accession register workbook (and note which titles have a summary) into PostgreSQL.

    python backend/scripts/import_catalog.py --dry-run      # plan only, no database
    python backend/scripts/import_catalog.py                # write (idempotent) to DATABASE_URL
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from dataclasses import dataclass, field

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))

from app.catalog.importer import CatalogDocs, build_documents, compute_availability, read_workbook  # noqa: E402,F401
from app.catalog.plan import (  # noqa: E402,F401  (re-exported: tests and other scripts import these from here)
    BATCH, COPY_CATALOG_FIELDS, DEMO_ID, WritePlan, _changed, apply_plan, load_existing, plan_writes,
    purge_demo)

REPO = HERE.parents[3]
DEFAULT_XLSX = REPO / "data" / "CIT_Library_Organized.xlsx"
DEFAULT_BOOKS_JSON = REPO / "data" / "books.json"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--xlsx", default=str(DEFAULT_XLSX))
    p.add_argument("--books-json", default=str(DEFAULT_BOOKS_JSON), help="books-summary json; '' to skip")
    p.add_argument("--dry-run", action="store_true", help="plan only; the database is not opened")
    p.add_argument("--purge-demo", action="store_true", help="delete demo copies (LIB1:CS01-1 style)")
    return p.parse_args(argv)


def open_store():
    from app.db.base import get_session_factory
    from app.db.sql_store import SqlStore

    return SqlStore(get_session_factory())


def run(store, xlsx=DEFAULT_XLSX, books_json=DEFAULT_BOOKS_JSON, *, purge: bool = False) -> dict:
    """Idempotent: a second run writes nothing."""
    summary_ids: set[str] = set()
    if books_json and pathlib.Path(books_json).exists():
        summary_ids = {b["title_id"] for b in json.loads(pathlib.Path(books_json).read_text())}
    docs = build_documents(read_workbook(xlsx), summary_ids)
    plan = plan_writes(docs, None if store is None else load_existing(store, docs))
    out = {"summary": docs.summary(), "plan": plan.stats}
    if store is not None:
        out["applied"] = apply_plan(store, plan)
        if purge:
            out["purged"] = {k: len(v) for k, v in purge_demo(store).items()}
    return out


def main(argv=None) -> int:
    args = parse_args(argv)
    out = run(None if args.dry_run else open_store(), args.xlsx, args.books_json, purge=args.purge_demo)
    print(json.dumps({"dryRun": args.dry_run, **out}, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
