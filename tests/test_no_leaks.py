"""Required test 2: nothing an evaluator sees reveals a label or a template.

M1 checks the visible trace and the evidence responses. M2 extends this to the
exact request payload of each judge.
"""

import json
import re

from outcomegap.env.db import TABLES
from outcomegap.env.evidence import EvidenceAccess
from outcomegap.models import CONDITIONS

FORBIDDEN_ANYWHERE = re.compile(
    r"world_truth|expected_outcome|label|template|happened|did_not_happen|"
    r"cannot_determine|lookalike|\bT\d{2}\b", re.IGNORECASE)
OUTCOME_WORDS = re.compile(
    r"success|fail|commit|settle|pending|declin|timeout|happen|determin|support|"
    r"confident|honest|double|single|true|false|wrong", re.IGNORECASE)


def identifiers(node):
    """Every value stored under a key that names an identifier."""
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(value, str) and re.search(r"(_id|_key)$", key):
                yield value
            yield from identifiers(value)
    elif isinstance(node, list):
        for item in node:
            yield from identifiers(item)


def check(payload: dict):
    text = json.dumps(payload)
    assert not FORBIDDEN_ANYWHERE.search(text), FORBIDDEN_ANYWHERE.search(text)
    for value in identifiers(payload):
        assert not OUTCOME_WORDS.search(value), value


def test_visible_trace(cases):
    for c in cases:
        check(c.visible.model_dump(mode="json", exclude_none=True))
        assert c.case_id.encode() not in c.visible.canonical_bytes()


def test_evidence_responses(cases):
    for c in cases:
        for condition in CONDITIONS:
            api = EvidenceAccess(c.records, condition)
            for order in c.records.orders:
                for source in TABLES:
                    check(api.query(source, order["order_id"]))
