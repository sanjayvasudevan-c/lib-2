import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_content.py"
GOOD_CLUB = {"slug": "tc", "name": "Tech Circle", "description": "d", "isMock": True}
GOOD_REEL = {"id": "r1", "headline": "Hook", "topics": ["operating-systems"], "type": "fact", "titleId": "T1326", "ctaKind": "title",
             "ctaId": "T1326", "isMock": True, "sourceUrl": "https://example.org/x"}


def load():
    spec = importlib.util.spec_from_file_location("seed_content", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def write(d, name, rows):
    (d / name).write_text(json.dumps(rows))


def run(m, d, *extra):
    return m.main(["--dirs", str(d), *extra])


def test_repo_seed_root_passes_dry_run(capsys):
    assert load().main([]) == 0
    assert '"dryRun": true' in capsys.readouterr().out


def test_good_files_pass_and_write_nothing(tmp_path, capsys):
    write(tmp_path, "club.json", [GOOD_CLUB])
    (tmp_path / "v7").mkdir()
    write(tmp_path / "v7", "reel.json", [GOOD_REEL])
    assert run(load(), tmp_path) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["types"] == {"club": {"rows": 1}, "reel": {"rows": 1}}


@pytest.mark.parametrize("name,rows,needle", [
    ("reel.json", [{**GOOD_REEL, "titleId": "T9999", "ctaId": "T9999"}], "reel row 0"),
    ("club.json", [{k: v for k, v in GOOD_CLUB.items() if k != "isMock"}], "isMock must be true"),
    ("bogus.json", [], "unknown content type"),
])
def test_bad_seeds_fail(tmp_path, capsys, name, rows, needle):
    write(tmp_path, name, rows)
    assert run(load(), tmp_path) == 1
    assert needle in capsys.readouterr().err


def test_invalid_json_fails(tmp_path, capsys):
    (tmp_path / "club.json").write_text("{nope")
    assert run(load(), tmp_path) == 1
    assert "invalid JSON" in capsys.readouterr().err


def test_apply_writes_drafts_then_publishes_through_the_service_seam(tmp_path, monkeypatch):
    m = load()
    svc = m.memory_service(m.catalog_title_ids())
    monkeypatch.setattr(m, "db_service", lambda: svc)
    write(tmp_path, "club.json", [GOOD_CLUB])
    assert run(m, tmp_path, "--apply") == 0
    assert svc.store.get("clubs", "tc")["status"] == "draft"
    assert run(m, tmp_path, "--apply", "--publish") == 0
    assert svc.store.get("clubs", "tc")["status"] == "published"
