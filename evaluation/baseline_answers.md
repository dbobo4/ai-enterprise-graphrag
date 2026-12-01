# HelioWorks retrieval and extraction results

## Current results

HelioWorks contains 34 synthetic business documents and 12 fixed Hungarian questions. Q01–Q04 ask about individual facts, Q05–Q08 connect entities across sources and Q09–Q12 ask about the portfolio. Each group has four questions. The comparative evaluations exclude uploads. **Full** requires every material reference fact and support for the answer. **Source coverage** is the mean fraction of expected documents returned per question. Q08, for example, has a supported employment answer in an alternative email and can earn full content credit at 50% source coverage. [Questions, references and expected sources](questions.json) · [Retrieval algorithms](rag_graphrag_architecture.md)

The current **1,300/130 graph profile** uses 74 source passages, 59 entities and 32 verified directed links. Standard and Multi-step still use the same 170 vector passages. The 1300 profile recovers the SafeDesk–Beacon Lab supply link and loses Procurement’s NovaCloud ownership. The stored source quotes and verified relationships belong to this profile alone. The 74 cached extractions reproduced the archived accepted records exactly. Rebuilding the graph reused eight matching entity vectors and embedded 51 changed inputs in one call (1,868 tokens). Leiden at seed 42, resolution 1 and threshold 8 produced 33 root reports including 28 singletons and three child reports. The first build of these 36 reports used 15,218 input and 3,381 output tokens in 57.10 s. [Graph and community statistics](#extraction-on-the-same-34-documents)

| Final method | Full / 12 | Source coverage | Fact / 4 · coverage | Multi-hop / 4 · coverage | Portfolio / 4 · coverage | Chat calls | Chat input / output tokens |
|---|---:|---:|---|---|---|---:|---:|
| Standard · archived | 5 | 62.5% | 3 · 75% | 2 · 75% | 0 · 37.5% | 12 | 5,671 / 1,141 |
| Multi-step · archived | 6 | 73.6% | 3 · 100% | 3 · 91.7% | 0 · 29.2% | 46 | 22,762 / 2,419 |
| Pure Local · cited passage | 5 | 69.4% | 2 · 50% | 3 · 87.5% | 0 · 70.8% | 12 | 27,113 / 1,540 |
| Local + Standard fallback | 6 | 77.8% | 3 · 75% | 3 · 87.5% | 0 · 70.8% | 14 | 28,024 / 1,706 |
| Global · 33 root reports | 2 | 58.3% | 1 · 50% | 1 · 75% | 0 · 50% | 406 | 105,348 / 10,088 |
| Auto · route replay | 6 | 72.2% | 3 · 75% | 3 · 87.5% | 0 · 54.2% | 57 | 27,156 / 2,720 |

**Local evidence control.** The 12 query vectors, 1,300-profile graph, neighbor search, equal score blend and 3,000-token budget were identical. Sending each verified passage once reduced total context from 35,731 to 25,329 tokens. Admitted facts rose from 265 to 490 and admitted source references summed over questions from 113 to 183. The budget excluded facts on 12 questions with full chunks and zero with cited passages. Full answers increased from 4 to 5 in pure Local and from 5 to 6 with fallback. Q05 recovered the complete ClearID → Bridge → Tamás Fekete → HR chain. Q11 lost the Atlas Archive incident cause; Q12 listed all threshold values but contradicted them in its opening. Ten full-context answers matched the saved inputs and retrieval exactly. Q09 and Q12 required new full-context answers. All 12 compact answers and all five triggered Standard fallbacks across both conditions were measured fresh. Q04 recovered the 35-minute rehearsal duration in both conditions. Q02 remained unanswered.

**Replayed controls.** All 12 stored query vectors reproduced the Standard source order, text and snippets on the live seed vector index. All 75 archived Multi-step source references still resolved. The unchanged routing prompt previously chose an acceptable route on 9/12 (75%). Q09 → Standard, Q10 → Local and Q12 → Standard fell outside the presets; all three allowed only Global. The 12 archived routing calls used 1,771 input and 144 output tokens. Auto figures combine these decisions with the answer actually measured for the selected mode.

**Where Global loses information.** The source policies contain the 30/5-day access deadlines (Q02), annual/quarterly supplier reviews and both retention periods (Q12). The meeting record gives the 35-minute October rehearsal (Q04). Extraction retained the policies, approvers and meeting, but the verified report inputs omitted these requested values. All 33 root reports reached Map, with no report-input truncation. For Q02 and Q12 all 33 raw scores were exactly zero. Q04 had 32 zeros and a score of 90 for a different event, the 42-minute September outage. Reduce repeated that wrong duration. Q01 and Q06 were the two complete Global answers. In Q08 the answer contradicted itself even with full expected-document coverage.

A controlled Map instruction asking for the same event and subject changed Q04 to a justified abstention. Across all 12 questions it also lost supported project rows on Q09, returned an off-target closure rule on Q12 and reduced document coverage from 58.3% to 55.6%. Both runs had 2/12 full answers and 406 logical calls. The control used 115,293/9,931 input/output tokens, with five pilot Maps replayed. Production keeps the original Map instruction and static selection. [Access policy](../data/seed/policies/access.md) · [Atlas meeting](../data/seed/meetings/atlas-operations.md) · [Supplier reviews](../data/seed/policies/vendors.md) · [Retention](../data/seed/policies/data.md)

**Feedback #3 at 2,600/260.** Strict full answers / document coverage for pure Local, Local with fallback, Global and derived Auto were 5/55.6%, 5/63.9%, 2/54.2% and 6/68.1%. The respective chat costs were 12 calls (37,513/1,601 tokens), 15 (38,959/1,856), 429 (112,596/10,433) and 60 (33,040/2,491). Full answers by category were 2/3/0, 2/3/0, 1/1/0 and 3/3/0. Of 420 requested Maps, Q02, Q04 and Q12 had no usable positive answer. Nine questions reached Reduce. The archive records usable counts and final answers; it cannot establish every historical raw Map score. Comparing wall times across concurrent and checkpointed runs would confound retrieval and provider latency.

## Previous Part 4 comparison

The Part 4 baseline below used the same graph snapshot and `gpt-6-luna` with reasoning effort `none`. Standard retrieved four passages per question. Local used four anchors, three hops and a 3,000-token context. Global used the 34 level-0 reports and a 3,200-token Reduce context. All 36 requests finished. Each category cell gives **full answers / 4 · source coverage**.

| Part 4 method | Full / 12 | Coverage | Fact lookup | Multi-hop | Portfolio | LLM calls | Chat input / output tokens |
|---|---:|---:|---|---|---|---:|---:|
| Standard | 5 | 62.5% | 3 · 75.0% | 2 · 75.0% | 0 · 37.5% | 12 | 5,671 / 1,141 |
| Pure Local | 6 | 66.7% | 2 · 50.0% | 4 · 87.5% | 0 · 62.5% | 12 | 30,205 / 1,571 |
| Global | 3 | 69.4% | 1 · 75.0% | 1 · 58.3% | 1 · 75.0% | 418 | 105,494 / 10,651 |

Local answered all four relationship questions fully. Global found the broadest set of required sources, yet omitted an assignment on Q10 even with all six vendor documents cited. On Q02 it correctly gave the 30-day approval and five-day renewal deadlines. On Q04 it lacked the rehearsal duration, and on Q09 all 34 Maps scored zero. The Global total comprises 408 Maps and ten Reduces. The Standard, Local and Global mean wall times were 12.78, 4.58 and 26.86 s under their respective concurrent benchmark schedules. The matched single-request timing is given below.

## Feedback #3 · Chunk size and local search

### Extraction on the same 34 documents

The same splitter, model, guided schema, prompt, output limit (4,000 tokens), validator and deduplication ran at three sizes. Overlap changed with size. Seed text supplied 11,393 tokens across each split. At 2,600 characters, 28 documents fit in a single passage. The 650 baseline replays 170 archived responses. At 1,300 and 2,600, 15 and 6 requests respectively had identical wire inputs to archived requests. The 59 fresh calls for 1,300 include the separately timed pilot, which the batch reused. All 74 and 40 chunks completed, with no truncated reply. Source review checked every unique directed relationship against the original document.

| Size / overlap (characters) | Chunks | Accepted entity / edge occurrences | Rejected records | Unique entities / directed edges | Source-supported edges | No-edge chunks | Isolated entities | Components | Directed density |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 650 / 65 | 170 | 154 / 36 | 2 | 60 / 31 | 31/31 | 141 (82.9%) | 29 (48.3%) | 30 | .00876 |
| 1,300 / 130 | 74 | 152 / 36 | 0 | 59 / 32 | 32/32 | 49 (66.2%) | 28 (47.5%) | 29 | .00935 |
| 2,600 / 260 | 40 | 141 / 39 | 2 | 62 / 34 | 34/34 | 13 (32.5%) | 29 (46.8%) | 30 | .00899 |

| Size | Fresh paid calls | Fresh input / output tokens | Logical input / output with replay | Estimated fresh / full cost | Batch wall / summed recorded API time | Peak reply |
|---|---:|---:|---:|---:|---|---:|
| 650 | 0 | 0 / 0 | 92,143 / 33,661 | $0 / $0.02604 | Archived / 472.43 s | 889 |
| 1,300 | 59 | 38,331 / 26,239 | 46,425 / 28,924 | $0.01695 / $0.01910 | 41.23 s excluding pilot / 286.99 s | 972 |
| 2,600 | 34 | 27,025 / 22,187 | 30,325 / 23,299 | $0.01380 / $0.01468 | 34.73 s / 207.30 s | 1,072 |

Leiden used the same undirected unit-weight projection, seed 42, resolution 1 and threshold 8. The degree column counts entities at degrees **0 / 1 / 2 / 3 / 4 / 5**. Density above uses directed edges over all possible ordered pairs. Modularity below describes a partition of each particular graph.

| Size | Degree frequencies | Non-singleton level-0 sizes | Level 0 / child communities | Complete fine cut | Modularity root / fine |
|---|---|---|---:|---:|---|
| 650 | 29 / 13 / 10 / 4 / 3 / 1 | 5, 6, 6, 6, 8 | 34 / 3 | 36 | .633195 / .607700 |
| 1,300 | 28 / 11 / 12 / 4 / 3 / 1 | 5, 6, 6, 6, 8 | 33 / 3 | 35 | .607422 / .585938 |
| 2,600 | 29 / 13 / 11 / 4 / 4 / 1 | 4, 5, 6, 6, 6, 6 | 35 / 0 | 35 | .622405 / same cut |

At 1,300, Q10 gained both GreenWire's Bridge North assignment and SafeDesk's Beacon Lab assignment, while Procurement's NovaCloud contract ownership disappeared. At 2,600, GreenWire remained, NovaCloud ownership returned, and the Beacon switch incident and Beacon Lab sandbox loop gained `AFFECTS` links relevant to Q11. SafeDesk's Beacon Lab assignment was lost again. Both larger profiles used a longer name for the same October Bridge onboarding incident. The six similar project names and the two ClearID vendors stayed distinct. The same ClearID name can still appear separately as a Company and a Vendor. The added facts were already present within individual 650-character passages. More literal quotes and different model decisions account for specific recoveries, so this run cannot isolate an effect of crossing a text boundary. [GreenWire](../data/seed/vendors/greenwire.md) · [SafeDesk](../data/seed/vendors/safedesk.md) · [NovaCloud](../data/seed/vendors/novacloud.md) · [Beacon incident](../data/seed/incidents/beacon.md) · [Beacon Lab incident](../data/seed/incidents/beacon-lab.md)

### Traversal and score controls

At 650/65, all 12 questions reused identical measured question vectors across conditions. Relative to the staged traversal, retaining parent propagation while selecting unique unvisited neighbors and reading induced edges changed three contexts. Q02, Q07 and Q11 gained one used edge each. Changing only the score reordered all 12 contexts without changing required-document coverage. On all 12 questions the largest frontiers at hops 0–3 had 4, 7, 9 and 7 nodes. Neither the per-parent limit nor either graph cap was reached. Probing all 60 entity vectors also left the caps untouched. The Neo4j 5.26 index and direct neighbor score differed by at most 0.00185 over 48 actual anchor matches. An orthogonal control vector scored 0.5. These checks use the original seed graph.

The three scores were run on exactly the same graph for each size. Each cell below gives **strictly full answers / 12 · required-document coverage**. Full credit on Q05–Q08 requires the explicit reference chain. For example, “Operations” alone gives the requested department on Q08 but omits the named leader. The fourth column reuses the actual combined answer and searches Standard only after an evidence refusal.

| Graph split | A · parent propagation | B · semantic | C · equal blend | C + fallback | Fallback activated | C mean context / budget exclusions |
|---|---|---|---|---|---|---|
| 650 / 65 | 4 · 66.7% | 5 · 66.7% | 3 · 66.7% | 4 · 75.0% | Q02, Q04 | 2,426 tokens / 2 questions |
| 1,300 / 130 | 4 · 59.7% | 5 · 58.3% | 4 · 61.1% | 4 · 66.7% | Q02, Q04, Q05, Q09 | 2,978 tokens / 12 questions |
| 2,600 / 260 | 4 · 51.4% | 4 · 55.6% | 5 · 55.6% | 5 · 63.9% | Q02, Q04, Q10 | 2,977 tokens / 12 questions |

Every pure condition fully answered two of four lookup questions and none of four portfolio questions. For the equal blend, fully supported multi-hop chains increased from 1/4 to 2/4 to 3/4 with increasing chunk size. At 2,600, C recovered both ClearID → Bridge → Tamás Fekete → HR (Q05) and DataLoom → Atlas Archive → Nóra Váradi (Q06). On Q11 it identified four incident causes, still missing the two Bridge incidents. On Q12 it produced unrelated contract deadlines and wrongly generalized that the corpus lacked a general retention duration. Q10 at 650 also produced an unsupported hardware-supplier absence claim under B and C. Larger chunks offer more evidence per passage but buy fewer distinct sources within a fixed token budget. Both larger profiles exhausted the context budget on all 12 questions, with maximum frontiers of 9 and 11. Neither profile reached any neighbor, node or edge cap. This corpus provides no reason to introduce beam search.

Across profiles, fallback left Q02 unanswered. On Q04 it recovered the correct 35-minute duration each time. At 650 the answer also gave the start/end events and reconciliation exclusion. At both larger sizes it omitted those details. At 1,300 it recovered three of six projects on Q09. No previously substantive combined answer was replaced. For the 650, 1,300 and 2,600 combined trials respectively, Standard fallback added **2 / 4 / 3** searches and answer calls, **911/149 · 1,933/304 · 1,446/255** chat input/output tokens, and approximately **21.5 / 41.7 / 31.1 s** summed request time. These times include the actual vector fallback, with observed provider and database latency. Every local-only comparison reused the same 12 real question vectors. The 84 label-index searches per condition ran as 12 batched anchor queries. The 72 retrieval queries also include three hop queries, the induced-edge read and the proof read per question.

**Feedback #3 decision at the time.** Use 2,600/260 for GraphRAG and the equal blend for newly discovered nodes. It retained 34 source-supported directed links, including two newly connected incidents, at the lowest full extraction token cost among the three profiles. Under the same new traversal and score it fully answered two more questions than 650/65. Its 5/12 remained below the earlier Part 4 Local answer audit (6/12), and its 55.6% pure Local document coverage was lower than the new 650 control (66.7%). The fixed 3,000-token context is a material constraint with longer evidence units. The 1,300 profile recovered SafeDesk’s Beacon Lab assignment but lost Procurement’s NovaCloud contract ownership and gave fewer full combined answers. A single generation per condition on 12 fixed questions leaves the ranking uncertain.

At 2,600 the graph has 35 level-0 communities and no finer split at threshold 8. Four communities tie at six members. One connects Atlas, its lead Nóra Varga, IT, the temporary-accounts policy, SafeDesk and the September API outage. The baseline's largest Operations community had eight members. The 35 new reports required **35 calls, 13,284 input and 3,119 output tokens, 50.95 s**. They cover all 62 entities. Level 0 sends 35 reports to Map per query, compared with 34 in Part 4. For ten seed-like new documents, the same proportional estimate gives about 50 vector chunks (3,374 embedding input tokens) and 12 graph chunks (8,919/6,853 extraction input/output tokens). Entity embedding scenarios range from full reuse to about 18 unique or 42 occurrence-equivalent texts (606–685 tokens). Report scenarios cover full reuse, all 35 existing reports changing, or about 45 reports if graph size grows proportionally. These are projections from 34 documents. Independent uploads have separate graph scopes.

## Earlier measurements

The reviewed-graph rows describe the historical hand-built graph. For the November 27 and 28 runs, the completeness column gives full answers out of four on **fact / multi-hop / portfolio** questions. All times are observed means across finished requests.

| Run | Method | Finished | Coverage, overall | Coverage by category, % | Full by category | Time |
|---|---|---:|---:|---|---|---:|
| Nov 18 | Standard | 12/12 | 62.5% | 75 / 75 / 37.5 | — | 2.53 s |
| | Multi-step | 12/12 | 76.4% | 100 / 91.7 / 37.5 | — | 7.25 s |
| | Reviewed graph | 12/12 | 91.7% | 75 / 100 / 100 | — | 5.53 s |
| Nov 27 | Standard | 12/12 | 62.5% | 75 / 75 / 37.5 | 2 / 2 / 0 | 3.12 s |
| | Multi-step | 11/12 | 74.2% | 100 on 3 finished / 91.7 / 37.5 | 3 / 2 / 0 | 6.37 s |
| | Reviewed graph | 12/12 | 91.7% | 75 / 100 / 100 | 3 / 3 / 3 | 4.64 s |
| | Pure Local | 12/12 | 66.7% | 50 / 87.5 / 62.5 | 2 / 4 / 0 | 2.75 s |
| Nov 28, Compose | Standard | 12/12 | 62.5% | 75 / 75 / 37.5 | 3 / 2 / 0 | 2.37 s |
| | Multi-step | 12/12 | 70.8% | 100 / 66.7 / 45.8 | 3 / 2 / 0 | 5.18 s |
| | Reviewed graph | 12/12 | 91.7% | 75 / 100 / 100 | 3 / 2 / 3 | 4.12 s |
| | Pure Local | 12/12 | 66.7% | 50 / 87.5 / 62.5 | 2 / 3 / 0 | 2.28 s |

- **Missing evidence.** Multi-step Q02 had a structured-output error on Nov 27. On Nov 28 it returned insufficient evidence after four model calls and two vector searches despite retrieving the access policy. Both vector modes answered Q04's 35-minute rollback question fully on Nov 28. Pure Local abstained on both.
- **Source support.** On Nov 28 Standard incorrectly presented 24 months as the only retention period on Q12. The reviewed graph omitted the 12-month training-material rule even with full source coverage. On Q05 Local retrieved the three expected links but left ClearID's assignment implicit. All returned references in this Compose pass matched actual seed passages.
- **Context limits.** In the separate fixed-query-vector control, pure Local coverage was 75.0% at 4 anchors / 3,000 tokens, 79.2% at 8 / 3,000 and 77.8% at 4 / 6,000. The context cap excluded entries on 2, 11 and 0 of 12 questions respectively. The larger budget restored GreenWire and SafeDesk evidence on Q10. Adding anchors displaced a desired supplier source on the same question.

### Extraction and evidence at 650 / 65 characters

The 170 original chunks hold 11,393 text tokens. The guided `gpt-6-luna` run used 170 calls, 92,143 input and 33,661 output tokens, and 472.43 cumulative API seconds (estimated $0.02604 uncached). It accepted 154 entity mentions and 36 relationship occurrences. Of 38 proposed relationships, two failed exact-quote validation. There were no malformed replies or invalid types. In 141 chunks there was no accepted relationship. An accepted literal quote can still support a different claim than the extracted one.

| Graph state | Nodes | Directed links | Largest component | Isolated nodes | Distinct entity / link proofs |
|---|---:|---:|---:|---:|---:|
| Occurrences | 154 | 36 | 6 | 87 | 154 / 36 |
| Deduplicated | 60 | 31 | 31 | 29 | 154 / 36 |

The GreenWire and SafeDesk supplier extractions each paraphrased a coordinated sentence, losing one real project assignment at quote validation. The Atlas Archive incident mentioned both the incident and the project, yet the model omitted their `AFFECTS` link. Some policy and meeting facts lie outside the seven business relationship types entirely. Finance had evidence in 19 chunks after merging, while ClearID and ClearID Audit remained distinct.

| Fixed ten-chunk pilot | Accepted entities / links | Rejected records | Input / output tokens | Cumulative API seconds |
|---|---:|---:|---:|---:|
| Luna, schema | 29 / 12 | 0 | 5,506 / 3,248 | 40.11 |
| Luna, free | 120 / 80 | 3 | 3,956 / 15,211 | 100.37 |
| Luna, one additional gleaning pass | 3 / 0 | 0 | 7,577 / 2,557 | 37.95 |
| GPT-4.1 mini, schema | 34 / 14 | 9 | 5,526 / 2,272 | 48.66 |

The first unconstrained-label pilot rejected all 12 proposed links when the model put full endpoint notation in the type field. The revised guided schema constrained that field. In the fixed sample, manual source review found 11 supported and one weaker header inference for Luna, versus ten supported, one weaker and three unsupported for mini. Free extraction added genuine out-of-schema details but produced 59 inconsistent raw relationship type spellings. Gleaning added descriptions of known identities without recovering another directed fact.

## Communities, routing and Global controls

**Graph and reports.** The original 60 entities and 31 business links formed 30 components, including 29 singletons. Each distinct directed business edge contributed unit weight to its undirected endpoint pair. At seed 42, resolution 1 and size threshold 8, Leiden produced 34 roots and three children. The 8-member Operations community joined two projects through Operations, Miklós Fekete, Nóra Váradi, Project Bridge North, Project Atlas Archive, ClearID Audit Kft., DataLoom Zrt. and the September print-queue incident. Its seven internal edges supported a cross-project group while preserving distinct project identities.

Level 0 covered all entities in 34 reports with 52 distinct cited chunks across 32 documents. At level 1, replacing one parent with three children required 36 reports for complete coverage. Building all 37 unique reports took 111.09 s, 37 calls, 13,697 input and 3,209 output tokens, and zero cache hits (estimated $0.00297). All inputs fitted directly into the 2,400-token evidence budget, with a largest of 1,298 tokens. Rollup was exercised with a controlled oversized parent. An unchanged index check took 2.1 s without model generation. A previous attempt stopped on an invalid citation and lacked usage accounting.

**Auto.** Before routing, Q01 allowed Standard or Local, Q02–Q04 Standard, Q05–Q08 Local and Q09–Q12 Global. The 12 live decisions comprised five Standard, six Local and one Global. Eight met the rubric (66.7%). They used 1,771 input and 144 output tokens at 2.45 s per call on average. Replaying the chosen direct answers gave 7/12 full and 73.6% coverage. A separate end-to-end Auto Q10 stream selected Local and finished in 7.03 s.

| Routing error | Selected | Acceptable | Content of selected answer |
|---|---|---|---|
| Q03 | Local | Standard | Correct timeout cause and 18 applicants affected |
| Q09 | Standard | Global | Incomplete project list and dates |
| Q10 | Local | Global | Partial supplier mapping |
| Q12 | Standard | Global | Partial policy coverage |

**Zero-score control.** Q10 had four positive and 30 zero scores. With the same saved Maps and ten source references, including the zeros expanded Reduce from 465 to 736 context tokens and changed model input/output from 637/433 to 908/455. Both answers omitted SafeDesk's Beacon Lab assignment. Only one extra Reduce ran.

### Four optional experiments

**A and D · Leiden sensitivity and Louvain.** Each layout used the same weighted graph, seed and report pipeline. The comparison below evaluates all modularities at resolution 1. “Cut” counts terminal branches carried forward. The 29 isolated roots are additional to the non-isolated root sizes shown.

| Layout | Non-isolated root sizes | Fine cut | Root / fine modularity | New reports / cache hits | New input / output | Detect / reports | Q09–Q12 coverage, root / fine |
|---|---|---:|---:|---:|---:|---|---|
| Leiden 1.0, threshold 8 | 5, 6, 6, 6, 8 | 36 | .633195 / .607700 | 37 / 0 | 13,697 / 3,209 | 1.13 ms / 111.09 s | 75.0% / 79.2% |
| Leiden 1.0, threshold 6 | 5, 6, 6, 6, 8 | 39 | .633195 / .571280 | 6 / 37 | 3,739 / 850 | 0.31 ms / 55.44 s | 75.0% / 66.7% |
| Leiden 1.5, threshold 8 | 2, 3, 4, 5, 5, 6, 6 | 36 | .620187 / .620187 | 3 / 33 | 2,415 / 524 | 0.27 ms / 27.76 s | 66.7% / same cut |
| Louvain 1.0 | 5, 6, 6, 6, 8 | 36 | .633195 / .607700 | 0 / 37 | 0 / 0 | 2.04 ms / 0.06 s | 75.0% / unrun |

The resolution-1.5 partition scored .543184 under its own objective. Lowering the threshold from 8 to 6 while using the fine cut raised Q09's project coverage from 1/6 to 2/6, compared with 0/6 at default level 0. It also lost supplier deadlines on Q12. On the four portfolio questions, default coarse, default fine and higher-resolution layouts each achieved one full answer. Threshold 6 fine achieved zero. Louvain reproduced the default memberships and all 37 report inputs, allowing exact Map and Reduce replay.

**B · Index and query costs.** A matched live Q10 stream used the following resources. Database readiness is included in wall time and excluded from retrieval counts. Charges use the recorded Nov 30, 2026 rates of $0.10/$0.50 per million chat input/output tokens and $0.02 per million embedding input tokens. [Chat model](https://developers.openai.com/api/docs/models/gpt-6-luna) · [Embedding model](https://developers.openai.com/api/docs/models/text-embedding-3-small)

| Q10 | Query embedding tokens | Vector searches / Neo4j queries | Context tokens | LLM calls | Chat input / output | Wall time | Full-rate estimate |
|---|---:|---:|---:|---:|---:|---:|---:|
| Pure Local | 43 | 7 / 5 | 2,991 | 1 | 3,106 / 360 | 6.67 s | $0.000491 |
| Global | 0 | 0 / 1 | 454 | 34 Maps + 1 Reduce | 9,253 / 1,429 | 23.88 s | $0.001640 |

Local reported 3,103 cached input tokens, lowering its estimate to $0.000212 at the observed discounted rate. **Ten seed-like new documents** at the original 650-character split would yield roughly 50 chunks, 3,374 chunk-embedding tokens, 50 extraction calls and 27,101/9,900 extraction tokens. Depending on reuse, the entity scenarios were 0, approximately 18 (652 tokens), or approximately 45 (744 tokens). Report scenarios ranged from zero unchanged inputs to 37 changed existing reports, or about 48 if the graph grew proportionally. The combined $0.0077–$0.0116 is a projection for those scenarios. Each upload has its own graph scope.

**C · Static and dynamic selection.** On all 12 questions the dynamic selector chose 24 reports across queries versus 408 for static level 0. Including selector calls, projected logical calls fell from 418 to 46, tokens from 105,494/10,651 to 33,435/3,219 and full-rate cost from $0.01587 to $0.00495. Coverage fell from 69.4% to 66.7% while full answers rose from 3/12 to 5/12. The selector removed distractors on Q01 and Q03 but lost two incident causes on Q11. The actual extra work was 12 selectors and six Reduces with saved Maps. The 5.31 s mean wall time includes replay. The static level-0 run remains the production reference.

## Reproduction and limits

From the repository root, activate the project virtual environment. For model calls, configure the provider, populated seed indexes and existing `EXTRACTION_CACHE_DIR`. The statistics command reads the extraction archive for the configured graph profile. The chunk replay uses saved replies. Local score measurements and a new Part 4 comparison can make paid calls.

```powershell
$env:PYTHONPATH = 'backend'
python -m app.benchmark part4-stats --seed-dir data/seed --archive evaluation/results/feedback3-chunks-1300.json
python -m app.benchmark chunk-sizes --seed-dir data/seed --output evaluation/results --replay-only
python -m app.benchmark local-evidence --seed-dir data/seed --questions evaluation/questions.json --output evaluation/results
python -m app.benchmark static-global --seed-dir data/seed --questions evaluation/questions.json --output evaluation/results
```

To repeat the historical Global controls on the 2,600-profile graph, run `python -m app.benchmark part4 --seed-dir data/seed --questions evaluation/questions.json --output evaluation/results/feedback3-part4 --archive evaluation/results/feedback3-chunks-2600.json` against its matching reports. The archived 650-profile measurements belong to a different snapshot. Use a matching isolated 650-profile graph and `extraction.json` to repeat that experiment.

The 1300-profile checkpoints are `production-1300-index.json`, `local-evidence-64e1993a8844.json` and `static-global-64e1993a8844.json`. Local evidence trials preserve answer hashes and the per-question content review. Static Global retains each structured Map reply, the report identity, selection and Reduce cost. The alternative prompt and trial are recorded under `1300-map-matching-pilot.json` and `matching-control-1300/`. For the historical `feedback3-local` scoring replay, point the backend at the matching graph snapshot and chunk profile. On resume, the Local benchmark reruns retrieval for each score using the saved query vectors. It checks the context, sources, subgraph, retrieval diagnostics and search counts against the checkpoint before reusing an answer. Changed inputs or retrieval require a separate output directory. `feedback3-chunks-*.json` contains the separate extraction checkpoints. `feedback3-local-baseline.json` preserves the old and new graph contexts for the same query vectors. `feedback3-answers-*.json` stores per-snapshot contexts, answers and costs. `feedback3-content-review.json` records per-question grades and exact answer hashes. `feedback3-global-2600.json`, `feedback3-routing.json`, `feedback3-multistep.json` and `feedback3-index-2600.json` preserve the final measured runs.

Local run artifacts under `evaluation/results/` retain raw evidence separately from this report. `extraction.json` contains the validated occurrences, `context-controlled.json` the fixed-vector comparisons and `final-evaluation/evaluation.json` the Nov 28 Compose answers. `part4.json` holds the 36 direct answers, 12 routes, 456 distinct Map results and controlled experiments. `part4-index.json` and `part4-live-smoke.json` record the original report build and matched API costs. [Benchmark implementation](../backend/app/benchmark.py) · [Evaluation implementation](../backend/app/evaluation.py)

The schema, synthetic corpus, 12 questions and review rubric constrain every quality claim. Exact quotations establish provenance. An assessor must still check whether the cited text entails the claim, whether every requested fact is present, and whether an alternative source covers the same fact. Across different graphs even a higher modularity score can reflect changed graph density or isolated components.
