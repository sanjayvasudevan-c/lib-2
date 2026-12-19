import json
from pathlib import Path

from app.cms.specs import describe_specs

SHAPE = Path(__file__).resolve().parents[2] / "seed" / "fixtures" / "cms-spec-shape.json"


def test_python_specs_match_the_committed_shape_generated_from_the_typescript_specs():
    committed = json.loads(SHAPE.read_text())
    # the committed shape lists the paid-assistant settings fields too; this app has no model to configure
    parked = ("opusPerUserPerDay", "assistantMonthlyBudgetUsd", "modelCheap", "modelDeep")
    committed["settings"]["fields"] = [f for f in committed["settings"]["fields"] if f["key"] not in parked]
    mine = json.loads(json.dumps(describe_specs()))
    assert mine == committed, "specs drifted: fix backend/app/cms/specs.py or regenerate with UPDATE_SPEC_SHAPE=1 npx jest src/cms/__tests__/specShape.test.ts"
