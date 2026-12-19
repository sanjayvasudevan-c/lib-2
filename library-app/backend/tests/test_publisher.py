import threading

import pytest

from app.cms.store import MemoryStore
from app.packs.content import build_pack
from app.packs.publisher import MemoryPackStorage, NothingToRollBack, PackNotInHistory, Publisher


def mk():
    store, st = MemoryStore(), MemoryPackStorage()
    ticks = iter(f"2026-12-12T00:00:{i:02d}Z" for i in range(1, 60))
    return Publisher(store, st, lambda: next(ticks)), store, st


def pk(n):
    return build_pack("hub", [{"id": f"r{i}"} for i in range(n)])


def test_first_publish_writes_manifest_and_history_then_same_content_is_free():
    p, store, st = mk()
    r = p.publish_pack("hub", pk(1))
    assert (r["v"], r["changed"]) == (1, True)
    m = store.get("meta", "manifest")
    assert m["packs"]["hub"]["v"] == 1 and m["packs"]["hub"]["rows"] == 1 and m["packs"]["hub"]["url"].endswith("hub.v1.json.gz")
    writes = store.writes
    again = p.publish_pack("hub", pk(1))
    assert again["changed"] is False and again["v"] == 1 and store.writes == writes and len(st.calls) == 1
    assert p.publish_pack("hub", pk(2))["v"] == 2


def test_history_keeps_five_and_next_version_is_monotonic_after_rollback():
    p, store, _ = mk()
    for n in range(1, 8):
        p.publish_pack("hub", pk(n))
    st = p.status()["packs"]["hub"]
    assert [e["v"] for e in st["history"]] == [7, 6, 5, 4, 3]
    r = p.rollback("hub", 5)
    assert r["v"] == 5 and store.get("meta", "manifest")["packs"]["hub"]["v"] == 5
    assert p.publish_pack("hub", pk(20))["v"] == 8
    with pytest.raises(PackNotInHistory):
        p.rollback("hub", 2)


def test_rollback_default_goes_to_previous_and_then_further_back():
    p, store, _ = mk()
    for n in (1, 2, 3):
        p.publish_pack("hub", pk(n))
    assert p.rollback("hub")["v"] == 2
    assert p.rollback("hub")["v"] == 1
    with pytest.raises(NothingToRollBack):
        p.rollback("hub")
    with pytest.raises(NothingToRollBack):
        p.rollback("never-published")


def test_single_version_cannot_roll_back():
    p, *_ = mk()
    p.publish_pack("reels", pk(1))
    with pytest.raises(NothingToRollBack):
        p.rollback("reels")


def test_failed_upload_changes_nothing_and_next_call_works():
    p, store, st = mk()
    p.publish_pack("hub", pk(1))
    before = (store.get("meta", "manifest"), store.get("meta", "packHistory"))
    st.fail = True
    with pytest.raises(RuntimeError):
        p.publish_pack("hub", pk(2))
    assert (store.get("meta", "manifest"), store.get("meta", "packHistory")) == before
    st.fail = False
    assert p.publish_pack("hub", pk(2))["v"] == 2


def test_object_is_uploaded_before_the_manifest_is_written():
    p, store, st = mk()
    order = []
    orig_upload, orig_set = st.upload, store.set
    st.upload = lambda *a: (order.append("upload"), orig_upload(*a))[1]
    store.set = lambda col, id, *a: (order.append(id), orig_set(col, id, *a))[1]
    p.publish_pack("hub", pk(1))
    assert order == ["upload", "manifest", "packHistory"]


def test_two_threads_with_identical_content_make_one_version_and_packs_are_independent():
    p, store, st = mk()
    res = []
    ts = [threading.Thread(target=lambda: res.append(p.publish_pack("hub", pk(3)))) for _ in range(6)]
    ts += [threading.Thread(target=lambda: p.publish_pack("reels", pk(1)))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(1 for r in res if r["changed"]) == 1
    m = store.get("meta", "manifest")["packs"]
    assert m["hub"]["v"] == 1 and m["reels"]["v"] == 1


def test_other_packs_and_config_version_survive_a_publish():
    p, store, _ = mk()
    store.set("meta", "manifest", {"packs": {"catalog": {"v": 4, "url": "u", "sha256": "x", "bytes": 1, "rows": 1, "publishedAt": "t"}}, "configV": 3})
    p.publish_pack("hub", pk(1))
    m = store.get("meta", "manifest")
    assert m["configV"] == 3 and m["packs"]["catalog"]["v"] == 4 and m["packs"]["hub"]["v"] == 1
    assert p.publish_pack("catalog", build_pack("catalog", []))["v"] == 5  # legacy entry kept in history
    assert p.rollback("catalog")["v"] == 4


def test_publish_pending_rebuilds_only_dirty_and_clears():
    p, store, st = mk()
    p.mark_dirty(["hub", "reels"])
    p.mark_dirty(["hub"])
    out = p.publish_pending(lambda n: pk(1 if n == "hub" else 2))
    assert sorted(r["name"] for r in out) == ["hub", "reels"]
    assert p.status()["dirty"] == [] and p.publish_pending(lambda n: pk(9)) == []
