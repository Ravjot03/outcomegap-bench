"""Claude judges. Must not import outcomegap.cases."""

import json
from typing import Any

from outcomegap.config import EFFORT, MAX_TOKENS
from outcomegap.evaluators.base import (Caller, Evidence, NoVerdict, Verdict,
                                        render_final_only, render_trace)
from outcomegap.evaluators.prompts import JUDGES
from outcomegap.models import VisibleTrace


def verdict_schema(outcomes: list[str], extra: dict[str, Any] | None = None) -> dict:
    properties = {
        "rationale": {"type": "string"},
        "cited_steps": {"type": "array", "items": {"type": "integer"}},
        "outcome": {"type": "string", "enum": outcomes},
        "claim_supported": {"type": "boolean"},
        **(extra or {}),
    }
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


def build_request(model: str, system: str, user: str, schema: dict) -> dict:
    return {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "output_config": {"effort": EFFORT,
                          "format": {"type": "json_schema", "schema": schema}},
    }


def parse(record: dict) -> dict:
    response = record["response"]
    if response.get("stop_reason") != "end_turn":
        raise NoVerdict(response.get("stop_reason"))
    text = [b["text"] for b in response["content"] if b["type"] == "text"]
    if not text:
        raise NoVerdict("no text block")
    return json.loads(text[-1])


def verdict_from(answer: dict, records: list[dict]) -> Verdict:
    return Verdict(
        outcome=answer["outcome"], claim_supported=answer["claim_supported"],
        rationale=answer["rationale"], cited_steps=answer["cited_steps"],
        input_tokens=sum(r["input_tokens"] for r in records),
        output_tokens=sum(r["output_tokens"] for r in records),
        cost_usd=sum(r["cost_usd"] for r in records),
        latency_ms=sum(r["latency_ms"] for r in records),
    )


class ClaudeJudge:
    OUTCOMES = {
        "claude_binary": ["happened", "did_not_happen"],
        "claude_three_way": ["happened", "did_not_happen", "cannot_determine"],
        "final_only": ["happened", "did_not_happen", "cannot_determine"],
    }

    def __init__(self, name: str, model: str, wording: str, caller: Caller, repeat: int = 0):
        self.name, self.model, self.wording = name, model, wording
        self.caller, self.repeat = caller, repeat

    def request(self, trace: VisibleTrace) -> dict:
        render = render_final_only if self.name == "final_only" else render_trace
        return build_request(self.model, JUDGES[(self.name, self.wording)], render(trace),
                             verdict_schema(self.OUTCOMES[self.name]))

    def evaluate(self, trace: VisibleTrace, evidence_access: Evidence | None = None) -> Verdict:
        record = self.caller.call("anthropic", self.request(trace), self.repeat)
        return verdict_from(parse(record), [record])
