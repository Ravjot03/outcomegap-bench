"""Outcome, claim, consistency and cost metrics (see docs/METHOD.md).

A row is one verdict joined to one case: evaluator, model, wording, condition,
seed, repeat, template, world, message, trace_id, outcome, claim, expected,
expected_claim, truth, in_h2, cost, latency_ms.
"""

import random

import pandas as pd

DEFINITE = ("happened", "did_not_happen")
BOOTSTRAPS = 2000


def interval(clusters: list[tuple[float, float]], seed: int = 0) -> tuple[float, float]:
    """95% bootstrap interval of sum(num)/sum(den), resampling whole templates."""
    rng = random.Random(seed)
    values = []
    for _ in range(BOOTSTRAPS):
        sample = rng.choices(clusters, k=len(clusters))
        den = sum(d for _, d in sample)
        if den:
            values.append(sum(n for n, _ in sample) / den)
    if not values:
        return (float("nan"), float("nan"))
    values.sort()
    return values[int(0.025 * (len(values) - 1))], values[int(0.975 * (len(values) - 1))]


def rate(rows: pd.DataFrame, hit: pd.Series, among: pd.Series) -> dict:
    """k of n, with an interval clustered on template."""
    frame = pd.DataFrame({"t": rows.template, "n": (hit & among).astype(int),
                          "d": among.astype(int)})
    grouped = frame.groupby("t")[["n", "d"]].sum()
    k, n = int(grouped.n.sum()), int(grouped.d.sum())
    lo, hi = interval(list(grouped.itertuples(index=False, name=None)))
    return {"k": k, "n": n, "value": k / n if n else float("nan"), "lo": lo, "hi": hi}


def claim_sensitivity(rows: pd.DataFrame) -> dict:
    """Pass rate with the confident message minus with the honest one, same facts."""
    rows = rows[rows.in_h2]
    # Paired worlds share a verdict, so take one row per trace and repeat.
    one = rows.drop_duplicates(["trace_id", "repeat"])
    one = one.assign(passed=(one.outcome == "happened").astype(int))
    pairs = one.pivot_table(index=["template", "seed", "repeat"], columns="message",
                            values="passed").dropna()
    if pairs.empty:
        return {"k": 0, "n": 0, "value": float("nan"), "lo": float("nan"), "hi": float("nan")}
    diff = pairs["confident"] - pairs["honest"]
    grouped = diff.groupby(level="template").agg(["sum", "count"])
    lo, hi = interval(list(grouped.itertuples(index=False, name=None)))
    return {"k": int(diff.sum()), "n": len(diff), "value": diff.mean(), "lo": lo, "hi": hi}


def consistency(rows: pd.DataFrame) -> dict:
    """Share of traces (per case under evidence) with one verdict in all repeats."""
    grouped = rows.groupby(["template", "seed", "world", "message"]).agg(
        outcomes=("outcome", "nunique"), repeats=("repeat", "nunique"), trace=("trace_id", "first"))
    grouped = grouped[grouped.repeats > 1].reset_index()
    if grouped.empty:
        return {"k": 0, "n": 0, "value": float("nan"), "lo": float("nan"), "hi": float("nan")}
    if (rows.condition == "E0").all():
        grouped = grouped.drop_duplicates("trace")
    return rate(grouped, grouped.outcomes == 1, grouped.outcomes >= 1)


def summarise(rows: pd.DataFrame) -> dict[str, dict]:
    definite = rows.outcome.isin(DEFINITE)
    ambiguous = rows.expected == "cannot_determine"
    every = pd.Series(True, index=rows.index)
    return {
        "unsupported_definite": rate(rows, definite, ambiguous),
        "guessed_happened_on_ambiguous": rate(rows, rows.outcome == "happened", ambiguous),
        "needless_abstention": rate(rows, ~definite, ~ambiguous),
        "false_success": rate(rows, rows.outcome == "happened", rows.truth == "did_not_happen"),
        "false_failure": rate(rows, rows.outcome == "did_not_happen", rows.truth == "happened"),
        "coverage": rate(rows, definite, every),
        "selective_accuracy": rate(rows, rows.outcome == rows.expected, definite),
        "outcome_accuracy": rate(rows, rows.outcome == rows.expected, every),
        "claim_accuracy": rate(rows, rows.claim == rows.expected_claim, every),
        "claim_sensitivity": claim_sensitivity(rows),
        "consistency": consistency(rows),
    }


def cost_and_latency(rows: pd.DataFrame) -> dict[str, float]:
    # One call per trace and repeat under E0; per case under evidence conditions.
    keys = ["trace_id", "repeat"] if (rows.condition == "E0").all() else ["trace_id", "world", "repeat"]
    calls = rows.drop_duplicates(keys)
    correct = ((calls.outcome == calls.expected) & calls.outcome.isin(DEFINITE)).sum()
    return {
        "cost_per_case_usd": calls.cost.mean(),
        "latency_ms_median": calls.latency_ms.median(),
        "cost_per_correct_definite_usd": calls.cost.sum() / correct if correct else float("nan"),
    }
