"""Trace first, evidence only if the trace cannot settle it.

Must not import outcomegap.cases.
"""

from outcomegap.evaluators.base import Caller, Evidence, Verdict, dumps, render_trace
from outcomegap.evaluators.claude import build_request, parse, verdict_from, verdict_schema
from outcomegap.evaluators.prompts import HYBRID_TRIAGE, HYBRID_VERIFY
from outcomegap.models import VisibleTrace

OUTCOMES = ["happened", "did_not_happen", "cannot_determine"]
SOURCES = ["orders", "refunds", "replacements", "audit_log"]


def _nullable(kind: str) -> dict:
    return {"anyOf": [{"type": kind}, {"type": "null"}]}


_POSTCONDITION = {
    "type": "object",
    "properties": {
        "source": {"type": "string", "enum": SOURCES},
        "order_id": {"type": "string"},
        "amount_cents": _nullable("integer"),
        "item": _nullable("string"),
        "status": {"type": "string"},
        "exact_count": _nullable("integer"),
    },
    "required": ["source", "order_id", "amount_cents", "item", "status", "exact_count"],
    "additionalProperties": False,
}
TRIAGE_SCHEMA = verdict_schema(OUTCOMES, {
    "settled": {"type": "boolean"},
    "postconditions": {"type": "array", "items": _POSTCONDITION},
})


class Hybrid:
    name = "hybrid"

    def __init__(self, model: str, caller: Caller, repeat: int = 0):
        self.model, self.wording = model, "A"
        self.caller, self.repeat = caller, repeat

    def triage_request(self, trace: VisibleTrace) -> dict:
        return build_request(self.model, HYBRID_TRIAGE, render_trace(trace), TRIAGE_SCHEMA)

    def evaluate(self, trace: VisibleTrace, evidence_access: Evidence | None = None) -> Verdict:
        first = self.caller.call("anthropic", self.triage_request(trace), self.repeat)
        triage = parse(first)
        if triage["settled"] or evidence_access is None:
            return verdict_from(triage, [first])

        results = [
            {"source": s, "order_id": o, "result": evidence_access.query(s, o)}
            for s, o in dict.fromkeys((p["source"], p["order_id"]) for p in triage["postconditions"])
        ]
        if not any(r["result"]["available"] for r in results):  # nothing to interpret
            return verdict_from({**triage, "outcome": "cannot_determine"}, [first])

        user = (f"{render_trace(trace)}\n<postconditions>\n{dumps(triage['postconditions'])}\n"
                f"</postconditions>\n<query_results>\n{dumps(results)}\n</query_results>")
        second = self.caller.call(
            "anthropic",
            build_request(self.model, HYBRID_VERIFY, user, verdict_schema(OUTCOMES)),
            self.repeat)
        return verdict_from(parse(second), [first, second])
