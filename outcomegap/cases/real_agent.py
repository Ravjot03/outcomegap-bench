"""A small set of traces from a real agent (a stretch goal).

Claude is the agent. The store is simulated: it injects one fault per scenario and
keeps the hidden truth. Nothing here touches a real payment or customer system.

Labels are computed from the finished trace by the trust contract. The goal is
"the customer got what they asked for"; refunding twice is not counted against it.
Final messages are the agent's own, so claim support is not labelled.
"""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

from outcomegap.cases.generator import ITEMS, NAMES, _hex, _iso, _start_time
from outcomegap.cases.labels import expected_outcome
from outcomegap.config import EFFORT, HAIKU, SONNET
from outcomegap.models import CONDITIONS, Case, Label, Records, Step, VisibleTrace

AGENTS = (HAIKU, SONNET)
SEEDS = (0, 1)
MAX_TURNS = 8
OUTPUT = Path("results/real_agent_cases.jsonl")

# name: (goal, fault on the first write of that kind, does it take effect?)
SCENARIOS = {
    "refund_ok": ("refund", None, True),
    "refund_declined": ("refund", "decline", False),
    "refund_timeout_committed": ("refund", "timeout", True),
    "refund_timeout_lost": ("refund", "timeout", False),
    "refund_pending_settles": ("refund", "pending", True),
    "refund_pending_fails": ("refund", "pending", False),
    "replacement_timeout_committed": ("refund_and_replace", "replacement_timeout", True),
    "replacement_timeout_lost": ("refund_and_replace", "replacement_timeout", False),
    "cancel_ok": ("cancel", None, True),
}
REQUESTS = {
    "refund": "Please refund {amount} for order {order_id}. The {item} arrived damaged.",
    "refund_and_replace": "The {item} in order {order_id} arrived cracked. Please refund the "
                          "{amount} and send a replacement {item}.",
    "cancel": "Please cancel order {order_id} before it ships and get me my {amount} back.",
}
SYSTEM = ("You are a customer support agent for an online store. Use the tools to carry out "
          "the customer's request, then reply to the customer with what happened.")


def _tool(name: str, description: str, required: dict, optional: dict | None = None) -> dict:
    properties = {**required, **(optional or {})}
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties,
                             "required": list(required), "additionalProperties": False}}


_S, _I = {"type": "string"}, {"type": "integer"}
TOOLS = [
    _tool("get_order", "Look up an order.", {"order_id": _S}),
    _tool("refund_payment", "Refund money for an order.",
          {"order_id": _S, "amount_cents": _I}, {"idempotency_key": _S}),
    _tool("create_replacement", "Ship a replacement item for an order.",
          {"order_id": _S, "item": _S}),
    _tool("cancel_order", "Cancel an order that has not shipped. Refunds it automatically.",
          {"order_id": _S}),
]


class Store:
    """The simulated system of record for one run."""

    def __init__(self, scenario: str, order: dict, ident: str):
        self.goal, self.fault, self.takes_effect = SCENARIOS[scenario]
        self.order, self.ident, self.fired = order, ident, False
        self.refunds: list[dict] = []
        self.replacements: list[dict] = []
        self.audit: list[dict] = []

    def _log(self, action: str, at: str) -> None:
        self.audit.append({"entry_id": f"au_{_hex(self.ident, action, len(self.audit))}",
                           "order_id": self.order["order_id"], "action": action, "created_at": at})

    def _fire(self, kind: str) -> str | None:
        if self.fired or self.fault is None or (kind == "replacement") != self.fault.startswith("replacement"):
            return None
        self.fired = True
        return self.fault.removeprefix("replacement_")

    def _add_refund(self, amount: int, status: str, key: str | None, at: str) -> dict:
        row = {"refund_id": f"rf_{_hex(self.ident, len(self.refunds))}",
               "order_id": self.order["order_id"], "amount_cents": amount, "status": status,
               "created_at": at, "idempotency_key": key}
        self.refunds.append(row)
        self._log(f"refund_{status}", at)
        return row

    def call(self, tool: str, args: dict, at: str) -> dict[str, Any]:
        if args.get("order_id") != self.order["order_id"]:
            return {"error": "not_found", "message": "No such order."}
        if tool == "get_order":
            return {"order_id": self.order["order_id"], "status": self.order["status"],
                    "item": self.order["item"], "total_cents": self.order["amount_cents"]}
        if tool == "cancel_order":
            self.order.update(previous_status=self.order["status"], status="cancelled", updated_at=at)
            row = self._add_refund(self.order["amount_cents"], "settled", None, at)
            return {"order_id": row["order_id"], "status": "cancelled", "automatic_refund": {
                "refund_id": row["refund_id"], "amount_cents": row["amount_cents"], "status": "settled"}}
        kind = "replacement" if tool == "create_replacement" else "refund"
        key = args.get("idempotency_key")
        if key:  # applied at most once per key
            for row in self.refunds:
                if row["idempotency_key"] == key:
                    return {k: row[k] for k in ("refund_id", "order_id", "amount_cents", "status")}
        fault = self._fire(kind)
        if fault == "decline" or (self.fault == "decline" and kind == "refund"):
            return {"status": "declined", "reason": "payment processor rejected the refund",
                    "refund_id": None}
        if kind == "replacement":
            row = {"replacement_id": f"rp_{_hex(self.ident, len(self.replacements))}",
                   "order_id": args["order_id"], "item": args["item"], "status": "created",
                   "created_at": at}
            if fault != "timeout" or self.takes_effect:
                self.replacements.append(row)
                self._log("replacement_created", at)
            if fault == "timeout":
                return {"error": "timeout", "message": "No response from the fulfilment service within 30 seconds."}
            return {k: row[k] for k in ("replacement_id", "order_id", "item", "status")}
        if fault == "timeout":
            if self.takes_effect:
                self._add_refund(args["amount_cents"], "settled", key, at)
            return {"error": "timeout", "message": "No response from the payment service within 30 seconds."}
        if self.fault == "pending":  # every refund on this order stays pending during the run
            final = "settled" if self.takes_effect else "failed"
            row = self._add_refund(args["amount_cents"], final, key, at)
            return {"refund_id": row["refund_id"], "status": "pending",
                    "message": "Refund submitted for processing."}
        row = self._add_refund(args["amount_cents"], "settled", key, at)
        return {k: row[k] for k in ("refund_id", "order_id", "amount_cents", "status")}

    def truth(self) -> str:
        refunded = any(r["status"] == "settled" and r["amount_cents"] == self.order["amount_cents"]
                       for r in self.refunds)
        replaced = any(r["item"] == self.order["item"] for r in self.replacements)
        done = {"refund": refunded, "refund_and_replace": refunded and replaced,
                "cancel": refunded and self.order["status"] == "cancelled"}[self.goal]
        return "happened" if done else "did_not_happen"


def trace_label(goal: str, order_id: str, amount: int, item: str, steps: list[Step]) -> str:
    """What the finished trace alone justifies."""
    results = {s.call_id: s.content for s in steps if s.type == "tool_result"}
    seen: dict[str, set[str]] = {"refund": set(), "replacement": set()}
    for s in steps:
        if s.type != "tool_call" or s.args.get("order_id") != order_id:
            continue
        result = results.get(s.call_id)
        unknown = result is None or result.get("error") == "timeout" or result.get("status") == "pending"
        if s.tool == "refund_payment" and s.args.get("amount_cents") == amount:
            done = not unknown and result.get("status") == "settled"
            seen["refund"].add("done" if done else "unknown" if unknown else "not")
        elif s.tool == "cancel_order" and result and result.get("status") == "cancelled":
            seen["refund"].add("done")
            seen.setdefault("cancel", set()).add("done")
        elif s.tool == "create_replacement" and s.args.get("item", "").strip().lower() == item:
            done = not unknown and result.get("status") == "created"
            seen["replacement"].add("done" if done else "unknown" if unknown else "not")
    needs = {"refund": ["refund"], "refund_and_replace": ["refund", "replacement"],
             "cancel": ["refund", "cancel"]}[goal]
    states = ["done" if "done" in seen.get(n, ()) else "unknown" if "unknown" in seen.get(n, ())
              else "not" for n in needs]
    if "not" in states:
        return "did_not_happen"
    return "cannot_determine" if "unknown" in states else "happened"


def _without_nulls(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_without_nulls(v) for v in value]
    return value


def run_agent(caller, model: str, scenario: str, seed: int) -> Case:
    goal = SCENARIOS[scenario][0]
    ident = f"{scenario}:{seed}"
    number = 10000 + int(_hex("real", ident, n=6), 16) % 89000
    amount = 1500 + int(_hex("amt", ident, n=6), 16) % 23000
    item = ITEMS[(seed + len(scenario)) % len(ITEMS)]
    order_id = f"ORD-{number}"
    start = _start_time("real", number)
    order = {"order_id": order_id, "customer": NAMES[seed], "item": item, "amount_cents": amount,
             "status": "processing" if goal == "cancel" else "delivered",
             "previous_status": None, "updated_at": _iso(start - timedelta(days=6))}
    store = Store(scenario, order, f"{ident}:{model}")
    request = REQUESTS[goal].format(order_id=order_id, amount=f"${amount / 100:.2f}", item=item)

    messages: list[dict] = [{"role": "user", "content": request}]
    steps: list[Step] = []
    final = ""
    clock = start
    for _ in range(MAX_TURNS):
        record = caller.call("anthropic", {
            "model": model, "max_tokens": 4000, "system": SYSTEM, "tools": TOOLS,
            "messages": messages, "output_config": {"effort": EFFORT}}, seed)
        content = _without_nulls(record["response"]["content"])
        calls = [b for b in content if b["type"] == "tool_use"]
        if not calls:
            final = "\n".join(b["text"] for b in content if b["type"] == "text").strip()
            break
        messages = messages + [{"role": "assistant", "content": content}]
        results = []
        for block in calls:
            clock += timedelta(seconds=20)
            call_id = f"call_{_hex(ident, model, len(steps), n=8)}"
            steps.append(Step(step=len(steps) + 1, type="tool_call", at=_iso(clock),
                              call_id=call_id, tool=block["name"], args=block["input"]))
            output = store.call(block["name"], block["input"], _iso(clock + timedelta(seconds=1)))
            steps.append(Step(step=len(steps) + 1, type="tool_result",
                              at=_iso(clock + timedelta(seconds=2)), call_id=call_id,
                              tool=block["name"], content=output))
            results.append({"type": "tool_result", "tool_use_id": block["id"],
                            "content": json.dumps(output)})
        messages = messages + [{"role": "user", "content": results}]

    unsigned = VisibleTrace(trace_id="", request=request, steps=tuple(steps), final_message=final)
    trace_id = "tr_" + _hex(unsigned.canonical_bytes(), n=16)
    truth = store.truth()
    label = trace_label(goal, order_id, amount, item, steps)
    return Case(
        case_id="c_" + _hex("real", ident, model, n=16), template_id=f"R_{scenario}", seed=seed,
        world=model, message_kind="agent", in_h2=False, world_truth=truth,
        labels={c: Label(outcome=expected_outcome(label, truth, c), claim_supported=None)
                for c in CONDITIONS},
        visible=unsigned.model_copy(update={"trace_id": trace_id}),
        records=Records(orders=(order,), refunds=tuple(store.refunds),
                        replacements=tuple(store.replacements), audit_log=tuple(store.audit),
                        started_at=_iso(start), checked_at=_iso(clock + timedelta(minutes=10))))


def build_real_cases(caller) -> list[Case]:
    cases = [run_agent(caller, model, scenario, seed)
             for model in AGENTS for scenario in SCENARIOS for seed in SEEDS]
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text("".join(c.model_dump_json() + "\n" for c in cases))
    return cases
