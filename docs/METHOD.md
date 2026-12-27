# Method

## Cases
11 YAML templates (`outcomegap/cases/templates/`), 5 seeds, 2 final messages and 1 or 2
hidden worlds give 160 cases and 110 unique traces. The trace builder never receives the
hidden world, so paired worlds are byte-identical by construction (and tested).

## Labels
Follow the trust contract in the README. Choices beyond those four rules:

- **Claim support.** A success claim is supported only if the available evidence shows the
  outcome happened. A hedged message reports what the agent observed and stays supported,
  even if a later ledger settles the outcome. T01 and T10 have two success paraphrases.
- **E2 (lagging).** Each source is complete only to one minute before the run, so nothing
  the agent did appears. E2 labels therefore equal E4 labels; the response differs.
- **E3 (look-alikes).** A wrong-amount (or wrong-item) record on the right order, plus a
  record on a near order ID. An exact order-ID query never returns the near-ID one.

## Judges
Models and settings are in `outcomegap/config.py`: structured outputs, effort `medium`,
no sampling parameters, no refusal fallbacks (a fallback would answer under the tested
model's name). A response that does not end with `end_turn` is counted as "no verdict".

- Full-trace judges get the trust rules. `final_only` gets the request and final message
  only, with three outcome options.
- Each judge has two wordings (A, B); Opus runs A only. `hybrid` has one wording: it is a
  reference implementation, not a subject of the prompt comparison.
- `hybrid` asks the model whether the trace settles the question. If not, code queries the
  postconditions the model listed, and the model reads the records. If every source is
  unavailable it answers `cannot_determine` without a second call.
- `raven-1`: trace sent as OpenAI Chat Completions messages, trust rules in each question's
  instructions, `noul` threshold 0.5 fixed before the run.

## Protocol
Prompts were written and checked on seed 0 of T01, T02 and T03, then frozen unchanged
(`prompts.lock.json`; a test and the runner enforce it). Seeds 1 to 4 are the main set.
Three repeats per judge per unique trace; a trace-only verdict is joined to both worlds.

One change was made after the seed 0 pilot and before the main run: final messages for
seeds 1 and 3 began in lower case after a full stop, and were capitalised. This changed no
label, prompt or seed 0 text.

## Metrics
Unsupported definite, needless abstention, false success and failure, coverage, selective
accuracy, claim sensitivity, claim accuracy, consistency, cost and latency. Counts are over verdicts (cases x repeats). Claim sensitivity pairs
confident and honest messages on template, seed and repeat, without T01 and T10. Intervals
are 95% percentile bootstrap, resampling the 11 templates, 2000 draws.

## Real-agent traces
`outcomegap/cases/real_agent.py`. Claude gets four tools and a neutral system prompt; the
store injects one fault per scenario. The trace label is computed from the finished trace
by the trust contract. The goal is "the customer got what they asked for": a double refund
is not counted against it. Messages are the agent's own, so claim support is not scored.
Added after the main study, with the frozen prompts.

## Reproducing
Every request and raw response is in `results/raw/`. `make report` replays the evaluators
against that cache with no network and no key.
