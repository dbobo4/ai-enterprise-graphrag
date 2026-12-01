# Enterprise GraphRAG – Final Project Report

## Corpus and knowledge graph

The 34 synthetic HelioWorks documents cover policies, suppliers, projects, incidents and handovers. Explicit deadlines support fact lookup. Repeated project, supplier and employee names support multi-hop joins, while incident and policy comparisons call for synthesis. The small synthetic corpus limits generalization. The Schema graph has 28 isolated entities out of 59, so traversal alone misses details in otherwise relevant documents.

The corpus yields 170 vector passages and 74 graph passages. Schema extraction verifies quotes against the source chunk. Deterministic normalization merges by entity type and name, then by directed endpoints and relationship kind. The measured graph merged 152 entity occurrences into 59 entities and 36 relationship occurrences into 32 directed facts, retaining all 152 and 36 proof occurrences. Neo4j fact edges resolve to original documents, chunks and quotes. Document structure and Leiden membership links carry structural information. Literal quotes establish provenance, while semantic support still requires review. [Deduplication measurements](baseline_answers.md#schema-free-and-entity-resolution) · [Architecture](rag_graphrag_architecture.md)

## Retrieval spectrum and final evaluation

Standard embeds the question and retrieves Qdrant text. Local starts from entity anchors, follows nearby edges and can fall back to Standard. Global selects Leiden reports and synthesizes their Map outputs. DRIFT uses reports to steer follow-up searches and answers from original passages. PPR propagates anchor scores across the shared graph. Hybrid merges verified Local and Global evidence before one generation. Indexing builds their common passages, facts, embeddings and reports. At query time Auto selects Standard, Local, Global or DRIFT.

The 18-question Golden Set and Part 6 snapshots are unchanged. Standard through DRIFT form the main comparison. Each row represents 18 saved answers, with the accepted judge recoveries applied. [Full results, snapshots and costs](baseline_answers.md#fresh-answers-and-judgments)

| Mode | Source Recall | Contextual Recall | Faithfulness | Correctness | Application USD |
|---|---:|---:|---:|---:|---:|
| Standard | .528 | .419 | .995 | .606 | .002070 |
| Local + fallback | .694 | .509 | 1.000 | .672 | .006738 |
| Global dynamic | .583 | .483 | .977 | .617 | .015768 |
| DRIFT | .722 | .509 | .977 | .472 | .014320 |
| PPR | .796 | .568 | 1.000 | .611 | .008219 |
| Hybrid | .926 | .674 | .944 | .756 | .010748 |

Local gains .066 Correctness and .166 Source Recall over Standard, at higher cost. Hybrid leads Correctness but gives up some Faithfulness. The same Golden Set selected and evaluated its two branches, so its result is exploratory. Correctness is a mean DeepEval GEval grade. Three Global answers lack usable Reduce context. Timing comes from a parallel benchmark, and four historical judge totals are partial. Seed-only Langfuse experiments and live traces were verified during Part 6.

## Diagnoses and measured improvements

Three tied zero-score cases illustrate different failures. **Local Q02:** Standard fallback retrieved four excerpts from three other documents and missed both access limits. **DRIFT Q14:** Local found the invoice email, but only its header reached generation. **Global Q11:** neither of two Maps produced a positive answer, so Reduce never ran. The saved row leaves open whether the selector missed a useful report. [Question-level evidence](baseline_answers.md#three-zero-score-diagnoses)

Two earlier matched controls each used all 18 questions. **Local fallback** addressed graph evidence gaps, raising Correctness .522 → .694 and Source Recall .676 → .731 while cost rose $0.003819 → $0.005008. Multi-hop Source Recall fell .861 → .750 while Correctness held at .733. **Simple dynamic Global** selected reports before Map, raising Correctness .528 → .628, cutting calls 610 → 67, cost $0.033014 → $0.015328 and average time 22.59 → 14.77 seconds. Source Recall fell .759 → .602 and synthesis Correctness fell .583 → .500. [Local control](baseline_answers.md#final-comparison-and-controls) · [Global control](baseline_answers.md#source-passages-and-global-selectors)

## Extra capability and ablation

**Hypothesis recorded before the measurement.** Community orientation and adaptive follow-ups may help most when an answer combines evidence from multiple sources. For a direct lookup or a short relationship chain, the extra steps may add cost and may steer retrieval away from the needed evidence.

DRIFT ON uses the existing report selector, primer and verified refinement for at most two rounds and four Local searches. OFF searches Local once with the original question. Both use a small Standard evidence search only when Local supplies no passage, then use the same generator, context budget and citation checks.

On the three selected questions, archived ON and fresh OFF tied on the lookup, OFF improved the short multi-hop chain, and ON answered part of the synthesis where OFF abstained. Mean Correctness was .367 ON and .300 OFF. Disabling exploration cut application calls from 12 to 3 and application cost from $0.00215945 to $0.00064447. OFF judging cost $0.01831870 separately. These answers illustrate the trade-off on a known three-question sample. [Question-by-question ablation](baseline_answers.md#drift-exploration-ablation)

The README workflow was reproduced on the same host in an isolated Compose project with empty volumes. Five cited Chat probes and a one-question DeepEval run succeeded after indexing. Fresh extraction produced 69 entities and 35 relationships, so this run has its own graph snapshot. [Clean-start evidence](baseline_answers.md#clean-start)

## Costs, limitations and priorities

A common index rebuild is estimated at **$0.02644502** at full API rates. Leiden runs on CPU. The isolated one-document update took **6.538 s and $0.00037946** through the Local-ready phase, and **14.965 s and $0.00105366** with reports refreshed. These phases were measured in the current pipeline. Indexing, per-query application usage and evaluation are separate costs. The estimates cover API usage. Infrastructure, storage and operations add separate costs. [Cost evidence](baseline_answers.md#common-index-and-isolated-update)

DRIFT helped selected synthesis questions, yet scored .472 overall against Local's .672. PPR improved aggregate correctness and Source Recall over Pure Local (.611 vs .500 and .796 vs .676), with slightly lower multi-hop correctness (.717 vs .733). Hierarchical Global tied simple selection in correctness and improved synthesis, while retrieving fewer reference documents and taking longer. Its observed cache-adjusted run was cheaper, while its full-rate estimate was higher. [Search controls](baseline_answers.md#hypotheses-and-the-measured-hybrid-pair) · [Global selectors](baseline_answers.md#source-passages-and-global-selectors)

Priorities are better semantic extraction and graph coverage, preservation of short decisive source facts, a larger independent evaluation set, and routing that weighs quality against measured cost.
