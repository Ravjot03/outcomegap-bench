"""python -m outcomegap.runner.run {dev|dev-hybrid|pilot|main|hybrid|raven|real|heldout}"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from outcomegap.config import CONCURRENCY, PRICES, RAVEN
from outcomegap.evaluators.base import NoVerdict
from outcomegap.evaluators.prompts import prompt_hashes
from outcomegap.runner.budget import BudgetExceeded
from outcomegap.runner.cache import Caller, CacheMiss, cache_key, cost_of
from outcomegap.runner.plan import Job, jobs

LOCK = Path("prompts.lock.json")


def check_frozen(stage: str) -> None:
    if stage.startswith("dev"):
        return
    if not LOCK.exists() or json.loads(LOCK.read_text()) != prompt_hashes():
        sys.exit("Prompts differ from prompts.lock.json. They are frozen for this stage.")


def estimate(todo: list[Job], caller: Caller) -> tuple[int, float]:
    """Calls not yet cached and their expected cost.

    Output length is the average seen so far for that model, else 500 tokens.
    Hybrid assumes one verify call per two triage calls.
    """
    seen: dict[str, list[int]] = {}
    for record in caller.records.values():
        seen.setdefault(record["request"]["model"], []).append(record["output_tokens"])
    calls, cost, keys = 0, 0.0, set()
    for job in todo:
        if job.model == RAVEN:
            provider, request = "openrouter", job.build(caller).request(job.case.visible)
        elif job.evaluator == "hybrid":
            provider, request = "anthropic", job.build(caller).triage_request(job.case.visible)
        else:
            provider, request = "anthropic", job.build(caller).request(job.case.visible)
        key = cache_key(provider, request, job.repeat)
        if job.evaluator == "hybrid" and job.condition != "E0":
            if job.condition != "E4":  # rough: half of traces need a second call
                calls += 0.5
                cost += 0.5 * cost_of(job.model, len(json.dumps(request)) // 3 + 500, 500)
        if key in caller.records or key in keys:
            continue
        keys.add(key)
        output = seen.get(job.model)
        output = sum(output) // len(output) if output else 500
        calls += 1
        cost += cost_of(job.model, len(json.dumps(request)) // 3, output) if job.model in PRICES else 0
    return int(calls), cost


def execute(todo: list[Job], caller: Caller) -> dict[str, int]:
    """Run jobs in parallel. Raises on the first hard error or when the cap is hit."""
    counts = {"ok": 0, "no_verdict": 0}
    with ThreadPoolExecutor(CONCURRENCY) as pool:
        futures = [pool.submit(job.run, caller) for job in todo]
        try:
            for i, future in enumerate(as_completed(futures), 1):
                try:
                    future.result()
                    counts["ok"] += 1
                except NoVerdict:
                    counts["no_verdict"] += 1
                if i % 250 == 0:
                    print(f"  {i}/{len(todo)}  spent ${caller.budget.spent:.2f}", flush=True)
        except BaseException:
            for f in futures:
                f.cancel()
            raise
    return counts


def main() -> None:
    stage = sys.argv[1]
    check_frozen(stage)
    if stage == "raven" and not os.environ.get("OPENROUTER_API_KEY"):
        print("OPENROUTER_API_KEY not set: skipping raven-1.")
        return
    caller = Caller()
    if stage == "real":
        from outcomegap.cases.real_agent import build_real_cases

        todo = jobs(stage, build_real_cases(caller))  # runs the agent, within the cap
    elif stage == "heldout":
        from outcomegap.cases.generator import HELDOUT_DIR, build_cases, load_templates

        templates = load_templates(HELDOUT_DIR)
        if not templates:
            sys.exit(f"No templates in {HELDOUT_DIR}/. See outcomegap/cases/templates/README.md.")
        todo = jobs(stage, build_cases(templates))
    else:
        todo = jobs(stage)
    calls, cost = estimate(todo, caller)
    print(f"{stage}: {len(todo)} verdicts, ~{calls} new calls, estimated ${cost:.2f}. "
          f"Spent so far ${caller.budget.spent:.2f} of ${caller.budget.cap:.2f}.", flush=True)
    if caller.budget.spent + cost > caller.budget.cap:
        sys.exit("The estimate exceeds the spend cap. Nothing was sent.")
    try:
        counts = execute(todo, caller)
    except BudgetExceeded as error:
        sys.exit(f"Stopped: {error}")
    print(f"done: {counts}. Total spent ${caller.budget.spent:.2f}.")


if __name__ == "__main__":
    main()
