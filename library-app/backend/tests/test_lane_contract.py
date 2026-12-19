"""The parallel-lane contract: marked sections exist, the aggregators never import a lane file by name in shared code."""
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2]


def test_marker_pairs_exist_once_per_lane():
    text = (APP / "backend/app/api/internal/__init__.py").read_text()
    for v in (6, 7, 8, 9):
        assert len(re.findall(rf"# --- V{v} begin ---", text)) == 1, v
        assert len(re.findall(rf"# --- V{v} end ---", text)) == 1, v
        assert text.index(f"--- V{v} begin") < text.index(f"--- V{v} end")


def test_lanes_do_not_import_each_other():
    for pkg in ("backend/app/api/v1/lanes", "backend/app/packs/kinds"):
        for f in (APP / pkg).glob("v*.py"):
            others = [v for v in "6789" if f"v{v}" != f.stem]
            src = f.read_text()
            assert not any(re.search(rf"\.v{v}\b", src) for v in others), f.name


def test_v1_router_includes_the_lane_aggregator():
    assert "lanes_router" in (APP / "backend/app/api/v1/__init__.py").read_text()
