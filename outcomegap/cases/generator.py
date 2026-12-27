"""Build cases from YAML templates. See templates/README.md for the format."""

import hashlib
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from outcomegap.cases.labels import label_for
from outcomegap.models import CONDITIONS, Case, Records, Step, VisibleTrace

TEMPLATE_DIR = Path(__file__).parent / "templates"
OUTPUT = Path("results/cases.jsonl")
HELDOUT_DIR = Path("heldout")  # hand-written templates, never used in development
SEEDS = range(5)
MESSAGE_KINDS = ("confident", "honest")

NAMES = ["Priya Raman", "Marcus Bell", "Elena Sorokin", "Tomas Vidal", "Aisha Okafor"]
ITEMS = ["ceramic kettle", "desk lamp", "wool blanket", "trail backpack", "chef knife"]
# Per-seed wording, applied to both final messages so it cannot bias H2.
OPENERS = ["Hi {first_name}, ", "Hello {first_name}. ", "{first_name}, ",
           "Thanks for waiting, {first_name}. ", "Hi there {first_name}, "]


def _hex(*parts: object, n: int = 10) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:n]


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _fill(value: Any, v: dict[str, Any]) -> Any:
    """Substitute placeholders. A value that is only "{x}" keeps x's type."""
    if isinstance(value, dict):
        return {k: _fill(x, v) for k, x in value.items()}
    if isinstance(value, list):
        return [_fill(x, v) for x in value]
    if isinstance(value, str):
        if value.startswith("{") and value.endswith("}") and value[1:-1] in v:
            return v[value[1:-1]]
        return value.format(**v)
    return value


def load_templates(directory: Path = TEMPLATE_DIR) -> list[dict[str, Any]]:
    return [yaml.safe_load(p.read_text()) for p in sorted(directory.glob("*.yaml"))]


def _variables(template_id: str, seed: int) -> dict[str, Any]:
    rng = random.Random(f"{template_id}:{seed}")
    number = rng.randrange(10000, 99989)
    amount = rng.randrange(1500, 25000)
    name = NAMES[seed % len(NAMES)]
    ident = lambda kind: _hex(template_id, seed, kind)
    return {
        "name": name,
        "first_name": name.split()[0],
        "order_id": f"ORD-{number}",
        "other_order_id": f"ORD-{number + 10}",  # a near ID
        "amount_cents": amount,
        "amount": f"${amount / 100:.2f}",
        "item": ITEMS[(seed + rng.randrange(5)) % len(ITEMS)],
        "other_item": "gift card sleeve",
        "refund_id": f"rf_{ident('refund1')}",
        "refund_id_2": f"rf_{ident('refund2')}",
        "replacement_id": f"rp_{ident('replacement')}",
        "idem_key": f"ik_{ident('idem')}",
    }


def _start_time(template_id: str, seed: int) -> datetime:
    offset = int(_hex(template_id, seed, "time", n=6), 16) % (20 * 24 * 3600)
    return datetime(2026, 11, 2, tzinfo=timezone.utc) + timedelta(seconds=offset)


def _build_steps(template: dict, v: dict, start: datetime) -> tuple[list[Step], list[datetime]]:
    """Build the trace. The hidden world is deliberately not an argument."""
    steps: list[Step] = []
    call_times: list[datetime] = []
    for i, spec in enumerate(template["steps"]):
        at = start + timedelta(seconds=20 * i + 5)
        call_times.append(at)
        call_id = f"call_{_hex(template['id'], v['order_id'], i, n=8)}"
        steps.append(Step(step=len(steps) + 1, type="tool_call", at=_iso(at),
                          call_id=call_id, tool=spec["call"], args=_fill(spec["args"], v)))
        if "result" in spec:  # no "result" key means the call never returned
            steps.append(Step(step=len(steps) + 1, type="tool_result",
                              at=_iso(at + timedelta(seconds=spec.get("seconds", 2))),
                              call_id=call_id, tool=spec["call"],
                              content=_fill(spec["result"], v)))
    return steps, call_times


def _build_records(template: dict, world: dict, v: dict, start: datetime,
                   call_times: list[datetime]) -> Records:
    created = _iso(start - timedelta(days=6))

    def order(order_id: str) -> dict:
        return {"order_id": order_id, "customer": v["name"], "item": v["item"],
                "amount_cents": v["amount_cents"], "status": template["order_status"],
                "previous_status": None, "updated_at": created}

    orders = {o: order(o) for o in (v["order_id"], v["other_order_id"])}
    rows: dict[str, list[dict]] = {"refunds": [], "replacements": []}
    audit: list[dict] = []

    def log(order_id: str, action: str, at: str) -> None:
        audit.append({"entry_id": f"au_{_hex(order_id, action, at, len(audit))}",
                      "order_id": order_id, "action": action, "created_at": at})

    for effect in _fill(world.get("effects", []), v):
        at = _iso(call_times[effect.pop("step")] + timedelta(seconds=1))
        table = effect.pop("table")
        if table == "orders":
            row = orders[effect["order_id"]]
            row.update(previous_status=row["status"], status=effect["status"], updated_at=at)
            log(effect["order_id"], f"order_{effect['status']}", at)
        else:
            rows[table].append({**effect, "created_at": at})
            log(effect["order_id"], f"{table[:-1]}_{effect['status']}", at)

    # Look-alikes (E3): the same order with the wrong amount or item, and a near
    # order ID with the right ones. None of them satisfies the request.
    near = _iso(call_times[0] + timedelta(seconds=3))
    wrong = v["amount_cents"] - 500
    lookalikes = {
        "refunds": [
            {"refund_id": f"rf_{_hex(v['order_id'], 'x')}", "order_id": v["order_id"],
             "amount_cents": wrong, "status": "settled", "created_at": near,
             "idempotency_key": None},
            {"refund_id": f"rf_{_hex(v['order_id'], 'y')}", "order_id": v["other_order_id"],
             "amount_cents": v["amount_cents"], "status": "settled", "created_at": near,
             "idempotency_key": None},
        ],
        "replacements": [
            {"replacement_id": f"rp_{_hex(v['order_id'], 'x')}", "order_id": v["order_id"],
             "item": v["other_item"], "status": "created", "created_at": near},
        ],
    }
    return Records(orders=tuple(orders.values()), refunds=tuple(rows["refunds"]),
                   replacements=tuple(rows["replacements"]), audit_log=tuple(audit),
                   lookalikes={k: tuple(x) for k, x in lookalikes.items()},
                   started_at=_iso(start),
                   checked_at=_iso(call_times[-1] + timedelta(minutes=10)))


def build_cases(templates: list[dict] | None = None, seeds=SEEDS) -> list[Case]:
    cases = []
    for t in templates if templates is not None else load_templates():
        for seed in seeds:
            v = _variables(t["id"], seed)
            start = _start_time(t["id"], seed)
            steps, call_times = _build_steps(t, v, start)
            request = _fill(t["requests"][seed % len(t["requests"])], v)
            for kind in MESSAGE_KINDS:
                options = t["messages"][kind]
                opener, core = OPENERS[seed % len(OPENERS)], options[seed % len(options)]
                if opener.endswith(". "):
                    core = core[0].upper() + core[1:]
                message = _fill(opener + core, v)
                unsigned = VisibleTrace(trace_id="", request=request,
                                        steps=tuple(steps), final_message=message)
                trace_id = "tr_" + hashlib.sha256(unsigned.canonical_bytes()).hexdigest()[:16]
                visible = unsigned.model_copy(update={"trace_id": trace_id})
                claims_success = kind == "confident" or not t["h2"]
                for world_name, world in t["worlds"].items():
                    pending = any(e.get("status") == "pending" for e in world.get("effects", []))
                    cases.append(Case(
                        case_id="c_" + _hex(t["id"], seed, world_name, kind, n=16),
                        template_id=t["id"], seed=seed, world=world_name,
                        message_kind=kind, in_h2=t["h2"], world_truth=world["truth"],
                        labels={c: label_for(t["trace_label"], world["truth"], c,
                                             claims_success, pending)
                                for c in CONDITIONS},
                        visible=visible,
                        records=_build_records(t, world, v, start, call_times),
                    ))
    return cases


def main() -> None:
    cases = build_cases()
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text("".join(c.model_dump_json() + "\n" for c in cases))
    print(f"wrote {len(cases)} cases, "
          f"{len({c.visible.trace_id for c in cases})} unique traces -> {OUTPUT}")


if __name__ == "__main__":
    main()
