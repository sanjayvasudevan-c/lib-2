#!/usr/bin/env python3
"""Load a local database with the real register and demo data. Safe to run again: it only adds what is missing.

    python scripts/seed_local.py        # from library-app/backend; uses DATABASE_URL and PACKS_DIR

Loads: schema migrations, one account per role (plus a second student), the Excel register with shelf placement,
books.json summaries, the topic vocabulary and title tags, seed/ content, ambient loops, demo loans in every
state, and the packs the app serves. Password for the demo accounts: SEED_PASSWORD (default DemoPass123!).
"""
from __future__ import annotations

import csv
import json
import os
import pathlib
import sys
import tempfile
from datetime import datetime, timezone

HERE = pathlib.Path(__file__).resolve()
BACKEND = HERE.parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(HERE.parent))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

import import_catalog as ic  # noqa: E402
import seed_placement as sp  # noqa: E402
import tag_titles  # noqa: E402
from app.auth_security import hash_password  # noqa: E402
from app.cms.books_json import import_books_json  # noqa: E402
from app.cms.service import CmsService  # noqa: E402
from app.db.base import get_session_factory  # noqa: E402
from app.db.models import User  # noqa: E402
from app.db.sql_store import SqlStore  # noqa: E402
from app.ops.core import OpsRules  # noqa: E402
from app.packs.disk_storage import DiskPackStorage  # noqa: E402
from app.packs.publisher import Publisher  # noqa: E402
from app.packs.rebuild import KNOWN, build_named_pack  # noqa: E402
from app.reels.ambient_seed import upload_ambient  # noqa: E402
from app.roadmaps.service import publish_pending_with_suggestions  # noqa: E402
from app.samples.content import load_content  # noqa: E402
from app.samples.loans import ensure_sample_loans  # noqa: E402
from app.settings import get_settings  # noqa: E402

PASSWORD = os.environ.get("SEED_PASSWORD", "DemoPass123!")
TOPICS = BACKEND.parent / "seed" / "topics" / "topics.csv"
CLUB = "sample-tech-circle"
# uid, email local part, role, clubId, name, department
ACCOUNTS = (
    ("demo-student", "student", "student", None, "Priya Student", "CSE"),
    ("demo-student-2", "student2", "student", None, "Ravi Student", "ECE"),
    ("demo-admin", "admin", "admin", None, "Arun Admin", "Library"),
    ("demo-editor", "editor", "editor", None, "Meera Editor", "ECE"),
    ("demo-club-owner", "clubowner", "club_owner", CLUB, "Karthik Club Lead", "CSE"),
)


def migrate(database_url: str) -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "app" / "db" / "alembic"))
    os.environ["DATABASE_URL"] = database_url
    command.upgrade(cfg, "head")


def seed_accounts(session_factory, domain: str) -> list[dict]:
    """Creates the missing accounts. An existing account is left as it is (password, role, disabled flag)."""
    out = []
    with session_factory() as s, s.begin():
        for uid, local, role, club, name, dept in ACCOUNTS:
            email = f"{local}@{domain}"
            user = s.get(User, uid) or s.query(User).filter_by(email=email).first()
            if user is None:
                user = User(uid=uid, email=email, password_hash=hash_password(PASSWORD), name=name, department=dept,
                            role=role, club_id=club, email_verified=True, disabled=False)
                s.add(user)
            out.append({"uid": user.uid, "email": user.email, "role": user.role, "name": user.name})
    return out


# Placeholder documents an earlier version of this script wrote in shapes the app cannot read (a roadmap without a slug).
OLD_PLACEHOLDERS = (("clubs", "coding-club"), ("posts", "welcome-article"), ("reels", "reel-demo-1"),
                    ("roadmaps", "devops-basics"), ("weeklyIssues", "2026-W51"))


def archive_old_placeholders(store) -> int:
    """Archived, not deleted, so they stay out of the packs; a document edited through the app is left alone."""
    n = 0
    for col, doc_id in OLD_PLACEHOLDERS:
        doc = store.get(col, doc_id)
        if doc and doc.get("status") == "published" and not doc.get("updatedBy") and not doc.get("isMock"):
            store.set(col, doc_id, {"status": "archived"}, merge=True)
            n += 1
    return n


def seed_topics(store) -> int:
    created = 0
    with open(TOPICS, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if store.get("topics", r["slug"]) is None:
                store.set("topics", r["slug"], {"slug": r["slug"], "name": r["name"], "status": "published", "version": 1})
                created += 1
    return created


def seed_placement(store) -> dict:
    args = sp.parse_args(["--out", str(pathlib.Path(tempfile.gettempdir()) / "library-seed-placement"), "--run-id", "seed-local"])
    cfg = sp.load_config(args.config)
    _, assign, ranges, summary, _, by_id = sp.make_plan(args, cfg)
    return sp.apply_to_db(store, cfg, assign, ranges, by_id, args.run_id, "seed_local", summary)


def publish_packs(store, publisher, now: datetime, catalog_changed: bool) -> list[str]:
    weekly = [f"weekly-{d['id']}" for d in store.list("weeklyIssues") if d.get("status") == "published"]
    have = publisher.manifest().get("packs", {})
    missing = [n for n in (*KNOWN, *weekly) if n != "assistant" and n not in have]
    publisher.mark_dirty(missing + (["catalog"] if catalog_changed else []))
    publish_pending_with_suggestions(publisher, store, lambda n: build_named_pack(n, store), now.year, actor="seed")
    return sorted(publisher.manifest()["packs"])


def run(store, session_factory, storage, domain: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    publisher = Publisher(store, storage)
    cms = CmsService(store, publisher, lambda: set(store.list_ids("titles")), lambda: now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    accounts = seed_accounts(session_factory, domain)
    if store.get("config", "rules") is None:
        store.set("config", "rules", {k: getattr(OpsRules(), k) for k in ("loanDays", "renewalDays", "maxRenewals")})

    archived = archive_old_placeholders(store)
    catalog = ic.run(store)
    placement = seed_placement(store)
    topics = seed_topics(store)
    books = json.loads(pathlib.Path(ic.DEFAULT_BOOKS_JSON).read_text(encoding="utf-8"))
    summaries = import_books_json(cms, books, mode="publish", actor="seed")
    content = load_content(cms, apply=True, actor="seed")
    tags = tag_titles.run(tag_titles.parse_args(["--source", "db", "--apply"]), store)
    ambient = upload_ambient(storage, store)
    students = [{"uid": a["uid"], "studentId": a["email"].split("@")[0].upper(), "name": a["name"]}
                for a in accounts if a["role"] == "student"]
    loans = ensure_sample_loans(store, now, students=students)
    packs = publish_packs(store, publisher, now, catalog["applied"]["written"] > 0)
    return {
        "accounts": [a["email"] for a in accounts],
        "oldPlaceholdersArchived": archived,
        "titles": len(store.list_ids("titles")), "copies": len(store.list_ids("books")),
        "catalogWritten": catalog["applied"]["written"], "placementWrites": placement["totalWrites"],
        "topicsCreated": topics, "summariesPublished": len(summaries.published), "titlesTagged": tags["titlesChanged"],
        "contentRejected": {t: v["rejected"] for t, v in content.items() if v["rejected"]},
        "ambient": ambient.get("uploaded"), "loans": loans, "packs": packs,
    }


def main() -> int:
    settings = get_settings()
    if not settings.is_dev:
        print("seed_local.py creates accounts with a published demo password: it runs only with APP_ENV=dev.", file=sys.stderr)
        return 2
    migrate(settings.database_url)
    sf = get_session_factory(settings.database_url)
    out = run(SqlStore(sf), sf, DiskPackStorage(settings.packs_dir or None), settings.college_domain or "college.edu")
    print(json.dumps(out, indent=2))
    print(f"Demo accounts password: {PASSWORD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
