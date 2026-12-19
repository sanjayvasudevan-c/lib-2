#!/usr/bin/env python3
"""Build the catalog pack and manifest into a folder.

    python backend/scripts/build_packs.py --out packs-out

Same content gives the same version (no bump). The running app publishes packs itself (admin publish /
`admin_local.py publish-pending`); this only writes files, for tests and inspection.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from datetime import datetime, timezone

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parent))

import import_catalog as ic  # noqa: E402
from app.catalog.importer import build_documents, read_workbook  # noqa: E402
from app.packs.builder import encode_pack, next_manifest  # noqa: E402
from app.packs.catalog import build_catalog_pack  # noqa: E402


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--xlsx", default=str(ic.DEFAULT_XLSX))
    p.add_argument("--books-json", default=str(ic.DEFAULT_BOOKS_JSON))
    p.add_argument("--out", default="packs-out")
    return p.parse_args(argv)


def load_titles(args) -> list[dict]:
    ids: set[str] = set()
    if args.books_json and pathlib.Path(args.books_json).exists():
        ids = {b["title_id"] for b in json.loads(pathlib.Path(args.books_json).read_text())}
    return list(build_documents(read_workbook(args.xlsx), ids).titles.values())


def main(argv=None) -> int:
    args = parse_args(argv)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    blob = encode_pack(build_catalog_pack(load_titles(args)))
    manifest_path = out / "manifest.json"
    prev = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    cur = ((prev or {}).get("packs") or {}).get("catalog")
    unchanged = bool(cur and cur["sha256"] == blob.sha256)
    v = cur["v"] if unchanged else (cur["v"] + 1 if cur else 1)
    url = cur["url"] if unchanged else f"catalog.v{v}.json.gz"
    manifest = next_manifest(prev, "catalog", blob, url, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if not unchanged:
        (out / url).write_bytes(blob.gz)
        manifest_path.write_text(json.dumps(manifest, indent=2))
    print(json.dumps({"v": v, "changed": not unchanged, "bytes": len(blob.gz), "out": str(out)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
