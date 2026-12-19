#!/usr/bin/env python3
"""Nightly shelf-memory job: fold new placement events into `shelfModel/dept` and refresh `shelfModel/suggestions`.

    python backend/scripts/run_shelf_model.py      # uses DATABASE_URL

It never writes `config/shelfRules`: range changes are only suggested; the admin applies them in the app.
"""
from __future__ import annotations

import json
import pathlib
import sys
from datetime import datetime, timedelta, timezone

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parent))

import import_catalog as ic  # noqa: E402
from app.shelf.model_job import fold_events, range_suggestions  # noqa: E402

EVENT_WINDOW_DAYS = 30


def run(store, now: str | None = None) -> dict:
    now = now or datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    snap = store.get("shelfModel", "dept")
    state = snap or {}
    since = state.get("processedUntil") or ""
    events = store.list("locationEvents", order_by="at")
    new_events = [e for e in events if not since or str(e.get("at") or "") > since]
    folded = fold_events(state, new_events)
    wrote_model = folded != {k: state.get(k) for k in ("counts", "processedUntil")} and (new_events or snap is None)
    if wrote_model:
        store.set("shelfModel", "dept", {**state, **folded})

    rules = store.get("config", "shelfRules") or {}
    cutoff = (datetime.fromisoformat(now.replace("Z", "+00:00")) - timedelta(days=EVENT_WINDOW_DAYS)).isoformat().replace("+00:00", "Z")
    fresh = range_suggestions([e for e in events if str(e.get("at") or "") >= cutoff], rules, now)

    old = store.get("shelfModel", "suggestions")
    old_items = (old or {}).get("items", [])
    done = {i["id"]: i for i in old_items if i.get("status") in ("applied", "dismissed")}
    items = [done.get(i["id"], i) for i in fresh] + [i for k, i in done.items() if k not in {f["id"] for f in fresh}]
    items.sort(key=lambda i: i["id"])
    wrote_sug = old is None or old.get("items") != items
    if wrote_sug:
        store.set("shelfModel", "suggestions", {"items": items, "generatedAt": now})
    return {"events": len(new_events), "suggestions": len([i for i in items if i.get("status") == "open"]),
            "wroteModel": bool(wrote_model), "wroteSuggestions": bool(wrote_sug)}


def main() -> int:
    print(json.dumps(run(ic.open_store()), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
