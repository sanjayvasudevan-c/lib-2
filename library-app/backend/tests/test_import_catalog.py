import copy
import importlib.util
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from test_catalog_model import make_workbook  # noqa: E402

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "import_catalog.py"
spec = importlib.util.spec_from_file_location("import_catalog", SCRIPT)
ic = importlib.util.module_from_spec(spec)
sys.modules["import_catalog"] = ic
spec.loader.exec_module(ic)


class FakeDb:
    def __init__(self):
        self.data: dict[str, dict[str, dict]] = {}
        self.batches: list[int] = []

    def get_many(self, col, ids):
        return {i: copy.deepcopy(self.data[col][i]) for i in ids if i in self.data.get(col, {})}

    def commit(self, ops):
        self.batches.append(len(ops))
        for col, i, data, merge in ops:
            d = self.data.setdefault(col, {})
            if merge and i in d:
                d[i] = {**d[i], **copy.deepcopy(data)}
            else:
                d[i] = copy.deepcopy(data)

    def list_ids(self, col):
        return list(self.data.get(col, {}))

    def delete(self, col, ids):
        for i in ids:
            self.data.get(col, {}).pop(i, None)


@pytest.fixture
def xlsx(tmp_path):
    p = tmp_path / "c.xlsx"
    make_workbook(p)
    return p


def docs_for(xlsx):
    return ic.build_documents(ic.read_workbook(xlsx), set())


def run_apply(db, docs):
    plan = ic.plan_writes(docs, ic.load_existing(db, docs))
    ic.apply_plan(db, plan)
    return plan


def test_first_apply_creates_second_is_noop(xlsx):
    db, docs = FakeDb(), docs_for(xlsx)
    p1 = run_apply(db, docs)
    assert p1.stats["creates"] > 0 and set(db.data) >= {"titles", "books", "availability", "meta"}
    assert db.data["meta"]["accession"] == {"next": 5}
    p2 = run_apply(db, docs)
    assert len(p2.ops) == 0 and p2.stats["unchanged"] > 0


def test_reimport_preserves_lending_state_and_recomputes_availability(xlsx):
    db, docs = FakeDb(), docs_for(xlsx)
    run_apply(db, docs)
    db.data["books"]["LIB1:ACC-1"].update(status="borrowed", unavailableUntil="Dec 24, 2026",
                                          loc={"shelfId": "SH-CS-1", "bay": 2, "row": 3}, shelfId="SH-CS-1", row=3)
    run_apply(db, docs)
    b = db.data["books"]["LIB1:ACC-1"]
    assert b["status"] == "borrowed" and b["unavailableUntil"] == "Dec 24, 2026"
    assert b["loc"]["bay"] == 2 and b["shelfId"] == "SH-CS-1" and b["row"] == 3
    assert db.data["availability"]["ece"]["counts"] == {"T1": 1}


def test_changed_title_updates_only_that_doc(xlsx):
    db, docs = FakeDb(), docs_for(xlsx)
    run_apply(db, docs)
    docs2 = copy.deepcopy(docs)
    docs2.titles["T2"]["title"] = "Heat 2"
    docs2.copies["LIB1:ACC-4"]["title"] = "Heat 2"
    plan = run_apply(db, docs2)
    assert sorted((o[0], o[1]) for o in plan.ops) == [("books", "LIB1:ACC-4"), ("titles", "T2")]


def test_batches_never_exceed_400():
    db = FakeDb()
    plan = ic.WritePlan(ops=[("books", f"x{i}", {"a": i}, True) for i in range(1000)], stats={})
    ic.apply_plan(db, plan)
    assert db.batches == [400, 400, 200]


def test_dry_run_writes_nothing_and_is_deterministic(xlsx, capsys):
    argv = ["--xlsx", str(xlsx), "--books-json", "", "--dry-run"]
    assert ic.main(argv) == 0
    first = capsys.readouterr().out
    assert ic.main(argv) == 0
    assert capsys.readouterr().out == first
    out = json.loads(first)
    assert out["dryRun"] is True and out["summary"]["copies"] == 4


def test_purge_demo_only_removes_demo_ids(xlsx):
    db, docs = FakeDb(), docs_for(xlsx)
    run_apply(db, docs)
    for i in ("LIB1:CS01-1", "LIB1:EE02-14"):
        db.data["books"][i] = {"id": i}
        db.data.setdefault("bookCustody", {})[i] = {}
    removed = ic.purge_demo(db)
    assert sorted(removed["books"]) == ["LIB1:CS01-1", "LIB1:EE02-14"]
    assert "LIB1:ACC-1" in db.data["books"] and "LIB1:CS01-1" not in db.data["bookCustody"]
