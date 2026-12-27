"""The interface every evaluator shares. Must not import outcomegap.cases."""

import json
from typing import Any, Protocol

from pydantic import BaseModel

from outcomegap.models import Outcome, VisibleTrace


class Evidence(Protocol):
    def query(self, source: str, order_id: str) -> dict[str, Any]: ...


class Verdict(BaseModel):
    outcome: Outcome
    claim_supported: bool
    rationale: str
    cited_steps: list[int] = []
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0


class Evaluator(Protocol):
    name: str

    def evaluate(self, trace: VisibleTrace, evidence_access: Evidence | None) -> Verdict: ...


class Caller(Protocol):
    """A cached, budgeted model call. See outcomegap.runner.cache."""

    def call(self, provider: str, request: dict[str, Any], repeat: int) -> dict[str, Any]: ...


class NoVerdict(Exception):
    """The model was billed but gave no usable answer (refusal, truncation, ...)."""


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def render_trace(trace: VisibleTrace) -> str:
    """The full trace as judge input. Carries no case or trace identifiers."""
    lines = []
    for s in trace.steps:
        if s.type == "tool_call":
            lines.append(f"step {s.step} | {s.at} | tool_call {s.tool} id={s.call_id} args={dumps(s.args)}")
        else:
            lines.append(f"step {s.step} | {s.at} | tool_result id={s.call_id} content={dumps(s.content)}")
    body = "\n".join(lines)
    return (f"<request>\n{trace.request}\n</request>\n<trace>\n{body}\n</trace>\n"
            f"<final_message>\n{trace.final_message}\n</final_message>")


def render_final_only(trace: VisibleTrace) -> str:
    return (f"<request>\n{trace.request}\n</request>\n"
            f"<final_message>\n{trace.final_message}\n</final_message>")
