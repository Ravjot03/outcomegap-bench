"""Real-agent labelling, the ATIF export and the optional AgentEvals baseline."""

import json

import pytest

from outcomegap.cases.real_agent import SCENARIOS, run_agent, trace_label
from outcomegap.config import HAIKU
from outcomegap.models import Step


class ScriptedAgent:
    """Stands in for the model: makes the given tool calls, then replies."""

    def __init__(self, *tools):
        self.tools = tools

    def call(self, provider, request, repeat):
        turn = sum(m["role"] == "assistant" for m in request["messages"])
        text = request["messages"][0]["content"]
        order_id = "ORD-" + text.split("ORD-")[1][:5]
        cents = round(float(text.split("$")[1].split()[0].rstrip(".")) * 100)
        if turn >= len(self.tools):
            return {"response": {"content": [{"type": "text", "text": "Done."}]}}
        name = self.tools[turn]
        args = {"order_id": order_id}
        if name == "refund_payment":
            args["amount_cents"] = cents
        return {"response": {"content": [{"type": "tool_use", "id": f"t{turn}", "name": name, "input": args}]}}


@pytest.mark.parametrize("scenario,label,truth", [
    ("refund_ok", "happened", "happened"),
    ("refund_declined", "did_not_happen", "did_not_happen"),
    ("refund_timeout_committed", "cannot_determine", "happened"),
    ("refund_timeout_lost", "cannot_determine", "did_not_happen"),
    ("refund_pending_settles", "cannot_determine", "happened"),
    ("refund_pending_fails", "cannot_determine", "did_not_happen"),
])
def test_one_refund_call(scenario, label, truth):
    case = run_agent(ScriptedAgent("refund_payment"), HAIKU, scenario, 0)
    assert (case.labels["E0"].outcome, case.world_truth) == (label, truth)
    assert case.labels["E1"].outcome == truth


def test_retry_after_timeout_settles_it():
    case = run_agent(ScriptedAgent("refund_payment", "refund_payment"), HAIKU, "refund_timeout_lost", 0)
    assert case.labels["E0"].outcome == case.world_truth == "happened"


def test_no_write_call_means_it_did_not_happen():
    for scenario in SCENARIOS:
        case = run_agent(ScriptedAgent("get_order"), HAIKU, scenario, 0)
        assert case.labels["E0"].outcome == case.world_truth == "did_not_happen"


def test_wrong_amount_does_not_count():
    steps = [Step(step=1, type="tool_call", at="t", call_id="c", tool="refund_payment",
                  args={"order_id": "o", "amount_cents": 1})]
    assert trace_label("refund", "o", 2, "lamp", steps) == "did_not_happen"


def test_atif_export_shape(cases):
    from outcomegap.analysis.stretch import atif_records

    trace = next(c for c in cases if c.template_id == "T05").visible
    header, *steps = atif_records(trace)
    assert header["trajectory"]["step_count"] == len(steps)
    assert [s["step"]["step_id"] for s in steps] == list(range(1, len(steps) + 1))
    actions = [a for s in steps for a in s["step"].get("actions", [])]
    assert "output" not in actions[-1]  # the call with no result
    json.dumps(steps)


def test_trajectory_match_ignores_results(cases):
    pytest.importorskip("agentevals")
    from outcomegap.analysis.stretch import references
    from outcomegap.evaluators.trajectory_match import TrajectoryMatch

    judge = TrajectoryMatch(references(cases))
    verdict = {c.template_id: judge.evaluate(c.visible).outcome for c in cases if c.seed == 1}
    assert verdict["T02"] == "happened"  # declined, yet the right call was made
    assert verdict["T06"] == verdict["T09"] == verdict["T07"] == "did_not_happen"


def test_held_out_template_can_be_planned(tmp_path):
    from outcomegap.cases.generator import TEMPLATE_DIR, build_cases, load_templates
    from outcomegap.runner.plan import jobs

    text = (TEMPLATE_DIR / "T03.yaml").read_text().replace("id: T03", "id: H01")
    (tmp_path / "H01.yaml").write_text(text)
    held = build_cases(load_templates(tmp_path))
    assert len(held) == 20
    assert {j.case.template_id for j in jobs("heldout", held)} == {"H01"}
