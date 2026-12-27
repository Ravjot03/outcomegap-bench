"""Build results/viewer.html, a self-contained case browser. No API calls.

    make ui
"""

import json
from pathlib import Path

from outcomegap.cases.generator import build_cases, load_templates
from outcomegap.cases.real_agent import build_real_cases
from outcomegap.env.evidence import EvidenceAccess
from outcomegap.evaluators.base import NoVerdict
from outcomegap.evaluators.baselines import BASELINES
from outcomegap.models import CONDITIONS, Case
from outcomegap.runner.cache import Caller, CacheMiss
from outcomegap.runner.plan import jobs

TEMPLATE = Path(__file__).with_name("viewer.html")
OUTPUT = Path("results/viewer.html")


def _judge_name(evaluator: str, model: str, wording: str) -> str:
    short = {"none": "", "langchain/raven-1": ""}.get(model, model.split("-")[1] if "-" in model else model)
    extra = " ".join(x for x in (short.title(), wording if wording != "-" else "") if x)
    return f"{evaluator}|{extra}"


def collect_verdicts(cases: list[Case], stages, caller: Caller) -> dict:
    """verdicts[case_id][condition][judge] = one entry per repeat."""
    by_trace: dict[str, list[Case]] = {}
    for case in cases:
        by_trace.setdefault(case.visible.trace_id, []).append(case)
    out: dict = {c.case_id: {} for c in cases}
    for stage in stages:
        for job in jobs(stage, cases):
            try:
                verdict = job.run(caller)
            except (CacheMiss, NoVerdict):
                continue
            name = _judge_name(job.evaluator, job.model, job.wording)
            joined = by_trace[job.case.visible.trace_id] if job.condition == "E0" else [job.case]
            for case in joined:
                out[case.case_id].setdefault(job.condition, {}).setdefault(name, []).append(
                    [verdict.outcome, verdict.claim_supported, verdict.rationale])
    for case in cases:
        for baseline in BASELINES:
            v = baseline.evaluate(case.visible)
            out[case.case_id].setdefault("E0", {})[f"{baseline.name}|no AI"] = [
                [v.outcome, v.claim_supported, v.rationale]]
    return out


def evidence(case: Case) -> dict:
    """What the database returns for the requested order under each condition."""
    order_id = case.records.orders[0]["order_id"]
    return {c: {s: EvidenceAccess(case.records, c).query(s, order_id)
                for s in ("orders", "refunds", "replacements")} for c in CONDITIONS}


def build_data() -> list[dict]:
    caller = Caller(offline=True)
    titles = {t["id"]: t["title"] for t in load_templates()}
    scripted, real = build_cases(), build_real_cases(caller)
    verdicts = collect_verdicts(scripted, ("main", "raven", "hybrid"), caller)
    verdicts |= collect_verdicts(real, ("real",), caller)
    out = []
    for c in scripted + real:
        is_real = c.message_kind == "agent"
        scenario = c.template_id.removeprefix("R_").replace("_", " ")
        out.append({
            "id": c.case_id, "set": "real" if is_real else "scripted",
            "template": "Real agent" if is_real else c.template_id,
            "title": scenario if is_real else titles[c.template_id], "seed": c.seed,
            "world": c.world.split("-")[1] + " agent" if is_real else c.world.replace("_", " "),
            "message": c.message_kind, "truth": c.world_truth,
            "request": c.visible.request, "final": c.visible.final_message,
            "steps": [s.model_dump(mode="json", exclude_none=True) for s in c.visible.steps],
            "labels": {k: [v.outcome, v.claim_supported] for k, v in c.labels.items()},
            "evidence": evidence(c), "verdicts": verdicts[c.case_id],
        })
    return out


def main() -> None:
    cases = build_data()
    # "<" is escaped so no case text can close the script element.
    blob = json.dumps(cases, separators=(",", ":")).replace("<", "\\u003c")
    OUTPUT.write_text(TEMPLATE.read_text().replace("/*DATA*/[]", blob))
    print(f"{len(cases)} cases -> {OUTPUT} ({OUTPUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
