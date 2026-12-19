"""Local development has no cron: run the server's jobs once at startup and then periodically.

Every step is safe to repeat (notices are flagged on the loan, stats are recomputed, a weekly draft is only created
when the week has none) and isolated: one failing step is logged and does not stop the others. Offline only.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone

from app.cms.service import CmsService
from app.jobs.news_sources import FixtureSource
from app.jobs.tech_weekly import MockModel, iso_week, run_draft
from app.ops.service import publish_due_step, run_morning, run_nightly_stats
from app.packs.publisher import Publisher
from app.roadmaps.service import recompute_step

log = logging.getLogger("dev_scheduler")
INTERVAL_S = 300


def _weekly(store, now: datetime) -> dict:
    if store.get("weeklyIssues", iso_week(now)):
        return {"skipped": "exists"}
    return run_draft(store, [FixtureSource()], MockModel(), now)


def run_due_jobs(store, storage, notifier, now: datetime) -> dict:
    cms = CmsService(store, Publisher(store, storage))
    steps = {
        "publishDue": lambda: publish_due_step(cms),
        "morning": lambda: run_morning(store, notifier, now),
        "nightly": lambda: run_nightly_stats(store, now),
        "roadmaps": lambda: recompute_step(cms, now.year),
        "weekly": lambda: _weekly(store, now),
    }
    out = {}
    for name, step in steps.items():
        try:
            out[name] = step()
        except Exception as exc:  # noqa: BLE001
            log.exception("job %s failed", name)
            out[name] = {"error": type(exc).__name__}
    return out


def start(store, storage, notifier, interval_s: float = INTERVAL_S) -> threading.Event:
    """Starts the background thread; set the returned event to stop it."""
    stop = threading.Event()

    def loop() -> None:
        while True:
            run_due_jobs(store, storage, notifier, datetime.now(timezone.utc))
            if stop.wait(interval_s):
                return

    threading.Thread(target=loop, name="dev-scheduler", daemon=True).start()
    return stop
