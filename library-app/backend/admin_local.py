#!/usr/bin/env python3
"""Library jobs run by hand on the server's database (there is no scheduler locally).

    python backend/admin_local.py run-due | publish-pending | recompute-roadmaps | shelf-model | weekly-draft-offline
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from datetime import datetime, timezone

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "scripts"))

COMMANDS = ("run-due", "publish-pending", "recompute-roadmaps", "shelf-model", "weekly-draft-offline")


class AdminLocalError(Exception):
    """A refusal; the message says why."""


def run_command(cmd: str, store, now: datetime | None = None, storage=None) -> dict:
    """Runs one command against a CmsStore. Idempotent: a second run writes nothing new."""
    from app.cms.service import CmsService
    from app.packs.disk_storage import DiskPackStorage
    from app.packs.publisher import Publisher

    now = now or datetime.now(timezone.utc)
    publisher = Publisher(store, storage if storage is not None else DiskPackStorage())
    cms = CmsService(store, publisher, now=lambda: now.isoformat(timespec="seconds"))
    if cmd == "run-due":
        done = cms.publish_due(actor="admin-local")
        return {"published": [o.id for o in done if o.ok], "failed": [o.id for o in done if not o.ok]}
    if cmd == "publish-pending":
        from app.packs.rebuild import build_named_pack
        from app.roadmaps.service import publish_pending_with_suggestions

        return publish_pending_with_suggestions(publisher, store, lambda n: build_named_pack(n, store), now.year)
    if cmd == "recompute-roadmaps":
        from app.roadmaps.service import recompute

        return recompute(store, publisher, now.year, actor="admin-local")
    if cmd == "shelf-model":
        import run_shelf_model

        return run_shelf_model.run(store)
    if cmd == "weekly-draft-offline":
        # Offline fixtures and the mock note writer only: no network, no model.
        from app.jobs.news_sources import FixtureSource
        from app.jobs.tech_weekly import MockModel, run_draft

        return {"techWeekly": run_draft(store, [FixtureSource()], MockModel(), now)}
    raise AdminLocalError(f"unknown command {cmd!r}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=COMMANDS)
    args = p.parse_args(argv)
    from app.db.base import get_session_factory
    from app.db.sql_store import SqlStore

    print(json.dumps(run_command(args.command, SqlStore(get_session_factory())), sort_keys=True, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
