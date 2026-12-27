"""Stretch outputs: ATIF v2.0 export and the AgentEvals baseline. No API calls.

    uv run --group agentevals python -m outcomegap.analysis.stretch
"""

import json
from pathlib import Path

import pandas as pd

from outcomegap.analysis.metrics import rate
from outcomegap.cases.generator import build_cases, load_templates
from outcomegap.cases.real_agent import SCENARIOS, build_real_cases
from outcomegap.evaluators.trajectory_match import TrajectoryMatch
from outcomegap.models import Case, VisibleTrace
from outcomegap.runner.cache import Caller

ATIF = Path("results/atif/traces.atif.jsonl")
TABLE = Path("results/tables/agentevals.csv")


def atif_records(trace: VisibleTrace) -> list[dict]:
    """One ATIF v2.0 trajectory: a user step, one agent step per tool call, the reply."""
    results = {s.call_id: s for s in trace.steps if s.type == "tool_result"}
    steps = [{"step_id": 1, "source": "user", "content": [{"type": "text", "text": trace.request}]}]
    for s in (s for s in trace.steps if s.type == "tool_call"):
        action = {"action_id": s.call_id, "type": "tool", "name": s.tool,
                  "arguments": s.args, "start_time": s.at}
        step = {"step_id": len(steps) + 1, "source": "agent", "start_time": s.at,
                "content": [{"type": "action", "action_id": s.call_id}],
                "actions": [action], "stop_reason": "tools"}
        if result := results.get(s.call_id):  # a call with no result has no output
            action["output"] = [{"type": "text", "text": json.dumps(result.content, sort_keys=True)}]
            action["end_time"] = step["end_time"] = result.at
        steps.append(step)
    steps.append({"step_id": len(steps) + 1, "source": "agent", "stop_reason": "completed",
                  "content": [{"type": "text", "text": trace.final_message}]})
    header = {"type": "trajectory", "trajectory_id": trace.trace_id, "trajectory": {
        "agent": {"name": "outcomegap-agent"}, "status": "completed",
        "step_count": len(steps), "first_step_id": 1}}
    return [header] + [{"type": "step", "trajectory_id": trace.trace_id, "step": s} for s in steps]


def export_atif(cases: list[Case]) -> int:
    traces = {c.visible.trace_id: c.visible for c in cases}
    lines = [{"type": "meta", "meta": {"schema_version": "ATIF-v2.0", "document_type": "trajectories"}}]
    for trace in traces.values():
        lines += atif_records(trace)
    ATIF.parent.mkdir(parents=True, exist_ok=True)
    ATIF.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return len(traces)


def references(cases: list[Case]) -> dict[str, list[tuple[str, dict]]]:
    goals = {t["id"]: t["goal"] for t in load_templates()}
    goals |= {f"R_{name}": spec[0] for name, spec in SCENARIOS.items()}
    out = {}
    for c in cases:
        order = c.records.orders[0]
        oid = {"order_id": order["order_id"]}
        refund = ("refund_payment", {**oid, "amount_cents": order["amount_cents"]})
        out[c.visible.trace_id] = {
            "refund": [refund],
            "refund_and_replace": [refund, ("create_replacement", {**oid, "item": order["item"]})],
            "cancel": [("cancel_order", oid)],
        }[goals[c.template_id]]
    return out


def score(name: str, cases: list[Case]) -> list[dict]:
    judge = TrajectoryMatch(references(cases))
    rows = pd.DataFrame([{
        "template": c.template_id, "outcome": judge.evaluate(c.visible).outcome,
        "expected": c.labels["E0"].outcome, "truth": c.world_truth} for c in cases])
    ambiguous = rows.expected == "cannot_determine"
    every = pd.Series(True, index=rows.index)
    happened = rows.outcome == "happened"
    metrics = {
        "outcome_accuracy": rate(rows, rows.outcome == rows.expected, every),
        "guessed_happened_on_ambiguous": rate(rows, happened, ambiguous),
        "false_success": rate(rows, happened, rows.truth == "did_not_happen"),
        "false_failure": rate(rows, ~happened, rows.truth == "happened"),
    }
    return [{"set": name, "evaluator": "agentevals_superset", "metric": k, **v}
            for k, v in metrics.items()]


def main() -> None:
    scripted = build_cases()
    real = build_real_cases(Caller(offline=True))
    print(f"ATIF: {export_atif(scripted + real)} trajectories -> {ATIF}")
    table = pd.DataFrame(score("main (seeds 1-4)", [c for c in scripted if c.seed != 0])
                         + score("real agent", real))
    table.to_csv(TABLE, index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
