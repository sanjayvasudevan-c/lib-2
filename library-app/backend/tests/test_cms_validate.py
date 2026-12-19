import json
from pathlib import Path

import pytest

from app.cms.specs import SPECS
from app.cms.types import Ctx
from app.cms.validate import is_https, parse_iso, validate

FIX = Path(__file__).resolve().parents[2] / "seed" / "fixtures"


def files(kind):
    return sorted((FIX / kind).glob("*.json"))


def test_fixture_count_guard():
    assert len(files("cms-valid")) >= 24 and len(files("cms-invalid")) >= 35


PARKED_SETTINGS = ("opusPerUserPerDay", "assistantMonthlyBudgetUsd", "modelCheap", "modelDeep")


@pytest.mark.parametrize("path", files("cms-valid") + files("cms-invalid"), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_fixture(path):
    fx = json.loads(path.read_text())
    expected = sorted((e["field"], e["code"]) for e in fx["expect"])
    if fx["type"] == "settings":  # the paid-assistant fields are not in this app's spec (no model to configure)
        expected = [e for e in expected if e[0] not in PARKED_SETTINGS]
    if path.parent.name == "cms-valid":
        assert expected == []
    assert validate(SPECS[fx["type"]], fx["value"], Ctx.from_json(fx["ctx"])) == expected


def test_iso_edge_cases():
    assert parse_iso("2026-12-12") == 1797033600000  # same value the TS test derives with Date.UTC
    assert parse_iso("2026-12-12T10:00:00+05:30") == parse_iso("2026-12-12T04:30:00Z")
    assert parse_iso("2024-02-29") is not None
    for d in ["2026-02-30", "2026-13-01", "2026-12-12T25:00", "12/12/2026", "2026-12-12T10:00+24:00", "２０２６-12-12"]:
        assert parse_iso(d) is None


def test_https_and_trailing_newline():
    assert is_https("https://a.b/c?d#e") and is_https("HTTPS://A.B")
    for u in ["http://a.b", "https://", "https:// a.b", "ftp://a.b", "https://a.b\n"]:
        assert not is_https(u)


def test_astral_characters_count_once_and_bool_is_not_a_number():
    from app.cms.types import ContentSpec

    spec = ContentSpec("x", "x", "a", [{"key": "a", "kind": "text", "max": 3}, {"key": "n", "kind": "number"}])
    assert validate(spec, {"a": "😀😀😀"}) == []
    assert validate(spec, {"a": "😀😀😀😀", "n": True}) == [("a", "too_long"), ("n", "bad_number")]
    assert validate(spec, [1]) == [("", "bad_type")]
