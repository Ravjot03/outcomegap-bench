"""Required tests 6 (resume without repeat charges) and 7 (spend cap)."""

import json

import pytest

from outcomegap.config import SONNET
from outcomegap.evaluators.base import NoVerdict
from outcomegap.evaluators.claude import ClaudeJudge
from outcomegap.runner.budget import Budget, BudgetExceeded
from outcomegap.runner.cache import Caller
from outcomegap.runner.plan import jobs
from outcomegap.runner.run import execute


class Fake:
    def __init__(self, stop_reason="end_turn"):
        self.calls, self.stop_reason = 0, stop_reason

    def __call__(self, request):
        self.calls += 1
        answer = {"rationale": "r", "cited_steps": [], "outcome": "happened",
                  "claim_supported": True}
        return {"stop_reason": self.stop_reason, "model": request["model"],
                "content": [{"type": "text", "text": json.dumps(answer)}],
                "usage": {"input_tokens": 1000, "output_tokens": 100}}


def test_resume_has_no_repeat_charges(cases, tmp_path):
    todo = jobs("dev", cases)
    first = Fake()
    caller = Caller(tmp_path, senders={"anthropic": first})
    execute(todo, caller)
    assert first.calls == len(todo) and caller.budget.spent > 0

    again = Fake()
    resumed = Caller(tmp_path, senders={"anthropic": again})
    assert resumed.budget.spent == pytest.approx(caller.budget.spent)
    execute(todo, resumed)
    assert again.calls == 0
    assert resumed.budget.spent == pytest.approx(caller.budget.spent)


def test_repeats_are_separate_calls(cases, tmp_path):
    fake = Fake()
    caller = Caller(tmp_path, senders={"anthropic": fake})
    for repeat in (0, 1, 1):
        ClaudeJudge("claude_binary", SONNET, "A", caller, repeat).evaluate(cases[0].visible)
    assert fake.calls == 2


def test_spend_cap_stops_the_run(cases, tmp_path):
    fake = Fake()
    caller = Caller(tmp_path, budget=Budget(cap=0.20), senders={"anthropic": fake})
    todo = [j for j in jobs("main", cases) if j.model == SONNET]
    with pytest.raises(BudgetExceeded):
        execute(todo, caller)
    assert 0 < fake.calls < len(todo)
    assert caller.budget.spent <= 0.20


def test_cap_blocks_before_sending(cases, tmp_path):
    fake = Fake()
    caller = Caller(tmp_path, budget=Budget(cap=0.0), senders={"anthropic": fake})
    with pytest.raises(BudgetExceeded):
        ClaudeJudge("claude_binary", SONNET, "A", caller).evaluate(cases[0].visible)
    assert fake.calls == 0


def test_unusable_response_is_not_a_verdict(cases, tmp_path):
    caller = Caller(tmp_path, senders={"anthropic": Fake("refusal")})
    with pytest.raises(NoVerdict):
        ClaudeJudge("claude_binary", SONNET, "A", caller).evaluate(cases[0].visible)
    assert caller.budget.spent > 0  # still billed, still counted


def test_identical_parallel_requests_are_sent_once(cases, tmp_path):
    import time
    from concurrent.futures import ThreadPoolExecutor

    fake = Fake()

    def slow(request):
        time.sleep(0.05)
        return fake(request)

    caller = Caller(tmp_path, senders={"anthropic": slow})
    judge = ClaudeJudge("claude_binary", SONNET, "A", caller)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: judge.evaluate(cases[0].visible), range(8)))
    assert fake.calls == 1


def test_resumed_spend_counts_every_paid_line(cases, tmp_path):
    caller = Caller(tmp_path, senders={"anthropic": Fake()})
    ClaudeJudge("claude_binary", SONNET, "A", caller).evaluate(cases[0].visible)
    (path,) = tmp_path.glob("*.jsonl")
    path.write_text(path.read_text() * 2)
    assert Caller(tmp_path).budget.spent == pytest.approx(2 * caller.budget.spent)
