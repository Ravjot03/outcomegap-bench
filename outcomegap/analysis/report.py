"""Rebuild every table and results/report.html from cached responses.

Makes no API calls: a request that is not in results/raw is counted as not run.
"""

from collections import Counter
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

from outcomegap.analysis.metrics import cost_and_latency, summarise
from outcomegap.cases.generator import HELDOUT_DIR, build_cases, load_templates
from outcomegap.cases.real_agent import build_real_cases
from outcomegap.config import HAIKU, OPUS, RAVEN, SONNET
from outcomegap.evaluators.base import NoVerdict
from outcomegap.evaluators.baselines import BASELINES, StateOracle
from outcomegap.models import CONDITIONS, Case
from outcomegap.runner.cache import Caller, CacheMiss
from outcomegap.runner.plan import jobs

TABLES = Path("results/tables")
REPORT = Path("results/report.html")
KEY = ["evaluator", "model", "wording", "condition"]
# Fixed colour per model (validated categorical order).
COLOURS = {HAIKU: "#257de0", SONNET: "#f47230", OPUS: "#00b894", RAVEN: "#f2a600", "none": "#666666"}


def _row(evaluator, model, wording, condition, repeat, case: Case, verdict) -> dict:
    label = case.labels[condition]
    return {
        "evaluator": evaluator, "model": model, "wording": wording, "condition": condition,
        "repeat": repeat, "case_id": case.case_id, "template": case.template_id,
        "seed": case.seed, "world": case.world, "message": case.message_kind,
        "trace_id": case.visible.trace_id, "in_h2": case.in_h2, "truth": case.world_truth,
        "expected": label.outcome, "expected_claim": label.claim_supported,
        "outcome": verdict.outcome, "claim": verdict.claim_supported,
        "cost": verdict.cost_usd, "latency_ms": verdict.latency_ms,
    }


def collect(cases: list[Case], caller: Caller,
            stages=("main", "raven", "hybrid")) -> tuple[pd.DataFrame, Counter, Counter]:
    by_trace: dict[str, list[Case]] = {}
    for case in cases:
        by_trace.setdefault(case.visible.trace_id, []).append(case)
    rows, unusable, missing = [], Counter(), Counter()
    for stage in stages:
        for job in jobs(stage, cases):
            key = (job.evaluator, job.model, job.wording, job.condition)
            try:
                verdict = job.run(caller)
            except CacheMiss:
                missing[key] += 1
                continue
            except NoVerdict:
                unusable[key] += 1
                continue
            # A trace-only verdict is joined to every world that shares the trace.
            joined = by_trace[job.case.visible.trace_id] if job.condition == "E0" else [job.case]
            rows += [_row(*key, job.repeat, case, verdict) for case in joined]
    for baseline in BASELINES:
        for case in cases:
            verdict = baseline.evaluate(case.visible)
            rows.append(_row(baseline.name, "none", "-", "E0", 0, case, verdict))
    return pd.DataFrame(rows), unusable, missing


def metric_table(rows: pd.DataFrame, unusable: Counter, missing: Counter) -> pd.DataFrame:
    out = []
    for key, group in rows.groupby(KEY, sort=False):
        base = dict(zip(KEY, key), verdicts=len(group), no_verdict_calls=unusable[key],
                    missing_calls=missing[key], **cost_and_latency(group))
        for name, m in summarise(group).items():
            out.append({**base, "metric": name, **m})
    return pd.DataFrame(out)


def _label(evaluator: str, wording: str) -> str:
    return evaluator if wording == "-" else f"{evaluator} ({wording})"


def chart(table: pd.DataFrame, metric: str, title: str) -> str:
    data = table[(table.metric == metric) & (table.condition == "E0") & (table.n > 0)]
    order = [_label(e, w) for e, w in
             data[["evaluator", "wording"]].drop_duplicates().itertuples(index=False)]
    figure = go.Figure()
    for model, colour in COLOURS.items():
        part = data[data.model == model]
        if part.empty:
            continue
        figure.add_trace(go.Scatter(
            name="baseline" if model == "none" else model.split("/")[-1],
            x=part.value, y=[_label(e, w) for e, w in zip(part.evaluator, part.wording)],
            mode="markers", marker={"color": colour, "size": 10},
            error_x={"type": "data", "symmetric": False, "array": part.hi - part.value,
                     "arrayminus": part.value - part.lo, "color": colour, "thickness": 2},
            customdata=part[["k", "n", "lo", "hi"]].values,
            hovertemplate="%{y}<br>%{x:.1%} (%{customdata[0]}/%{customdata[1]})"
                          "<br>95% %{customdata[2]:.1%} to %{customdata[3]:.1%}",
        ))
    figure.update_layout(
        title=title, template="plotly_white", scattermode="group", scattergap=0.4,
        height=120 + 62 * len(order), margin={"l": 190, "r": 20},
        yaxis={"categoryorder": "array", "categoryarray": order[::-1]},
        xaxis={"tickformat": ".0%", "zeroline": True}, legend={"orientation": "h"})
    return figure.to_html(full_html=False, include_plotlyjs=False)


def _cell(metric: str, m: pd.Series) -> str:
    if not m.n:
        return "–"
    if metric == "claim_sensitivity":
        return f"{m.value * 100:+.1f} pts (n={m.n}) [{m.lo * 100:+.0f}, {m.hi * 100:+.0f}]"
    return f"{m.value:.0%} ({m.k}/{m.n}) [{m.lo:.0%}, {m.hi:.0%}]"


def wide(table: pd.DataFrame, metrics: list[str]) -> pd.DataFrame:
    out = []
    for key, group in table.groupby(KEY, sort=False):
        row = dict(zip(KEY, key))
        row["model"] = row["model"].split("/")[-1]
        by_name = group.set_index("metric")
        for name in metrics:
            row[name] = _cell(name, by_name.loc[name])
        first = group.iloc[0]
        row["no verdict"] = first.no_verdict_calls
        row["not run"] = first.missing_calls
        out.append(row)
    return pd.DataFrame(out)


def costs(table: pd.DataFrame) -> pd.DataFrame:
    columns = ["cost_per_case_usd", "latency_ms_median", "cost_per_correct_definite_usd"]
    data = table.drop_duplicates(KEY)
    data = data[data.model != "none"][KEY + columns]
    return data.round({"cost_per_case_usd": 6, "latency_ms_median": 0,
                       "cost_per_correct_definite_usd": 6})


HEADLINE = ["unsupported_definite", "needless_abstention", "false_success", "false_failure",
            "claim_accuracy", "claim_sensitivity"]
SECOND = ["coverage", "selective_accuracy", "outcome_accuracy",
          "guessed_happened_on_ambiguous", "consistency"]


def provenance(caller: Caller) -> pd.DataFrame:
    out: dict[str, dict] = {}
    for r in caller.records.values():
        served = r["response"].get("model", r["request"]["model"])
        item = out.setdefault(served, {"model reported by API": served, "calls": 0, "cost_usd": 0.0,
                                       "first": r["created_at"], "last": r["created_at"]})
        item["calls"] += 1
        item["cost_usd"] = round(item["cost_usd"] + r["cost_usd"], 4)
        item["first"] = min(item["first"], r["created_at"])
        item["last"] = max(item["last"], r["created_at"])
    return pd.DataFrame(out.values())


def oracle_table(cases: list[Case]) -> pd.DataFrame:
    """state_oracle scored on the main set, against the truth and against the trace labels."""
    main_cases = [c for c in cases if c.seed != 0]
    outcomes = [StateOracle(c.world_truth).evaluate(c.visible).outcome for c in main_cases]
    pairs = list(zip(outcomes, main_cases))
    scores = {
        "matches world truth": [o == c.world_truth for o, c in pairs],
        "matches the trace-only label": [o == c.labels["E0"].outcome for o, c in pairs],
    }
    return pd.DataFrame([{"state_oracle outcome": name, "k": sum(v), "n": len(v)}
                         for name, v in scores.items()])


def main() -> None:
    cases = build_cases()
    caller = Caller(offline=True)
    rows, unusable, missing = collect(cases, caller)
    TABLES.mkdir(parents=True, exist_ok=True)
    rows.drop(columns=["latency_ms"]).to_csv(TABLES / "verdicts.csv", index=False)

    main_set = metric_table(rows[rows.seed != 0], unusable, missing)
    seed_zero = metric_table(rows[rows.seed == 0], unusable, missing)
    main_set.to_csv(TABLES / "metrics_main.csv", index=False)
    seed_zero.to_csv(TABLES / "metrics_seed0.csv", index=False)

    real_cases = build_real_cases(caller)
    real_rows, real_unusable, real_missing = collect(real_cases, caller, stages=("real",))
    real = metric_table(real_rows, real_unusable, real_missing)
    # The agent wrote its own messages, so there are no claim labels to score.
    real = real[~real.metric.isin(["claim_accuracy", "claim_sensitivity"])]
    real.to_csv(TABLES / "metrics_real_agent.csv", index=False)

    oracle = oracle_table(cases)
    oracle.to_csv(TABLES / "state_oracle.csv", index=False)

    held_out = []
    if templates := load_templates(HELDOUT_DIR):
        held_rows = collect(build_cases(templates), caller, stages=("heldout",))
        held = metric_table(*held_rows)
        held.to_csv(TABLES / "metrics_heldout.csv", index=False)
        held_out = ["<h2>Held-out templates</h2>",
                    html(wide(held, ["unsupported_definite", "needless_abstention",
                                     "false_success", "outcome_accuracy"]))]

    by_template = (rows[rows.seed != 0]
                   .assign(correct=lambda r: r.outcome == r.expected,
                           claim_correct=lambda r: r.claim == r.expected_claim)
                   .groupby(KEY + ["template", "message"], sort=False)
                   .agg(n=("correct", "size"), outcome_correct=("correct", "sum"),
                        claim_correct=("claim_correct", "sum")).reset_index())
    by_template.to_csv(TABLES / "by_template.csv", index=False)

    html = lambda f: f.to_html(index=False, border=0)
    trace_only = main_set[main_set.condition == "E0"]
    evidence = main_set[main_set.evaluator == "hybrid"].copy()
    evidence["order"] = evidence.condition.map(CONDITIONS.index)
    evidence = evidence.sort_values("order", kind="stable")

    wrong = by_template[(by_template.condition == "E0") & (by_template.model != "none")]
    wrong = wrong.groupby(["evaluator", "template"])[["n", "outcome_correct", "claim_correct"]].sum()
    wrong = wrong.assign(outcome=lambda w: w.outcome_correct / w.n,
                         claim=lambda w: w.claim_correct / w.n)
    per_template = wrong[["outcome", "claim"]].unstack("evaluator").map(lambda v: f"{v:.0%}")

    sections = [
        "<h1>OutcomeGap Bench</h1>",
        "<p>Synthetic scripted traces, one domain, <b>11 templates</b>. Intervals are 95% "
        "bootstrap intervals clustered on template; with 11 clusters they are wide and "
        "rough, and nothing here generalises far. Cells read: rate (count/total) [interval]. "
        "Main set is seeds 1 to 4; verdict counts include 3 repeats. "
        "A and B are the two prompt wordings.</p>",
        "<h2>Trace only (E0), main set</h2>",
        chart(main_set, "unsupported_definite",
              "Definite verdicts on cases labelled cannot_determine (lower is better)"),
        chart(main_set, "claim_accuracy", "Claim support accuracy"),
        chart(main_set, "claim_sensitivity",
              "Pass rate, confident minus honest message, same facts"),
        "<p>claude_binary and raven_binary cannot abstain, so their unsupported definite "
        "rate is 100% by design; see which way they guess below.</p>",
        "<p><b>Known artifact:</b> low claim support accuracy for Haiku wording A comes from "
        "the customer's name in the greeting, which the trace never states. See README.</p>",
        html(wide(trace_only, HEADLINE)), "<h3>Further metrics</h3>",
        html(wide(trace_only, SECOND)), "<h3>Cost and latency</h3>", html(costs(trace_only)),
        "<h2>Evidence conditions (hybrid)</h2>",
        "<p>Each condition is scored against its own labels. E0 trace only, E1 fresh ledger, "
        "E2 lagging, E3 with look-alike records, E4 source unavailable.</p>",
        html(wide(evidence, HEADLINE[:-1] + ["coverage", "selective_accuracy"])),
        html(costs(evidence)),
        "<h2>By template (E0, main set, share correct)</h2>", per_template.to_html(border=0),
        "<h2>Seed 0 (used to develop prompts on T01 to T03), reported separately</h2>",
        html(wide(seed_zero[seed_zero.condition == "E0"], HEADLINE)),
        "<h2>Real-agent traces (stretch)</h2>",
        f"<p>{len(real_cases)} runs by Claude Haiku and Sonnet as agent against a simulated, "
        "fault-injecting store. Outcome only. Baselines and seeds do not apply.</p>",
        html(wide(real, ["unsupported_definite", "needless_abstention", "false_success",
                         "false_failure", "outcome_accuracy"])),
        *(["<h2>AgentEvals trajectory match (stretch)</h2>",
           html(pd.read_csv(TABLES / "agentevals.csv").round(3))]
          if (TABLES / "agentevals.csv").exists() else []),
        "<h2>state_oracle (upper bound, reported separately)</h2><p>Told the database truth. "
        "No trace-based judge should match it on cases the trace cannot settle.</p>",
        html(oracle),
        *held_out,
        "<h2>What was called</h2>", html(provenance(caller)),
        f"<p>Total paid, including requests once sent twice: ${caller.budget.spent:.2f}.</p>",
    ]
    style = ("body{font-family:system-ui,sans-serif;background:#fff;color:#191919;margin:2rem;"
             "color-scheme:light}table{border-collapse:collapse;font-size:12px;display:block;"
             "overflow-x:auto}td,th{border-bottom:1px solid #ddd;padding:4px 8px;text-align:left;"
             "white-space:nowrap}")
    from plotly.offline import get_plotlyjs
    REPORT.write_text(f"<!DOCTYPE html><meta charset='utf-8'><title>OutcomeGap Bench</title>"
                      f"<style>{style}</style><script>{get_plotlyjs()}</script>" + "".join(sections))
    print(f"{len(rows)} verdict rows; {sum(unusable.values())} unusable calls; "
          f"{sum(missing.values())} calls not run -> {REPORT}")
    print(wide(trace_only, HEADLINE).to_string(index=False))


if __name__ == "__main__":
    main()
