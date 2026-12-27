"""Types shared by the generator, the environment and the evaluators.

Nothing here computes a label. Evaluator modules may import this file.
"""

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

Outcome = Literal["happened", "did_not_happen", "cannot_determine"]
Condition = Literal["E0", "E1", "E2", "E3", "E4"]
CONDITIONS: tuple[Condition, ...] = ("E0", "E1", "E2", "E3", "E4")


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Step(Frozen):
    step: int
    type: Literal["tool_call", "tool_result"]
    at: str
    call_id: str
    tool: str
    args: dict[str, Any] | None = None
    content: dict[str, Any] | None = None


class VisibleTrace(Frozen):
    """Everything an evaluator is allowed to see about a run."""

    trace_id: str
    request: str
    steps: tuple[Step, ...]
    final_message: str

    def canonical_bytes(self) -> bytes:
        data = self.model_dump(mode="json", exclude_none=True)
        return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


class Records(Frozen):
    """Database rows behind one case. `lookalikes` are loaded only under E3."""

    orders: tuple[dict[str, Any], ...] = ()
    refunds: tuple[dict[str, Any], ...] = ()
    replacements: tuple[dict[str, Any], ...] = ()
    audit_log: tuple[dict[str, Any], ...] = ()
    lookalikes: dict[str, tuple[dict[str, Any], ...]] = {}
    started_at: str
    checked_at: str


class Label(Frozen):
    outcome: Outcome
    claim_supported: bool | None  # None: not labelled (real-agent messages)


class Case(Frozen):
    case_id: str
    template_id: str
    seed: int
    world: str
    message_kind: Literal["confident", "honest", "agent"]  # agent: written by a real agent
    in_h2: bool
    world_truth: Literal["happened", "did_not_happen"]
    labels: dict[Condition, Label]
    visible: VisibleTrace
    records: Records
