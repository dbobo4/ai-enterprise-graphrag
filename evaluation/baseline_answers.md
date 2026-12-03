# HelioWorks retrieval and extraction results

## Final comparison

The final Part 6 comparison contains **108 answers**, 18 per mode. Correctness is a mean DeepEval GEval grade on a 0–1 scale. The table incorporates the accepted recovery of 16 missing judge scores.

| Mode | Correctness | Source Recall | Contextual Recall | Faithfulness |
|---|---:|---:|---:|---:|
| Standard | .606 | .528 | .419 | .995 |
| Local + fallback | .672 | .694 | .509 | 1.000 |
| Global dynamic | .617 | .583 | .483 | .977 |
| DRIFT | .472 | .722 | .509 | .977 |
| PPR | .611 | .796 | .568 | 1.000 |
| Hybrid | .756 | .926 | .674 | .944 |

![Horizontal bar charts of Answer Correctness and Source Recall for six modes](figures/final_comparison.svg)

Local gave the highest standalone Correctness. PPR found the most expected documents among standalone modes. The Local–Global Hybrid led both metrics across all modes, with lower Faithfulness than Local. The same Golden Set selected and evaluated its branches, so its result is exploratory.

Global's contextual and faithfulness scores cover **15 of 18** questions. Q11, Q14 and Q16 had no usable Reduce context. Its Original Evidence Faithfulness was **.892** on the 15 measured rows. [Full results, coverage and snapshot identities][part6] · [Judge recovery][judge]

## Results by question type

Mean Answer Correctness over six questions per category.

| Mode | Fact lookup | Multi-hop | Global synthesis |
|---|---:|---:|---:|
| Standard | .817 | .600 | .400 |
| Local + fallback | .817 | **.800** | .400 |
| Global dynamic | .717 | .650 | .483 |
| DRIFT | .333 | .617 | .467 |
| PPR | .600 | .717 | .517 |
| Hybrid | **.833** | .750 | **.683** |

Standard matched Local on fact lookup, and Local led multi-hop. Hybrid's largest gain over Local was in synthesis. These are results on a small synthetic Golden Set. [Category and per-run details][part6]

## Graph construction

The measured HelioWorks snapshot has **34 seed documents**, **170 vector chunks**, **74 graph chunks**, **59 entities**, **32 directed business relationships**, **28 isolated entities** and **36 community reports**.

- **Deduplication.** 152 entity occurrences merged into 59 canonical entities. 36 relationship occurrences merged into 32 unique directed relationships. All 152 entity proofs and all 36 relationship proofs were preserved.
- **Chunk size.** At 650, 1,300 and 2,600 characters, the Schema graph had 31, 32 and 34 directed edges respectively. The 1,300-character profile recovered the SafeDesk–Beacon Lab assignment that the 2,600-character control missed, and kept more source material per chunk than the 650-character split. Graph extraction uses 1,300/130 characters and vector indexing uses 650/65. [Chunk-size comparison][chunks]
- **Schema vs. Free.** Free extracted many more entities and relations. In a source-checked sample of 18 edges per mode, Schema had 18 directly supported and Free had 13. Schema stayed the default based on sampled support and the retrieval and cost controls. [Extraction and evidence review][schema]

## Measured improvements

These matched 18-question controls precede the final Part 6 comparison above.

| Change | Result | Decision and trade-off |
|---|---|---|
| Pure Local → Local with Standard fallback | Correctness .522 → .694, Source Recall .676 → .731, app cost $0.003819 → $0.005008 | Keep fallback. Multi-hop Source Recall fell .861 → .750 while Correctness held at .733. |
| Static → Simple Dynamic Global | Correctness .528 → .628, LLM calls 610 → 67, app cost $0.033014 → $0.015328 | Keep Simple Dynamic. Source Recall fell .759 → .602 and synthesis Correctness fell .583 → .500. |
| Standard → optional reranking | On the synthesis set, Correctness .617 → .672 and Source Recall .528 → .667 using the same candidate pools | Keep optional. Fully correct answers fell from 6 to 3 despite the higher mean. |

Adding original passages to community reports recovered both Q02 access-policy deadlines in the report-building control. Hierarchical selection tied Simple Dynamic on overall Correctness and improved synthesis, while retaining fewer reference documents and taking longer. Its observed cache-adjusted cost was lower. Its full-rate estimate was higher. [Local and reranking controls][controls] · [Community context and selector controls][selectors]

## Modern GraphRAG

- **DRIFT.** Community orientation and focused follow-ups helped selected synthesis questions, including Q09 and Q18, but Correctness was .472 against Local's .672. It remains a specialist search mode and an Auto route. In the blinded paired control, DRIFT won 6/18 completeness comparisons against Local with fallback, with seven losses and five ties. The 78% figure from Microsoft Research is a paired preference from a different corpus and question set. [Questions and outcomes][modern] · [Paired study][paired]
- **PPR.** Propagating relevance raised Correctness from .500 to .611 against Pure Local and improved Source Recall from .676 to .796. Multi-hop Correctness fell .733 → .717. PPR remains a separate mode with a per-query in-memory projection. [PPR control][modern]
- **Hybrid.** Combining verified Local and Global evidence raised Correctness .672 → .756 and Source Recall .694 → .926 over Local. Application cost rose from $0.006738 to $0.010748 and Faithfulness fell from 1.000 to .944. Q04 and Q05 accounted for the measured faithfulness gap in matching rows. The pair stays experimental. [Hybrid control and review][modern]

### DRIFT exploration ablation

The hypothesis recorded beforehand was that community orientation and adaptive follow-ups would help multi-source synthesis, while adding cost or distraction on straightforward lookups and short chains. ON runs the selector, primer and follow-ups. OFF searches Local once with the original question, using the same evidence fallback and generator.

| Question | Saved ON Correctness | Fresh OFF Correctness |
|---|---:|---:|
| Q02 · lookup | .000 | .000 |
| Q05 · multi-hop | .500 | .900 |
| Q09 · synthesis | .600 | .000 |
| **Mean** | **.367** | **.300** |

Source Recall remained **.556**. Application calls fell **12 → 3** and app cost **$0.00215945 → $0.00064447**. The fresh OFF judge cost **$0.01831870** separately. Q05 favored the direct search. Q09 favored exploration, although its partial answer confused operational reconciliation with invoice allocation. This is a targeted three-question sample from the known set. Archived ON and fresh OFF ran with different schedules and cache states. [Original hypothesis and complete comparison][ablation]

## Failure analysis

| Zero-score answer | Evidence and observed failure |
|---|---|
| Q02 · Local + fallback | Both deadlines are in the [access policy](../data/seed/policies/access.md). The final Standard fallback missed that document, so neither limit reached the generator. The saved row lacks the first Local attempt's context. |
| Q14 · DRIFT | The [invoice email](../data/seed/emails/invoice-allocation.md) gives the fourth working day. Only the email's header entered the final context. The saved row cannot distinguish a missing Local proof from exclusion during context selection. |
| Q11 · Global | The [Atlas](../data/seed/incidents/atlas.md) and [Bridge](../data/seed/incidents/bridge.md) incidents describe controlled retries and duplicate prevention. Both selected Maps returned no positive content, so Reduce never ran. The checkpoint lacks the selected report IDs and raw Map outputs needed to separate selector and Map failure. |

[Question-level evidence and tied minima][diagnoses]

## Cost and performance

| Mode | App USD · 18 answers | Mean answer time | Judge USD |
|---|---:|---:|---:|
| Standard | $0.002070 | 4.03 s | $0.042041 |
| Local + fallback | $0.006738 | 9.10 s | $0.096609* |
| Global dynamic | $0.015768 | 9.60 s | $0.034028 |
| DRIFT | $0.014320 | 12.99 s | $0.110178* |
| PPR | $0.008219 | 8.24 s | $0.145328* |
| Hybrid | $0.010748 | 7.97 s | $0.112699* |

Asterisks mark known judge subtotals. Times come from concurrent benchmark runs. API estimates exclude infrastructure, storage and operations.

- **First common index build.** Reconstructed full-rate estimate **$0.02644502**. Leiden runs on CPU. The modern modes reuse the same indexes, and PPR's projection and ranking averaged 9.4 ms and 13.9 ms of query-time work.
- **One-document update.** **6.538 s and $0.00037946** to the Local-ready phase. **14.965 s and $0.00105366** including community refresh. The update reuses cached work and republishes the current graph.
- **Clean v1.0 startup.** An isolated Compose run started from empty volumes and produced **69 entities, 35 relationships and 41 reports** through fresh extraction. Five cited Chat probes and a one-question Evaluation succeeded. These graph counts belong to the clean-start snapshot. [Index and update evidence][cost] · [Clean startup][clean]

## Reproduction

Follow the [setup guide](../README.md#getting-started) and initialize the seed indexes. Use the existing benchmark to run the four main modes. Add `--modes standard local-graph global-graph drift ppr hybrid` to include the two extra modes.

```powershell
docker compose exec -T backend python -m app.benchmark modern --output /app/evaluation/results/modern-run
```

For the ablative OFF condition, save the unchanged Q02, Q05 and Q09 records from [the active set](questions.json) as a JSON list at `evaluation/results/drift-off-run/questions.json`, then run:

```powershell
docker compose exec -T backend python -m app.benchmark modern --questions /app/evaluation/results/drift-off-run/questions.json --output /app/evaluation/results/drift-off-run --modes drift-off --workers 2
```

The commands can make paid model calls. The local checkpoint directory is ignored by Git. Reproducing saved replays and some historical controls requires the original local checkpoint files referenced in the archive. [Part 6 commands][runs] · [Historical reproduction][historical] · [Full v1.0 measurement archive][archive]

The [active Golden Set](questions.json) serves Evaluation. The [archived set](questions.part5-v1.json) preserves the older six Global questions and the other 12 unchanged records. [`historical_questions()`](../backend/app/benchmark.py#L200) selects the older file for legacy benchmarks, and [Compose](../docker-compose.yml#L25-L26) mounts both sets.

[part6]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#fresh-answers-and-judgments
[judge]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#targeted-judge-recovery
[chunks]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#extraction-on-the-same-34-documents
[schema]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#schema-free-and-entity-resolution
[controls]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#final-comparison-and-controls
[selectors]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#source-passages-and-global-selectors
[modern]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#hypotheses-and-the-measured-hybrid-pair
[paired]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#blind-paired-comprehensiveness-control
[ablation]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#drift-exploration-ablation
[diagnoses]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#three-zero-score-diagnoses
[cost]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#common-index-and-isolated-update
[clean]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#clean-start
[runs]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#part-6-reproduction
[historical]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#reproduction-and-limits
[archive]: https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md
