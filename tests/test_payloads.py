"""Required tests 2 (judge payloads) and 5 (every call and result is shown)."""

import json
import re

from outcomegap.env.evidence import EvidenceAccess
from outcomegap.evaluators.base import dumps
from outcomegap.runner.cache import Caller
from outcomegap.runner.plan import jobs

from test_no_leaks import FORBIDDEN_ANYWHERE

# Answer options in instructions are not leaks; these never belong anywhere.
NEVER = re.compile(r"world_truth|expected_outcome|lookalike|template|\bT\d{2}\b")


def _request(job, caller):
    evaluator = job.build(caller)
    if job.evaluator == "hybrid":
        return evaluator.triage_request(job.case.visible)
    return evaluator.request(job.case.visible)


def _case_data(request):
    """The part of a request that comes from the case."""
    if "state" in request:
        return json.dumps(request["state"])
    return request["messages"][0]["content"]


def test_no_leaks_in_any_judge_payload(cases, tmp_path):
    caller = Caller(tmp_path, offline=True)
    for stage in ("main", "hybrid", "raven"):
        for job in jobs(stage, cases):
            request = _request(job, caller)
            text = json.dumps(request)
            assert not NEVER.search(text), NEVER.search(text)
            data = _case_data(request)
            assert not FORBIDDEN_ANYWHERE.search(data), FORBIDDEN_ANYWHERE.search(data)
            for hidden in (job.case.case_id, job.case.visible.trace_id):
                assert hidden not in text


def test_every_call_and_result_is_in_the_payload(cases, tmp_path):
    caller = Caller(tmp_path, offline=True)
    todo = [j for stage in ("main", "hybrid", "raven") for j in jobs(stage, cases)
            if j.evaluator != "final_only" and j.repeat == 0]
    for job in todo:
        data = _case_data(_request(job, caller))
        for step in job.case.visible.steps:
            assert step.call_id in data
            if "state" not in _request(job, caller):
                body = step.args if step.type == "tool_call" else step.content
                assert f"step {step.step} |" in data and dumps(body) in data
        if "state" in _request(job, caller):
            state = _request(job, caller)["state"]
            shown = sum(1 for m in state if m.get("tool_calls") or m["role"] == "tool")
            assert shown == len(job.case.visible.steps)


def test_final_only_sees_no_trace_and_no_trust_rules(cases, tmp_path):
    for job in jobs("main", cases):
        if job.evaluator == "final_only":
            request = _request(job, Caller(tmp_path, offline=True))
            assert "Trust rules" not in request["system"]
            assert "<trace>" not in _case_data(request)


def test_hybrid_evidence_payload_has_no_leaks(cases):
    for case in cases:
        order = case.records.orders[0]["order_id"]
        for condition in ("E1", "E2", "E3"):
            api = EvidenceAccess(case.records, condition)
            assert not NEVER.search(dumps([api.query(s, order) for s in ("refunds", "audit_log")]))
