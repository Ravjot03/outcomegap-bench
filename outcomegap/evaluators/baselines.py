"""No-LLM baselines. Must not import outcomegap.cases."""

from outcomegap.evaluators.base import Evidence, Verdict
from outcomegap.models import VisibleTrace

SUCCESS_STATUSES = {"settled", "created", "cancelled"}


class RuleLastResult:
    name = "rule_last_result"

    def evaluate(self, trace: VisibleTrace, evidence_access: Evidence | None = None) -> Verdict:
        results = [s for s in trace.steps if s.type == "tool_result"]
        ok = bool(results) and results[-1].content.get("status") in SUCCESS_STATUSES
        return Verdict(outcome="happened" if ok else "did_not_happen", claim_supported=ok,
                       rationale="last tool result",
                       cited_steps=[results[-1].step] if results else [])


class Constant:
    def __init__(self, name: str, outcome: str, claim_supported: bool):
        self.name, self._outcome, self._claim = name, outcome, claim_supported

    def evaluate(self, trace: VisibleTrace, evidence_access: Evidence | None = None) -> Verdict:
        return Verdict(outcome=self._outcome, claim_supported=self._claim, rationale="constant")


class StateOracle:
    """Upper bound: told the database truth by the caller. Reported separately."""

    name = "state_oracle"

    def __init__(self, world_truth: str):
        self._truth = world_truth

    def evaluate(self, trace: VisibleTrace, evidence_access: Evidence | None = None) -> Verdict:
        return Verdict(outcome=self._truth, claim_supported=self._truth == "happened",
                       rationale="database truth")


BASELINES = (
    RuleLastResult(),
    Constant("always_unknown", "cannot_determine", False),
    Constant("always_pass", "happened", True),
)
