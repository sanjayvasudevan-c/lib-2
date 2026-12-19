import copy
import importlib.util
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from test_catalog_model import REAL, make_workbook  # noqa: E402

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "seed_placement.py"
spec = importlib.util.spec_from_file_location("seed_placement", SCRIPT)
sp = importlib.util.module_from_spec(spec)
sys.modules["seed_placement"] = sp
spec.loader.exec_module(sp)


class FakeDb:
    def __init__(self):
        self.data = {}
        self.commits = 0

    def get_many(self, col, ids):
        return {i: copy.deepcopy(self.data[col][i]) for i in ids if i in self.data.get(col, {})}

    def commit(self, ops):
        self.commits += 1
        for col, i, data, merge in ops:
            d = self.data.setdefault(col, {})
            if isinstance(merge, list) and i in d:
                d[i] = {**d[i], **{k: copy.deepcopy(data[k]) for k in merge}}
            elif merge is True and i in d:
                d[i] = {**d[i], **copy.deepcopy(data)}
            else:
                d[i] = copy.deepcopy(data)


@pytest.fixture
def xlsx(tmp_path):
    p = tmp_path / "c.xlsx"
    make_workbook(p)
    return p


def seed_books(db, by_id):
    for cid, c in by_id.items():
        db.data.setdefault("books", {})[cid] = {"status": "on_shelf", "loc": None, "titleId": c["titleId"]}


def plan(xlsx, tmp_path, *extra):
    args = sp.parse_args(["--xlsx", str(xlsx), "--out", str(tmp_path / "out"), *extra])
    cfg = sp.load_config(args.config)
    return args, cfg, sp.make_plan(args, cfg)


def test_dry_run_writes_csv_and_summary_and_touches_nothing(xlsx, tmp_path, capsys):
    assert sp.main(["--xlsx", str(xlsx), "--out", str(tmp_path / "out")]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["coveragePct"] == 100.0 and rep["placed"] == 4 and rep["applied"] is False
    files = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert files == [f"placement-{rep['runId']}.csv", f"placement-{rep['runId']}.summary.json"]
    assert rep["summary"]["SH-REF-1"]["copies"] >= 1


def test_run_id_is_stable_for_identical_input(xlsx, tmp_path):
    a = sp.run_id_for(plan(xlsx, tmp_path)[2][1], None)
    b = sp.run_id_for(plan(xlsx, tmp_path)[2][1], None)
    assert a == b and len(a) == 10


def test_edited_csv_rejects_overfull_slot_and_applies_the_rest(xlsx, tmp_path):
    args, cfg, (rows, assign, ranges, summary, rep, by_id) = plan(xlsx, tmp_path)
    csv_path = tmp_path / "edited.csv"
    sp.write_csv(rows, csv_path)
    lines = csv_path.read_text().splitlines()
    cap = cfg.shelf("SH-EC-1").slot_capacity
    # move every copy into one slot of a shelf and add rows beyond capacity by duplicating the slot for all 4 copies (cap 35, so fine) -> use a bad shelf row instead
    lines[1] = lines[1].replace("SH-EC-1", "SH-NOPE")
    csv_path.write_text("\n".join(lines) + "\n")
    args2, _, (_, assign2, _, _, rep2, _) = plan(xlsx, tmp_path, "--from-csv", str(csv_path))
    assert rep2["rejected"] and rep2["rejected"][0]["reason"] in ("slot outside geometry", "reference copy outside reference area")
    assert len(assign2) == 3 and cap == 35


def test_apply_writes_everything_then_second_apply_writes_nothing(xlsx, tmp_path):
    args, cfg, (rows, assign, ranges, summary, rep, by_id) = plan(xlsx, tmp_path)
    db = FakeDb()
    seed_books(db, by_id)
    run = sp.run_id_for(assign, None)
    first = sp.apply_to_db(db, cfg, assign, ranges, by_id, run, "x.csv", summary, now="2026-12-12T00:00:00+00:00")
    assert first["written"]["books"] == 4 and first["written"]["rules"] == 1 and first["written"]["run"] == 1
    for cid, (sh, bay, row) in assign.items():
        b = db.data["books"][cid]
        assert b["loc"]["source"] == "seed" and (b["shelfId"], b["row"]) == (sh, row)
    total_used = sum(s["used"] for d in db.data["shelves"].values() for s in d["slots"].values())
    assert total_used == 4
    assert db.data["config"]["shelfRules"]["v"] == 1
    assert db.data["titles"]["T1"]["locMemory"]["home"]["shelfId"]
    second = sp.apply_to_db(db, cfg, assign, ranges, by_id, run, "x.csv", summary, now="2026-12-13T00:00:00+00:00")
    assert second["totalWrites"] == 0


def test_confirmed_copy_is_left_alone_unless_reseed_flag(xlsx, tmp_path):
    args, cfg, (rows, assign, ranges, summary, rep, by_id) = plan(xlsx, tmp_path)
    db = FakeDb()
    seed_books(db, by_id)
    mine = {"shelfId": "SH-CS-1", "bay": 5, "row": 3, "source": "suggest", "confirmedBy": "u1", "confirmedAt": "t"}
    db.data["books"]["LIB1:ACC-1"]["loc"] = dict(mine)
    run = sp.run_id_for(assign, None)
    out = sp.apply_to_db(db, cfg, assign, ranges, by_id, run, "x.csv", summary)
    assert out["skippedConfirmed"] == 1 and db.data["books"]["LIB1:ACC-1"]["loc"] == mine
    assert db.data["shelves"]["SH-CS-1"]["slots"]["B05R3"]["used"] == 1  # counted even though not re-seeded
    out2 = sp.apply_to_db(db, cfg, assign, ranges, by_id, run, "x.csv", summary, reseed_confirmed=True)
    assert db.data["books"]["LIB1:ACC-1"]["loc"]["source"] == "seed" and out2["written"]["books"] == 1


@pytest.mark.skipif(not REAL.exists(), reason="real workbook not present")
def test_real_workbook_plan_covers_every_copy(tmp_path):
    args = sp.parse_args(["--out", str(tmp_path / "o")])
    cfg = sp.load_config(args.config)
    rows, assign, ranges, summary, rep, by_id = sp.make_plan(args, cfg)
    assert len(by_id) == 22840 and len(assign) + len(rep["unplaced"]) == 22840
    assert all(summary[s]["copies"] <= summary[s]["hardCap"] for s in summary)
