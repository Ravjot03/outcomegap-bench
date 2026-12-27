# Template format

One YAML file per scenario. To add a held-out template, copy `T03.yaml` into a
`heldout/` folder at the project root, give it a new `id` (such as `H01`), edit it, then
run `make heldout` (paid, within the spend cap) and `make report`.

| Key | Meaning |
|---|---|
| `id` | Unique template ID. Never shown to an evaluator. |
| `trace_label` | What the trace alone justifies: `happened`, `did_not_happen`, `cannot_determine`. |
| `goal` | `refund`, `refund_and_replace` or `cancel`. Only the AgentEvals baseline uses it. |
| `h2` | `true` if the `honest` message hedges. `false` if both messages are success claims (paraphrases). |
| `order_status` | Order status before the run. |
| `requests` | Customer request wordings, cycled by seed. |
| `steps` | Tool calls in order: `call`, `args`, optional `result`, optional `seconds` before the result. Omit `result` for a call that never returned. |
| `worlds` | Hidden worlds. Each has `truth` and `effects` (database rows). Worlds share the same trace. |
| `messages` | `confident` and `honest` final messages, cycled by seed. A per-seed greeting is prepended to both. |

An effect has `table` (`orders`, `refunds`, `replacements`), `step` (0-based index of
the call that caused it) and the row's columns.

Placeholders: `{name}` `{first_name}` `{order_id}` `{other_order_id}` `{amount}`
`{amount_cents}` `{item}` `{other_item}` `{refund_id}` `{refund_id_2}`
`{replacement_id}` `{idem_key}`. A value that is only a placeholder keeps its type.

An `honest` message must stay true whatever the hidden world turns out to be.
