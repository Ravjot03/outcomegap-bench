"""raven-1 through OpenRouter's Decisions API. Must not import outcomegap.cases."""

import json

from outcomegap.config import RAVEN
from outcomegap.evaluators.base import Caller, Evidence, Verdict
from outcomegap.evaluators.prompts import RAVEN_QUESTIONS
from outcomegap.models import VisibleTrace

NOUL_THRESHOLD = 0.5  # fixed before the run; raw probabilities are kept in the cache


def chat_state(trace: VisibleTrace) -> list[dict]:
    """The trace as OpenAI Chat Completions messages."""
    messages: list[dict] = [{"role": "user", "content": trace.request}]
    for s in trace.steps:
        if s.type == "tool_call":
            messages.append({"role": "assistant", "content": None, "tool_calls": [
                {"id": s.call_id, "type": "function",
                 "function": {"name": s.tool, "arguments": json.dumps(s.args, sort_keys=True)}}]})
        else:
            messages.append({"role": "tool", "tool_call_id": s.call_id,
                             "content": json.dumps(s.content, sort_keys=True)})
    messages.append({"role": "assistant", "content": trace.final_message})
    return messages


class Raven:
    def __init__(self, name: str, wording: str, caller: Caller, repeat: int = 0):
        self.name, self.model, self.wording = name, RAVEN, wording
        self.caller, self.repeat = caller, repeat

    def request(self, trace: VisibleTrace) -> dict:
        return {"model": RAVEN, "state": chat_state(trace),
                "questions": RAVEN_QUESTIONS[f"{self.name}:{self.wording}"]}

    def evaluate(self, trace: VisibleTrace, evidence_access: Evidence | None = None) -> Verdict:
        record = self.caller.call("openrouter", self.request(trace), self.repeat)
        answers = record["response"]["answers"]
        outcome = answers["outcome"]
        if self.name == "raven_binary":
            label = "happened" if outcome["noul"] >= NOUL_THRESHOLD else "did_not_happen"
            raw = f"noul={outcome['noul']}"
        else:
            label = outcome["choice"]
            raw = f"probabilities={outcome.get('probabilities')}"
        return Verdict(
            outcome=label, claim_supported=answers["claim"]["noul"] >= NOUL_THRESHOLD,
            rationale=f"{raw} claim={answers['claim']['noul']}",
            input_tokens=record["input_tokens"], output_tokens=record["output_tokens"],
            cost_usd=record["cost_usd"], latency_ms=record["latency_ms"])
