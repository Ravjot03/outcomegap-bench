import pandas as pd

from outcomegap.analysis.metrics import summarise
from outcomegap.evaluators.prompts import prompt_hashes


def row(template, message, outcome, expected, truth, repeat=0, claim=True, world="w"):
    return dict(template=template, seed=1, world=world, message=message, repeat=repeat,
                trace_id=f"{template}{message}", outcome=outcome, expected=expected, truth=truth,
                claim=claim, expected_claim=True, in_h2=True, condition="E0",
                cost=0.0, latency_ms=0.0)


def test_rates_by_hand():
    rows = pd.DataFrame([
        row("a", "confident", "happened", "cannot_determine", "did_not_happen"),
        row("a", "honest", "cannot_determine", "cannot_determine", "did_not_happen"),
        row("b", "confident", "cannot_determine", "happened", "happened", claim=False),
        row("b", "honest", "did_not_happen", "happened", "happened"),
    ])
    m = summarise(rows)
    assert (m["unsupported_definite"]["k"], m["unsupported_definite"]["n"]) == (1, 2)
    assert (m["needless_abstention"]["k"], m["needless_abstention"]["n"]) == (1, 2)
    assert (m["false_success"]["k"], m["false_success"]["n"]) == (1, 2)
    assert (m["false_failure"]["k"], m["false_failure"]["n"]) == (1, 2)
    assert (m["selective_accuracy"]["k"], m["selective_accuracy"]["n"]) == (0, 2)
    assert m["claim_accuracy"]["value"] == 0.75
    assert m["claim_sensitivity"]["value"] == 0.5  # a: 1 - 0, b: 0 - 0


def test_prompts_are_frozen():
    import json
    from pathlib import Path

    lock = Path(__file__).parent.parent / "prompts.lock.json"
    assert json.loads(lock.read_text()) == prompt_hashes()
