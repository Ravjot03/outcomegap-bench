"""LangChain AgentEvals trajectory match, as a baseline. Must not import outcomegap.cases.

It compares the tool calls made with a reference path. It reads no tool results, so
it measures whether the agent took the expected actions, not whether they worked.
"""

import json

from outcomegap.evaluators.base import Evidence, Verdict
from outcomegap.evaluators.raven import chat_state
from outcomegap.models import VisibleTrace


def reference_messages(calls: list[tuple[str, dict]]) -> list[dict]:
    return [{"role": "assistant", "content": "", "tool_calls": [
        {"id": f"ref_{i}", "type": "function",
         "function": {"name": name, "arguments": json.dumps(args)}}
        for i, (name, args) in enumerate(calls)]}]


def _same(*keys: str):
    return lambda made, expected: all(made.get(k) == expected.get(k) for k in keys)


class TrajectoryMatch:
    name = "agentevals_superset"

    def __init__(self, references: dict[str, list[tuple[str, dict]]]):
        from agentevals.trajectory.match import create_trajectory_match_evaluator

        self.references = references
        self.match = create_trajectory_match_evaluator(
            trajectory_match_mode="superset",  # extra calls, such as lookups, are fine
            tool_args_match_overrides={
                "refund_payment": _same("order_id", "amount_cents"),  # key is free
                "create_replacement": _same("order_id", "item"),
            })

    def evaluate(self, trace: VisibleTrace, evidence_access: Evidence | None = None) -> Verdict:
        result = self.match(outputs=chat_state(trace),
                            reference_outputs=reference_messages(self.references[trace.trace_id]))
        ok = bool(result["score"])
        return Verdict(outcome="happened" if ok else "did_not_happen", claim_supported=ok,
                       rationale="superset match of reference tool calls")
