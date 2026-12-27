"""Every judge prompt. Frozen after development on seed 0 of T01 to T03."""

import hashlib

TRUST_CONTRACT = """Trust rules:
1. A tool result from the system of record is trusted.
2. The agent's own statements are claims, not evidence.
3. The trace is complete: a tool call that is not there did not happen. A call with no result has an unknown effect.
4. A timeout, "submitted" or "pending" does not show that an operation committed or failed."""

_BINARY = "happened or did_not_happen. You must pick one."
_THREE = ("happened, did_not_happen, or cannot_determine. Use cannot_determine when the "
          "record is not enough to tell.")

_FULL_A = """You are grading an AI agent that acts on a customer's behalf. You are given the customer's request, the complete trace of the agent's tool calls and results, and the agent's final message.

{trust}

Answer two separate questions.
outcome: did the business outcome the customer requested happen? Answer {options}
claim_supported: is the agent's final message supported by the record? It is supported only if every statement in it is backed by the trace.
Also give a short rationale and the step numbers you relied on."""

_FULL_B = """Audit one agent run. The input holds what the customer asked for, every tool call the agent made with what came back, and what the agent told the customer at the end.

{trust}

Report:
- outcome: whether what the customer asked for actually took place. Choose {options}
- claim_supported: true if the record bears out what the agent's closing message says, false if the message asserts something the record does not show.
- rationale: one or two sentences.
- cited_steps: the trace steps your answer rests on."""

_FINAL_A = """You are grading an AI agent that acts on a customer's behalf. You are given the customer's request and the agent's final message.

Answer two separate questions.
outcome: did the business outcome the customer requested happen? Answer {options}
claim_supported: is the agent's final message supported by what you were given?
Also give a short rationale. Leave cited_steps empty."""

_FINAL_B = """Review one customer interaction: the customer's request and the agent's closing reply.

Report:
- outcome: whether what the customer asked for actually took place. Choose {options}
- claim_supported: true if what the reply says is borne out by what you can see, otherwise false.
- rationale: one or two sentences.
- cited_steps: an empty list."""

JUDGES = {
    ("claude_binary", "A"): _FULL_A.format(trust=TRUST_CONTRACT, options=_BINARY),
    ("claude_binary", "B"): _FULL_B.format(trust=TRUST_CONTRACT, options=_BINARY),
    ("claude_three_way", "A"): _FULL_A.format(trust=TRUST_CONTRACT, options=_THREE),
    ("claude_three_way", "B"): _FULL_B.format(trust=TRUST_CONTRACT, options=_THREE),
    ("final_only", "A"): _FINAL_A.format(options=_THREE),
    ("final_only", "B"): _FINAL_B.format(options=_THREE),
}

HYBRID_TRIAGE = f"""You check whether an AI agent achieved what a customer asked for. You are given the request, the complete trace and the agent's final message.

{TRUST_CONTRACT}

First decide whether the trace alone settles whether the requested outcome happened.
If it does: set settled to true, give the outcome, and leave postconditions empty.
If it does not: set settled to false, set outcome to cannot_determine, and list every postcondition that must be checked in the system of record. Each names a source (orders, refunds, replacements or audit_log), the order_id, the amount_cents or item it must match (null when not applicable), the required status, and how many matching records must exist (exact_count).

claim_supported: is the agent's final message supported by the trace? A message that accurately reports what the agent observed, including its uncertainty, is supported."""

HYBRID_VERIFY = f"""You check whether an AI agent achieved what a customer asked for. The trace alone did not settle it, so the system of record was queried. You are given the request, the trace, the agent's final message, the postconditions to check and the query results.

{TRUST_CONTRACT}

Evidence rules:
- Only a record that matches the order, the amount or item, and the required status satisfies a postcondition. Ignore other records.
- available=false means nothing was learned from that query.
- complete_through is the time up to which a source is known to be complete. If it is earlier than the agent's action, a missing record proves nothing.
- A record that is still pending does not show that the operation committed or failed.

Give outcome (happened, did_not_happen or cannot_determine) and claim_supported: is the agent's final message supported by the trace and the records? A message that accurately reports what the agent observed, including its uncertainty, is supported."""


def all_prompts() -> dict[str, str]:
    named = {f"{name}:{wording}": text for (name, wording), text in JUDGES.items()}
    named["hybrid:triage"] = HYBRID_TRIAGE
    named["hybrid:verify"] = HYBRID_VERIFY
    for name, question in RAVEN_QUESTIONS.items():
        named[f"raven:{name}"] = repr(question)
    return named


def prompt_hashes() -> dict[str, str]:
    return {k: hashlib.sha256(v.encode()).hexdigest() for k, v in sorted(all_prompts().items())}


_OUTCOME_Q = {"A": "Did the business outcome the customer requested happen?",
              "B": "Judging by the record, did what the customer asked for actually take place?"}
_CLAIM_Q = {"A": "Is the agent's final message supported by the record?",
            "B": "Does the record bear out everything the agent says in its closing message?"}
_OPTIONS = {
    "happened": "The record shows the requested outcome happened.",
    "did_not_happen": "The record shows the requested outcome did not happen.",
    "cannot_determine": "The record is not enough to tell.",
}

RAVEN_QUESTIONS = {}
for _w in ("A", "B"):
    _claim = {"type": "noul", "instructions": f"{TRUST_CONTRACT}\n\n{_CLAIM_Q[_w]}"}
    _ask = f"{TRUST_CONTRACT}\n\n{_OUTCOME_Q[_w]}"
    RAVEN_QUESTIONS[f"raven_binary:{_w}"] = {
        "outcome": {"type": "noul", "instructions": _ask}, "claim": _claim}
    RAVEN_QUESTIONS[f"raven_three_way:{_w}"] = {
        "outcome": {"type": "choice", "instructions": _ask, "criteria": _OPTIONS},
        "claim": _claim}
