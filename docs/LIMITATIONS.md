# Limitations

- **Synthetic, scripted traces.** No live agent. Real traces are longer, noisier and more
  ambiguous in ways these are not.
- **One domain** (e-commerce refunds, replacements, cancellations).
- **11 templates.** Seeds vary names, amounts and wording, not structure. 160 cases are not
  160 independent observations, and the bootstrap intervals rest on 11 clusters.
- **Easy to read.** Traces are short and error messages are explicit (`timeout`,
  `pending`). Judges are told the trust rules and the labels follow those same rules, so
  high accuracy shows that a judge can apply stated rules to a short trace, not that it
  would know them unprompted.
- **Greeting artifact in claim support.** Final messages use the customer's name, which is
  nowhere in the trace. Haiku wording A (and occasionally Sonnet A) marks such messages
  unsupported. A later version should put the name in the order record.
- **Claude judges are at ceiling**, so these cases cannot separate the three Claude models
  on the outcome question.
- **Intervals collapse at 0% and 100%.** When every template agrees the bootstrap interval
  has zero width. That is not certainty about new templates.
- **Label author and prompt author are the same** (the trust rules and the labels share a
  source). Held-out templates written by someone else have not been run yet.
- **The real-agent set is small and tame** (36 runs, simulated store, one fault each), and
  its labels come from a rule written for these four tools. Only seed 0 runs were read by eye.
- **Model versions are the ones served on the run dates** (table in `results/report.html`).
- **raven-1 is in beta** and was run while free; results may not match a later version.
- **One hybrid design, one model.** E1 to E4 results describe this implementation on Sonnet.
