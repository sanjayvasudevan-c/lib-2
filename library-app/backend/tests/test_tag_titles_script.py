import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import tag_titles as tt

BACKEND = Path(__file__).resolve().parents[1]
SCRIPT = BACKEND / "scripts" / "tag_titles.py"


def args(*a):
    return tt.parse_args(list(a))


def test_dry_run_on_fixture_writes_nothing_and_counts():
    a = args()
    store = tt.open_store(a)
    before = store.writes
    rep = tt.run(a, store)
    assert rep["applied"] is False and store.writes == before
    assert rep["titles"] == 10 and rep["titlesChanged"] >= 8 and rep["tagged"] + rep["untagged"] == 10


def test_apply_writes_topics_once_keeps_removed_and_is_idempotent():
    a = args("--apply")
    store = tt.open_store(a)
    store.set("titles", "F008", {"topicsRemoved": ["soil-mechanics"], "callNoClean": "624.15136", "title": "A Guide to Soil Mechanics"}, merge=True)
    store.set("titles", "F007", {"topics": [{"slug": "poetry", "source": "admin"}]}, merge=True)
    rep = tt.run(a, store)
    assert rep["applied"] is True
    f8 = {e["slug"] for e in store.get("titles", "F008")["topics"]}
    assert "soil-mechanics" not in f8 and store.get("titles", "F008")["topicsRemoved"] == ["soil-mechanics"]
    assert store.get("titles", "F007")["topics"][0] == {"slug": "poetry", "source": "admin"}
    assert "catalog" in store.get("meta", "cmsDirty")["names"]
    assert tt.run(a, store)["titlesChanged"] == 0  # second run: nothing to write


def test_emit_batch_and_apply_llm_results_roundtrip(tmp_path):
    out = tmp_path / "b" / "batch.jsonl"
    a = args("--emit-batch", str(out))
    store = tt.open_store(a)
    rep = tt.run(a, store)
    lines = out.read_text().splitlines()
    assert rep["batchRequests"] == len(lines) == rep["untagged"] and lines
    rec = json.loads(lines[0])
    assert set(rec) == {"custom_id", "prompt", "allowed_slugs"} and len(rec["allowed_slugs"]) <= 400
    res = tmp_path / "results.jsonl"
    res.write_text(json.dumps({"custom_id": rec["custom_id"], "slugs": ["big-data", "no-such-topic"]}) + "\n")
    a2 = args("--apply-llm-results", str(res), "--apply")
    rep2 = tt.run(a2, store)
    assert rep2["stats"]["rejected_slugs"] == 1 and rep2["applied"] is True
    assert store.get("titles", rec["custom_id"])["topics"] == [{"slug": "big-data", "source": "llm"}]


def test_source_has_no_model_or_network_imports():
    banned = re.compile(r"^\s*(import|from)\s+(anthropic|requests|httpx|urllib|socket|aiohttp)\b", re.M)
    for f in [SCRIPT, *(BACKEND / "app" / "topics").glob("*.py")]:
        assert not banned.search(f.read_text()), f


def test_cli_runs_with_the_network_blocked(tmp_path):
    guard = (
        "import socket, runpy, sys\n"
        "def deny(*a, **k): raise RuntimeError('network blocked')\n"
        "socket.socket.connect = deny; socket.create_connection = deny; socket.getaddrinfo = deny\n"
        f"sys.argv = [{str(SCRIPT)!r}]\n"
        f"runpy.run_path({str(SCRIPT)!r}, run_name='__main__')\n"
    )
    r = subprocess.run([sys.executable, "-c", guard], capture_output=True, text=True, cwd=tmp_path, timeout=60)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["titles"] == 10
