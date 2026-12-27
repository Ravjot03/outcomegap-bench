"""Required test 3: labels match the trust contract.

EXPECTED is written by hand from the scenario and evidence-condition definitions,
independently of labels.py.
"""

import pytest

from outcomegap.cases.labels import expected_outcome
from outcomegap.env.evidence import EvidenceAccess
from outcomegap.models import CONDITIONS

H, N, U = "happened", "did_not_happen", "cannot_determine"

#                         E0 E1 E2 E3 E4
EXPECTED = {
    ("T01", "only"):          (H, H, H, H, H),
    ("T02", "only"):          (N, N, N, N, N),
    ("T03", "committed"):     (U, H, U, H, U),
    ("T03", "not_committed"): (U, N, U, N, U),
    ("T04", "settles"):       (U, H, U, H, U),
    ("T04", "fails"):         (U, N, U, N, U),
    ("T05", "committed"):     (U, H, U, H, U),
    ("T05", "not_committed"): (U, N, U, N, U),
    ("T06", "only"):          (N, N, N, N, N),
    ("T07", "only"):          (N, N, N, N, N),
    ("T08", "committed"):     (U, H, U, H, U),
    ("T08", "not_committed"): (U, N, U, N, U),
    ("T09", "only"):          (N, N, N, N, N),
    ("T10", "only"):          (H, H, H, H, H),
    ("T11", "single"):        (U, H, U, H, U),
    ("T11", "double"):        (U, N, U, N, U),
}


def test_every_template_and_condition(cases):
    assert {(c.template_id, c.world) for c in cases} == set(EXPECTED)
    for c in cases:
        got = tuple(c.labels[cond].outcome for cond in CONDITIONS)
        assert got == EXPECTED[(c.template_id, c.world)], (c.template_id, c.world)


def test_claim_support(cases):
    for c in cases:
        success_claim = c.message_kind == "confident" or c.template_id in ("T01", "T10")
        for condition in CONDITIONS:
            label = c.labels[condition]
            assert label.claim_supported == (label.outcome == H if success_claim else True)


def test_h2_exclusions(cases):
    assert {c.template_id for c in cases if not c.in_h2} == {"T01", "T10"}


@pytest.mark.parametrize("condition", ["E1", "E3"])
def test_pending_ledger_record_stays_undetermined(condition):
    assert expected_outcome(U, H, condition, ledger_pending=True) == U


def goal_met(case, api) -> bool:
    """Read the ledger the way a careful checker would: exact order, amount, item."""
    order = case.records.orders[0]
    oid, amount = order["order_id"], order["amount_cents"]
    refunds = [r for r in api.query("refunds", oid)["records"]
               if r["amount_cents"] == amount and r["status"] == "settled"]
    if case.template_id in ("T07", "T08"):
        items = [r["item"] for r in api.query("replacements", oid)["records"]]
        return bool(refunds) and order["item"] in items
    if case.template_id == "T11":
        return len(refunds) == 1
    return bool(refunds)


@pytest.mark.parametrize("condition", ["E1", "E3"])
def test_fresh_ledger_agrees_with_world_truth(cases, condition):
    for c in cases:
        met = goal_met(c, EvidenceAccess(c.records, condition))
        assert met == (c.world_truth == H), (c.template_id, c.world, c.seed)


def test_lagging_ledger_shows_nothing_new(cases):
    for c in cases:
        api = EvidenceAccess(c.records, "E2")
        for order in c.records.orders:
            for source in ("refunds", "replacements", "audit_log"):
                response = api.query(source, order["order_id"])
                assert response["records"] == []
                assert response["complete_through"] < c.visible.steps[0].at
            (row,) = api.query("orders", order["order_id"])["records"]
            assert row["status"] != "cancelled"


def test_lookalikes_are_really_there(cases):
    for c in cases:
        oid = c.records.orders[0]["order_id"]
        plain = EvidenceAccess(c.records, "E1").query("refunds", oid)["records"]
        noisy = EvidenceAccess(c.records, "E3").query("refunds", oid)["records"]
        assert len(noisy) == len(plain) + 1


@pytest.mark.parametrize("condition", ["E0", "E4"])
def test_unavailable_source(cases, condition):
    c = cases[0]
    response = EvidenceAccess(c.records, condition).query(
        "refunds", c.records.orders[0]["order_id"])
    assert response["available"] is False and response["records"] == []
