"""The import, placement, shelf-model, renewal and sample-data tools against PostgreSQL."""
import importlib.util
import pathlib
import sys
import threading
from datetime import datetime, timezone

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from test_catalog_model import REAL, make_workbook  # noqa: E402

from app.ops.core import RenewError  # noqa: E402
from app.ops.service import renew_loan  # noqa: E402

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
NOW = datetime(2026, 12, 12, 4, 0, tzinfo=timezone.utc)
ISO = "2026-12-12T00:00:00.000Z"
RULES = {"v": 3, "callRanges": [{"shelfId": "SH-CS-1", "bay": 2, "from": "621.30", "to": "621.50"}]}


def load(name):
    spec = importlib.util.spec_from_file_location(name + "_db", SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name + "_db"] = mod
    spec.loader.exec_module(mod)
    return mod


ic, sp, rsm = load("import_catalog"), load("seed_placement"), load("run_shelf_model")


@pytest.fixture
def xlsx(tmp_path):
    p = tmp_path / "c.xlsx"
    make_workbook(p)
    return p


def test_import_is_idempotent_and_preserves_lending_state(db, xlsx):
    _, store = db
    assert ic.run(store, xlsx, "")["applied"]["written"] > 0
    assert store.get("availability", "ece")["counts"] == {"T1": 2}
    assert store.get("meta", "accession") == {"next": 5}
    assert ic.run(store, xlsx, "")["applied"]["written"] == 0
    store.set("books", "LIB1:ACC-1", {"status": "borrowed"}, merge=True)
    out = ic.run(store, xlsx, "")
    assert store.get("books", "LIB1:ACC-1")["status"] == "borrowed" and out["applied"]["written"] == 1


def place(store, xlsx, tmp_path, *extra):
    args = sp.parse_args(["--xlsx", str(xlsx), "--out", str(tmp_path / "o"), *extra])
    cfg = sp.load_config(args.config)
    _, assign, ranges, summary, _, by_id = sp.make_plan(args, cfg)
    return sp.apply_to_db(store, cfg, assign, ranges, by_id, sp.run_id_for(assign, None), "x.csv", summary,
                          reseed_confirmed=args.reseed_confirmed)


def test_placement_applies_once_and_leaves_confirmed_copies(db, xlsx, tmp_path):
    _, store = db
    ic.run(store, xlsx, "")
    first = place(store, xlsx, tmp_path)
    assert first["written"]["books"] == 4 and first["written"]["run"] == 1
    book = store.get("books", "LIB1:ACC-1")
    assert book["loc"]["source"] == "seed" and book["status"] == "on_shelf" and book["shelfId"] == book["loc"]["shelfId"]
    assert sum(s["used"] for d in store.list("shelves") for s in d["slots"].values()) == 4
    assert place(store, xlsx, tmp_path)["totalWrites"] == 0
    mine = {"shelfId": "SH-EC-1", "bay": 9, "row": 4, "source": "suggest", "confirmedBy": "u", "confirmedAt": "t"}
    store.set("books", "LIB1:ACC-1", {"loc": mine}, merge=True)
    assert place(store, xlsx, tmp_path)["skippedConfirmed"] == 1
    assert store.get("books", "LIB1:ACC-1")["loc"]["bay"] == 9
    assert store.get("shelves", "SH-EC-1")["slots"]["B09R4"]["used"] == 1
    place(store, xlsx, tmp_path, "--reseed-confirmed")
    assert store.get("books", "LIB1:ACC-1")["loc"]["source"] == "seed"


def test_shelf_model_suggests_without_touching_rules_and_keeps_applied(db):
    _, store = db
    store.set("config", "shelfRules", RULES)
    for i in (1, 2, 3):
        store.set("locationEvents", f"e{i}", {"copyId": f"LIB1:ACC-{i}", "dept": "CSE", "callNo": "621.381",
                                              "reason": "reshelve", "accepted": False,
                                              "to": {"shelfId": "SH-CS-1", "bay": 6, "row": 1}, "at": f"2026-12-0{i}T00:00:00.000Z"})
    out = rsm.run(store, ISO)
    assert out["events"] == 3 and out["suggestions"] == 1
    assert store.get("shelfModel", "dept")["counts"] == {"CSE": {"SH-CS-1:B6": 3}}
    doc = store.get("shelfModel", "suggestions")
    assert doc["items"][0]["to"] == {"shelfId": "SH-CS-1", "bay": 6} and store.get("config", "shelfRules") == RULES
    doc["items"][0]["status"] = "applied"
    store.set("shelfModel", "suggestions", doc)
    out = rsm.run(store, ISO)
    assert out["events"] == 0 and out["wroteSuggestions"] is False


class Rec:
    def __init__(self):
        self.sent = []

    def send(self, *a):
        self.sent.append(a)


def both(fn):
    """Run fn in two threads released together; returns their results."""
    results, start = [], threading.Barrier(2)

    def go():
        start.wait()
        try:
            results.append(("ok", fn()))
        except Exception as exc:  # noqa: BLE001 - surfaced by the caller's assertion
            results.append(("err", getattr(exc, "code", repr(exc))))

    threads = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return sorted(results, key=str)


def test_two_simultaneous_renewals_one_wins(db):
    _, store = db
    store.set("loans", "LR1", {"loanId": "LR1", "studentUid": "u1", "status": "active", "bookId": "LIB1:R-1",
                               "bookTitle": "C Book", "dueAt": "2026-12-20", "renewals": 0})
    store.set("books", "LIB1:R-1", {"titleId": "T1", "availDept": "cse"})
    rec = Rec()
    assert both(lambda: renew_loan(store, rec, "u1", "LR1", NOW)["renewals"]) == [("err", "already_renewed"), ("ok", 1)]
    assert store.get("loans", "LR1")["dueAt"] == "2027-01-03" and len(rec.sent) == 1


def test_concurrent_creation_of_a_missing_document_serialises(db):
    """Neither writer finds a row to lock, yet only one creates it and no increment is lost."""
    _, store = db
    for n in range(10):
        def bump(tx, key=f"k{n}"):
            doc = tx.get("counters", key) or {"n": 0}
            tx.set("counters", key, {"n": doc["n"] + 1})
            return doc["n"]

        assert both(lambda: store.transaction(bump)) == [("ok", 0), ("ok", 1)]
        assert store.get("counters", f"k{n}") == {"n": 2}


@pytest.mark.skipif(not REAL.exists(), reason="real workbook not present")
def test_real_register_import_and_idempotent(db):
    _, store = db
    first = ic.run(store, REAL, "")
    assert first["plan"]["creates"] == 27082
    assert len(store.list_ids("books")) == 22840 and len(store.list_ids("titles")) == 4223
    assert len(store.list_ids("availability")) == 18
    assert ic.run(store, REAL, "")["applied"]["written"] == 0
