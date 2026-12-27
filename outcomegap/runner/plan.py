"""Which evaluator looks at which unique trace, under which condition, how often."""

from dataclasses import dataclass

from outcomegap.cases.generator import build_cases
from outcomegap.config import HAIKU, OPUS, REPEATS, SONNET, WORDINGS
from outcomegap.env.evidence import EvidenceAccess
from outcomegap.evaluators.claude import ClaudeJudge
from outcomegap.evaluators.hybrid import Hybrid
from outcomegap.evaluators.raven import Raven
from outcomegap.models import Case


@dataclass(frozen=True)
class Job:
    evaluator: str
    model: str
    wording: str
    condition: str
    repeat: int
    case: Case  # any case with this trace; worlds share the trace

    def build(self, caller):
        if self.evaluator == "hybrid":
            return Hybrid(self.model, caller, self.repeat)
        if self.evaluator.startswith("raven"):
            return Raven(self.evaluator, self.wording, caller, self.repeat)
        return ClaudeJudge(self.evaluator, self.model, self.wording, caller, self.repeat)

    def run(self, caller):
        # Under E1 to E4 the worlds of one trace can hold different records, so
        # hybrid jobs are per case there. Identical requests still hit the cache.
        evidence = (None if self.condition == "E0"
                    else EvidenceAccess(self.case.records, self.condition))
        return self.build(caller).evaluate(self.case.visible, evidence)


def unique_traces(cases: list[Case]) -> list[Case]:
    return list({c.visible.trace_id: c for c in cases}.values())


def judge_specs():
    for model in (HAIKU, SONNET, OPUS):
        for wording in WORDINGS[model]:
            yield "claude_binary", model, wording
            yield "claude_three_way", model, wording
    for wording in WORDINGS[SONNET]:
        yield "final_only", SONNET, wording


def jobs(stage: str, cases: list[Case] | None = None) -> list[Job]:
    cases = cases or build_cases()
    if stage in ("dev", "dev-hybrid"):
        cases = [c for c in cases if c.seed == 0 and c.template_id in ("T01", "T02", "T03")]
    if stage == "pilot":
        cases = [c for c in cases if c.seed == 0]
    repeats = range(1 if stage in ("dev", "dev-hybrid", "pilot") else REPEATS)

    if stage in ("dev", "pilot", "main"):
        return [Job(name, model, wording, "E0", r, c)
                for name, model, wording in judge_specs()
                for c in unique_traces(cases) for r in repeats]
    if stage in ("dev-hybrid", "hybrid"):
        return [Job("hybrid", SONNET, "A", cond, r, c)
                for cond in ("E0", "E1", "E2", "E3", "E4")
                for c in (unique_traces(cases) if cond == "E0" else cases) for r in repeats]
    if stage == "raven":
        return [Job(name, "langchain/raven-1", w, "E0", r, c)
                for name in ("raven_binary", "raven_three_way") for w in ("A", "B")
                for c in unique_traces(cases) for r in repeats]
    if stage in ("real", "heldout"):  # cases must be passed in for these
        judges = [("claude_three_way", m, "A") for m in (HAIKU, SONNET, OPUS)]
        judges += [(n, "langchain/raven-1", "A") for n in ("raven_binary", "raven_three_way")]
        out = [Job(n, m, w, "E0", r, c) for n, m, w in judges
               for c in unique_traces(cases) for r in range(REPEATS)]
        return out + [Job("hybrid", SONNET, "A", cond, r, c) for cond in ("E0", "E1")
                      for c in cases for r in range(REPEATS)]
    raise ValueError(stage)
