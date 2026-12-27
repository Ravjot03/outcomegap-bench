# Related work

Summaries are from each paper's arXiv abstract, read on 2026-12-26. None of their
numbers were reproduced here.

| Paper | What it reports | Relation to this benchmark |
|---|---|---|
| [arXiv 2606.09863](https://arxiv.org/abs/2606.09863), Advani, *From Confident Closing to Silent Failure* | Agents often claim success when the environment shows otherwise; LLM judges detect this poorly and appear to follow surface cues such as confident closing language. | Motivates H2. Here the facts are held fixed and only the closing message changes. |
| [arXiv 2612.15729](https://arxiv.org/abs/2612.15729), Qian et al., *Auditing Evidence Use in LLM Judges* | In a small pilot with explicit evidence rules, judges abstained needlessly and also asserted without sufficient evidence, depending on the model. | Closest in spirit. Motivates scoring needless abstention next to unsupported verdicts (H3). |
| [arXiv 2612.40487](https://arxiv.org/abs/2612.40487), Zhang, *Same Trace, Opposite Outcomes* | Audits agent successes by changing a tool response the agent never queried, giving worlds with identical recorded interaction and different verdicts. | Same underlying idea as the paired worlds here, applied to agent stopping decisions rather than to evaluators. |
| [arXiv 2604.18240](https://arxiv.org/abs/2604.18240), Shi et al., *AJ-Bench* | Judges that query the environment outperform judges that only read, across search, data and GUI tasks. | Motivates the hybrid evaluator and the evidence conditions (H4). |
