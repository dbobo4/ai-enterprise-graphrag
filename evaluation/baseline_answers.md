# HelioWorks retrieval and extraction results

## Final project controls

### Three zero-score diagnoses

These are three tied minima among the four main Part 6 modes. Each finding uses the saved answer, its generator context and original source documents.

- **Q02 · Local + fallback.** The expected facts are 30 days of initial third-party access and a renewal request five days before expiry. The access policy contains both. The saved answer explicitly used Standard fallback and its four final excerpts came from NovaCloud, Beacon and Atlas. The answer said the information was missing, with Correctness 0 and Source Recall 0. The final loss was in fallback retrieval before generation. The saved row does not preserve the first Local attempt's context. Hybrid later cited the policy for both limits. [Access policy](../data/seed/policies/access.md)
- **Q14 · DRIFT.** Finance closes the allocation pack on the fourth working day. The selector admitted no reports, and DRIFT searched the original question once. It found the invoice email, but kept only the date, sender and subject in the 22-block generator context. It abstained with Correctness 0 despite Source Recall 1. The deadline was lost while choosing evidence excerpts before generation. The saved row does not distinguish an absent Local proof from exclusion during context selection. [Invoice allocation](../data/seed/emails/invoice-allocation.md)
- **Q11 · Global dynamic.** Atlas restored routing and replayed the queue with duplicate checks. Bridge checked request IDs and status before bounded retries or supervised appointments. The selector chose two of 33 reports. Both Maps returned no positive content, leaving an empty context, no Reduce call and an abstention scored 0. This locates the failure before Reduce. The checkpoint lacks selected report IDs and raw Map outputs, so selection and Map relevance cannot be separated further. [Atlas incident](../data/seed/incidents/atlas.md) · [Bridge incident](../data/seed/incidents/bridge.md)

### Matched improvement controls

The earlier complete 18-question comparisons independently measured [Pure Local versus Local with Standard fallback](#final-comparison-and-controls) and [static versus simple dynamic report selection](#source-passages-and-global-selectors). These are separate from the Part 6 main results below.

### DRIFT exploration ablation

The [registered hypothesis](final_report.md#extra-capability-and-ablation) was written before measurement. ON reuses Q02, Q05 and Q09 from Part 6. The current ON implementation was checked against the original prompts, evidence behavior and index and model settings. OFF was measured once for each question. This is a targeted sample from the known Golden Set. It tests disabling report orientation and adaptive follow-ups together.

| Question | State | Correctness | Source Recall | Faithfulness | Answer status | LLM / embedding / vector / Neo4j calls | Seconds | App USD | Judge USD |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|
| Q02 · lookup | ON | .000 | .000 | 1.000 | Abstained | 4 / 1 / 1 / 7 | 8.59 | .00046395 | .00418560 |
| Q02 · lookup | OFF | .000 | .000 | 1.000 | Abstained | 1 / 1 / 1 / 6 | 3.41 | .00014703 | .00410463 |
| Q05 · multi-hop | ON | .500 | 1.000 | .800 | Answered | 4 / 1 / 1 / 7 | 19.78 | .00061024 | .00556920 |
| Q05 · multi-hop | OFF | .900 | 1.000 | 1.000 | Answered | 1 / 1 / 1 / 6 | 3.36 | .00022988 | .00570303 |
| Q09 · synthesis | ON | .600 | .667 | 1.000 | Partial answer | 4 / 1 / 1 / 7 | 13.04 | .00108527 | .00975638 |
| Q09 · synthesis | OFF | .000 | .667 | 1.000 | Abstained | 1 / 1 / 1 / 6 | 1.86 | .00026756 | .00851105 |

ON averaged .367 Correctness versus .300 OFF, at .556 Source Recall each. OFF reduced application LLM calls from 12 to 3 and estimated application cost from $0.00215945 to $0.00064447. Judge cost was $0.01951118 ON and $0.01831870 OFF, with 96 judge calls in each run. Each mode used three embeddings and three vector searches. OFF recorded zero selectors, primers and refinements. Q02 abstained in both conditions. OFF resolved the HR chain more directly in Q05. ON at least produced a partial answer in Q09, though it confused operational reconciliation with invoice allocation. The contrast supports the narrow hypothesis on these three cases. Answer times are descriptive because the runs had different schedules and cache states.

The [historical Part 6 source revision](https://github.com/dbobo4/ai-enterprise-graphrag/tree/24379d3cee052efbd976f9698730145935ad31b5) and its archived ON checkpoint retain the original fingerprint. The fresh OFF checkpoint records the subset's own question hash, a shared production graph snapshot and the new code fingerprint. Both conditions used the same answer and judge settings.

To reproduce OFF, save unchanged Q02, Q05 and Q09 from [the Golden Set](questions.json) as a JSON list in `evaluation/results/v1-drift-ablation/questions.json`, then use the existing benchmark. Use a separate output directory for a fresh run.

```powershell
docker compose exec -T backend python -m app.benchmark modern --questions /app/evaluation/results/v1-drift-ablation/questions.json --output /app/evaluation/results/v1-drift-ablation --modes drift-off --workers 2
```

### Clean start

The final build was started on the same machine in a separate Compose project with distinct loopback ports, empty Neo4j, Qdrant and cache volumes, and empty upload and result directories. It used the repository seed and question files and a local OpenAI key. Starting from the README workflow, vector indexing embedded 170 chunks in 5.05 s. The extraction and graph publish took 255.86 s for 74 chunks, 69 entities and 35 relationships. Community indexing produced 41 reports in 28.89 s. This fresh graph is separate from the Part 6 snapshots.

Chat, Evaluation and API documentation served HTTP 200. Standard, Local, Global, DRIFT and Auto produced 4, 12, 1, 3 and 4 citations respectively, and Auto chose Standard. The one-question Standard Evaluation used Q01 and scored 1.000 Correctness. It made one application model call, one embedding call and 17 judge calls, estimated at $0.00006888 and $0.00187520 for application and judge.

The cold build recorded 74 extraction calls and 41 report calls. The embedding path used three vector batches and one entity batch. Recorded extraction and report tokens plus locally counted embedding inputs give a full-rate index estimate of $0.02634156. Provider cache breakdown and exact costs for the five interactive smoke probes are unavailable. The ignored `evaluation/results/v1-clean-start/` records the successful run and the usage breakdown. The test resources were removed after preserving the results.

## Part 6 · Modern GraphRAG

The comparison uses the unchanged 18-question Golden Set `218b5041f62c2d34388525b52f63625ec95b1aedb8bdcf0a73f29e5c811322f0` and Schema graph `64e1993a8844bfed2fb34a8edb8f08612752a69f52c3f70ae964eca9615ac7a2`. The hypotheses and hybrid selection criteria were recorded in the README before implementation. The evaluation uses GPT-6 Luna for generation and judging, and text-embedding-3-small. Estimated prices as checked on 2026-12-01 are $0.10 ordinary input, $0.01 cache read, $0.125 cache write and $0.50 output per million GPT-6 Luna tokens, plus $0.02 per million embedding tokens. [Chat pricing](https://developers.openai.com/api/docs/models/gpt-6-luna) · [Embedding pricing](https://developers.openai.com/api/docs/models/text-embedding-3-small)

### Fresh answers and judgments

The shared pipeline fingerprint is `84f6e55a2440c3e2b6ba78b4eb3d709261f904571708bdcbd71a00b397738167`; the community snapshot is `873ddde9c29e5b0bf23f8aca529ae18dba9b7c0364739cfb83f367135e290e7f`. Each mode answered all 18 questions with zero application errors. Full answers have Answer Correctness 1. Partial means an answer scored between 0 and 1, with exact application abstentions counted separately. Costs are per 18 questions. Asterisked judge costs sum known amounts only.

The five standalone modes were measured first. Hybrid was added and measured separately. The closure check matched each original 18-row identity to the live runtime, including the question and seed hashes, model and judge settings, shared source fingerprint, and applicable graph and report snapshots. The Hybrid dispatch selects an independent module with its own code hash. The existing generation and judging paths remain bound to the same fingerprint.

| Mode | Source Recall | Contextual Recall | Faithfulness | Correctness | Full / partial / abstained | App LLM calls | Avg. answer seconds | App cost | Judge cost |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Standard | .528 | .419 | .995 | .606 | 5 / 12 / 0 | 18 | 4.03 | $0.002070 | $0.042041 |
| Local + fallback | .694 | .509 | 1.000 | .672 | 6 / 11 / 0 | 24 | 9.10 | $0.006738 | $0.096609* |
| Global dynamic | .583 | .483 | .977 | .617 | 3 / 12 / 3 | 65 | 9.60 | $0.015768 | $0.034028 |
| DRIFT | .722 | .509 | .977 | .472 | 3 / 9 / 6 | 75 | 12.99 | $0.014320 | $0.110178* |
| PPR | .796 | .568 | 1.000 | .611 | 5 / 9 / 4 | 18 | 8.24 | $0.008219 | $0.145328* |
| Hybrid (Local + Global) | .926 | .674 | .944 | .756 | 8 / 8 / 2 | 69 | 7.97 | $0.010748 | $0.112699* |

| Mode | Fact lookup | Multi-hop | Global synthesis | App input / output tokens | Embedding calls / tokens | Vector searches / Neo4j queries |
|---|---:|---:|---:|---:|---:|---:|
| Standard | .817 | .600 | .400 | 8,656 / 2,372 | 18 / 902 | 18 / 0 |
| Local + fallback | .817 | .800 | .400 | 42,424 / 2,970 | 24 / 1,209 | 24 / 108 |
| Global dynamic | .717 | .650 | .483 | 111,962 / 5,808 | 0 / 0 | 0 / 18 |
| DRIFT | .333 | .617 | .467 | 167,421 / 6,632 | 22 / 1,311 | 22 / 150 |
| PPR | .600 | .717 | .517 | 56,699 / 2,959 | 18 / 902 | 18 / 90 |
| Hybrid (Local + Global) | .833 | .750 | .683 | 142,368 / 7,694 | 18 / 902 | 18 / 201 |

Category scores are mean Answer Correctness. Standard and Local each also had one zero-scoring non-abstention. Global Faithfulness and Original Evidence Faithfulness use the 15 rows with Reduce context, with original-evidence mean .892. Q11, Q14 and Q16 had no such context. Document ranking metrics are inapplicable to Global, DRIFT, PPR and Hybrid. Answer time reflects the benchmark's concurrent workload.

### Targeted judge recovery

The original checkpoints marked 16 failed scores, with saved answers and generator contexts for each row. DeepEval 4.3.6 used the original judge and rubric. The first retry kept the 1,800-token application limit. Seven scores recovered at that limit. The other nine returned `LengthFinishReasonError` and recovered on one retry with a 4,096-token limit. The other settings stayed fixed. The table above incorporates the recovered scores. The detailed local `closure-judge-recovery.json` stores the original checkpoints' hashes, results, cap per attempt and reported usage. The original checkpoints and Cloud experiments retain their original scores and identities.

| Mode | Metric | Questions recovered | Original mean and coverage | Updated mean and coverage |
|---|---|---|---:|---:|
| Local + fallback | Contextual Precision | Q10, Q11 | .449 · 16/18 | .424 · 18/18 |
| DRIFT | Faithfulness | Q12 | .975 · 17/18 | .977 · 18/18 |
| PPR | Contextual Precision | Q03, Q07, Q09, Q10, Q11, Q15, Q18 | .298 · 11/18 | .282 · 18/18 |
| Hybrid | Contextual Precision | Q09, Q10, Q12 | .497 · 15/18 | .467 · 18/18 |
| Hybrid | Faithfulness | Q09, Q10, Q12 | .933 · 15/18 | .944 · 18/18 |

Recovery used 49 judge calls with reported usage, including the truncated responses, for an estimated $0.03638836. No searches ran. Judge totals remain partial for Local, DRIFT, PPR and Hybrid because original costs are known for 16, 17, 11 and 15 rows respectively. The two Pure Local Q10/Q11 rows replay the identical saved Local answers and contexts and can use those exact recovered Precision scores without extra calls. All 108 original Correctness scores stayed intact.

### Hypotheses and the measured hybrid pair

DRIFT beat Local + fallback on Q07, Q09, Q10, Q15 and Q18, lost on eight questions, and tied five. It recovered a cost-centre passage on Q15 but missed the incident-to-project link, and improved Q09 and Q18 by bringing together evidence from multiple documents. Q12 tied Local, Q16 fell slightly, and Q17 abstained. DRIFT tied the zero on Q02 and abstained on Q14 even though it retrieved the expected document. Local handled the short Q05 and Q08 chains better. Additional search work improved some synthesis questions without improving the overall mean.

PPR won five, lost six and tied seven against Local + fallback. Against Pure Local at the same no-fallback policy, PPR won six and lost two. Its overall .611 exceeded Pure Local's .500, while its multi-hop .717 trailed Pure Local's .733. On Q02, PPR admitted the access-policy evidence for both the 30-day approval and 5-day renewal deadlines. On Q15 it retrieved some expected sources but abstained. It ranked 31.4 entities on average, with about 9.4 ms for projection and 13.9 ms for the numerical pass. Against DRIFT, PPR won eight questions, lost four and tied six. The methods both improved Q09, Q10 and Q18 relative to Local + fallback, with separate gains on Q07/Q15 for DRIFT and Q02/Q12 for PPR.

The preregistered Correctness rule selected Local + fallback (.6722) and Global dynamic (.6167). PPR at .6111 ranked third. The hybrid runs both retrieval branches before a single generator call. Its Local branch can switch to vector retrieval when graph passages are empty. Its Global branch maps the selected reports and fetches the original verified evidence behind admitted Maps. Verified Global passages reached the final context on 15 questions. Q11, Q14 and Q15 had no admitted Global evidence. The hybrid counts Global-derived documents toward recall only when it verifies their original evidence. Standalone Global counts positive Map-source documents. The hybrid interleaves passages, deduplicates exact text within each document, admits evidence to one shared budget and validates output citations. This pair selection and test use the same Golden Set and are exploratory.

The hybrid gained .083 in Correctness over Local and .139 over Global, and had eight full answers versus six and three respectively. Its largest category gain over Local was in synthesis (.683 versus .400). On multi-hop, Local remained ahead (.800 versus .750). On Q02 the hybrid cited the access policy for both expiry deadlines, raising Correctness from 0 to 1 compared with Local. It cost about 60% more than Local, ran more model and graph calls, and cost less than Global under the observed cache usage. The hybrid implementation fingerprint is `098bf0572b2e14e1242cdea07c2956758d89cd21b1dcd3c12c1e7feab18aecf0`.

The original matched-set Faithfulness was .933 for Hybrid and 1.000 for Local on the same 15 questions. Recovery brought the Hybrid mean to .944 against Local's 1.000 on the same 18 questions. Hybrid Q04 and Q05 each scored .500 and account for the gap in both comparisons. In Q04, the saved generator context includes the operating notes with the 35-minute rollback allowance, its start and end, and separate audit reconciliation. The Hungarian answer uses “when rollback is ordered” and omits the duty engineer as actor. The Local fallback uses the same expression and received 1.000. The document gives one trigger, so the result indicates judge sensitivity to that paraphrase. [Atlas operational notes](../data/seed/meetings/atlas-operations.md)

In Q05, the saved Hybrid context contains the supplier-to-project, project-to-leader and leader-to-HR links. The main answer is supported. Its extra qualification misleadingly suggests the sources only associate the leader indirectly with HR. The judge instead calls the supported name and department a contradiction. Both cases were reviewed against the original documents and actual generator context. The archived results do not store a separate branch-by-branch copy of every admitted passage. The two examples show no missing source or conflicting fact from the two branches. This was an AI-assisted review. [Supplier agreement](../data/seed/vendors/clearid.md) · [Project brief](../data/seed/projects/bridge.md) · [Employee responsibilities](../data/seed/people/roles.md)

### Common index and isolated update

The common index has 34 documents, 170 vector chunks, 74 graph chunks, 59 entities, 32 directed facts and 36 reports. The following reconstructs a first build from recorded or locally counted inputs at the stated full input and output rates.

| Phase | Evidence | Estimated API cost |
|---|---|---:|
| Vector chunk embeddings | 11,473 tokens, locally counted from the indexed text | $0.00022946 |
| Schema extraction | 74 accepted chunk records, 46,425 input and 28,924 output tokens in `feedback3-chunks-1300.json` | $0.01910450 |
| Entity embeddings | 2,038 tokens, locally counted from the embedding inputs | $0.00004076 |
| Leiden | 0.66 ms in the matching report build, local CPU | $0 |
| Community reports | 36 calls, 32,838 input and 7,573 output tokens in 27.57 s | $0.00707030 |
| **Common first-build estimate** | One full pass over the shared inputs | **$0.02644502** |

The current 36 report IDs, titles and summaries match `feedback4/schema-ordered-index.json` exactly. The later production publish reused all 36 cached reports. The extraction archive combines 58 live, 15 identical-request and one cache result. Earlier failed calls, provider cache usage for those archived builds, and exact original embedding charges are unavailable. The table is a full-rate estimate from the recoverable inputs. Part 6 reused the existing vector, graph and report indexes. DRIFT, PPR and Hybrid require no extra persistent index. PPR's projection and numerical ranking are timed query-time work, while DeepEval and the paired judge are evaluation costs.

The update control added a synthetic Atlas Archive receipt-exception document to temporary Neo4j and Qdrant instances, cloned from the seed-only state. It says that DataLoom supplies archive storage, that Operations uses the Cedar Register, and that unreadable packages must be quarantined within 36 hours of receipt. The fixed query asks for this deadline. The document is excluded from the Golden Set and production. The historical week-four implementation used the vector window for extraction and stopped after graph publication. This paired phase measurement uses the current pipeline and the same new document, which fits into one chunk at either size.

| Phase | Wall seconds | Actual work | Estimated API cost |
|---|---:|---|---:|
| Load and split | 0.008 | 1 new vector and 1 new graph chunk | $0 |
| Vector update | 0.589 | 1 new embedding, 56 tokens, zero removals | $0.00000112 |
| Extract | 5.122 | 74 archive records reused, 1 fresh call, 529 input / 642 output tokens | $0.00037390 |
| Publish graph | 0.819 | 1 new entity, 3 updated descriptions, 1 existing fact with new proof, 4 new and 56 reused entity embeddings | $0.00000444 |
| Local-ready, week-four phase boundary | 6.538 | Shared document, vector, extraction and graph stages | $0.00037946 |
| Community rebuild | 8.427 | Read and Leiden 0.169 s, 2 report calls and 35 report cache hits | $0.00067420 |
| Modern-ready | 14.965 | Common pipeline plus community refresh, no additional persistent search index | $0.00105366 |

Local, DRIFT and PPR each retrieved and cited the new document and answered 36 hours. The prototype republishes a graph assembled from archived and newly extracted facts and recalculates the communities. The saved embeddings and reports reduce model work during the rebuild. The checkpoint `evaluation/results/part6-modern/modern-update.json` contains the exact document, question, usage and isolated query results.

To reproduce the update, use empty disposable Neo4j and Qdrant instances on the Compose network. The fixture Neo4j password is `part6-isolated-demo`. Wait for Neo4j to accept Bolt connections before starting the benchmark. The archive must match the source graph snapshot. Use a fresh ignored output directory to preserve the measured checkpoint.

```powershell
docker run -d --rm --name part6-update-neo4j --network ai-enterprise-graphrag_default --tmpfs /data -e NEO4J_AUTH=neo4j/part6-isolated-demo neo4j:5.26.0
docker run -d --rm --name part6-update-qdrant --network ai-enterprise-graphrag_default --tmpfs /qdrant/storage qdrant/qdrant:v1.19
docker compose exec -T backend python -m app.benchmark modern-update --archive /app/evaluation/results/feedback3-chunks-1300.json --output /app/evaluation/results/part6-update-reproduction --isolated-neo4j bolt://part6-update-neo4j:7687 --isolated-qdrant http://part6-update-qdrant:6333
docker stop part6-update-neo4j part6-update-qdrant
```

### Blind paired comprehensiveness control

Microsoft Research reported a 78% DRIFT win rate for comprehensiveness in pairwise LLM judgments against Local Search on 50 local questions over more than 5,000 AP News articles. The October 31, 2024 research blog reports the paired preference, which measures a different outcome from Answer Correctness. On HelioWorks, the judge received the question, two anonymous saved answers and their actual evidence in both A/B and B/A order. It could prefer one answer for its supported material facts or return a tie. A disagreement after reversing order is marked order-sensitive. [Microsoft Research](https://www.microsoft.com/en-us/research/blog/introducing-drift-search-combining-global-and-local-search-methods-to-improve-quality-and-efficiency/)

| Comparison | Category | DRIFT wins | Comparator wins | Ties | Order-sensitive / not evaluable |
|---|---|---:|---:|---:|---:|
| Local + fallback | Overall | 6 | 7 | 5 | 0 / 0 |
| Local + fallback | Fact lookup | 0 | 3 | 3 | 0 / 0 |
| Local + fallback | Multi-hop | 2 | 2 | 2 | 0 / 0 |
| Local + fallback | Global synthesis | 4 | 2 | 0 | 0 / 0 |
| Pure Local | Overall | 5 | 5 | 8 | 0 / 0 |
| Pure Local | Fact lookup | 0 | 0 | 6 | 0 / 0 |
| Pure Local | Multi-hop | 2 | 2 | 2 | 0 / 0 |
| Pure Local | Global synthesis | 3 | 3 | 0 | 0 / 0 |

Using all 18 pairs, DRIFT won 33.3% against Local + fallback and 27.8% against Pure Local. Among decisive pairs it won 46.2% and 50.0%, respectively. GPT-6 Luna made 36 judge calls per comparison, estimated at $0.016546 and $0.008428. The small synthetic corpus, mixed question types, different judge and adapted search make this a local test of the claimed direction. The fact lookup subset showed no DRIFT wins. `modern-pairs.json` stores both decisions and costs.

### Four-way routing

The rubric accepts DRIFT as another viable route for Q09, Q12, Q15, Q16, Q17 and Q18. Its previous three-mode decisions remain available for historical runs. The models saw only the question. Each derived row combines a fresh routing decision with the matching answer checkpoint, so its combined elapsed time is a sum of two measurements.

| Router | Standard / Local / Global / DRIFT | Acceptable | Source Recall | Correctness | Combined input / output tokens | Combined estimated cost |
|---|---:|---:|---:|---:|---:|---:|
| Auto | 4 / 13 / 1 / 0 | 15/18 | .694 | .678 | 42,682 / 3,237 | $0.006756 |
| Cost-aware | 11 / 5 / 2 / 0 | 14/18 | .593 | .672 | 34,666 / 3,391 | $0.005680 |

Routing itself cost $0.000443 and $0.000530, respectively. Auto remains the production default because it found more expected documents and accepted routes. Neither variant chose DRIFT on the fixed set. In a separate live Chat probe, Auto chose DRIFT for an overview of receipt versus operational completion that required following named exceptions across archive, onboarding and incident handling. Three follow-ups yielded nine cited sources. A direct archive vendor lookup selected Local. `golden-routing.json` and `live-auto-chat.json` preserve the distinct measurement scopes.

### DRIFT cost decomposition

The fresh 18-question run made 18 selector, 17 primer, 22 refinement and 18 final calls. It performed 22 Local follow-ups and no Standard evidence fallbacks. The measured $0.014320 application estimate is below Global's $0.015768 despite more calls and input tokens. DRIFT's 84,529 cache-read tokens covered about half of its input, while it created 73,749 cache tokens. At uniform full token rates its estimate would be $0.020084.

For the separate live Q12 probe, Cloud readback identified $0.00006305 for selection, $0.00034493 for the primer, $0.00028393 for the follow-up refinement and $0.00037755 for final generation. The 101 embedding tokens add $0.00000202, totaling $0.00107147 at full recorded precision. These are estimated charges for this one live request. `drift-phase-cost-Q12.json` preserves its phase usage and trace binding.

### Langfuse readback

The Cloud API returned 18 saved experiment items for each marked replay: DRIFT `34e9d649ca1ee1c0`, PPR `f9ab6cd0f277eb0b` and Hybrid `00705dbe2abc4379`. Separate live traces confirmed selection, primer, Local follow-up, refinement and the answer for DRIFT `a3d8ca708b8e7985`, anchors, projection, PageRank and evidence for PPR `ecf80bb42d467fc5`, and both retrieval branches, shared evidence and one final answer for Hybrid `ce8493e91bb1b02c`. All three live traces included DeepEval. An additional live DRIFT trace recorded a run that ended before follow-up. The local `cloud-verified.json` records the SDK readback. The replay items carry their original scores and identity.

### Part 6 reproduction

With the seed indexes ready, run the five standalone modes first. Run the fixed Local–Global hybrid and the paired and routing controls from the same directory.

```powershell
docker compose exec -T backend python -m app.benchmark modern --output /app/evaluation/results/part6-modern --modes standard local-graph global-graph drift ppr
docker compose exec -T backend python -m app.benchmark modern --output /app/evaluation/results/part6-modern --modes pure-local hybrid
docker compose exec -T backend python -m app.benchmark modern-routing --output /app/evaluation/results/part6-modern
docker compose exec -T backend python -m app.benchmark modern-pairs --output /app/evaluation/results/part6-modern
```

## Feedback 4 · Synthesis Golden Set

### Part 5 reproduction

Run the synthesis comparison after synchronizing the seed indexes. The first command uses the three historical main modes. The next commands run optional reranking, pure Local, selector and derived routing controls.

```powershell
docker compose exec -T backend python -m app.benchmark golden --output /app/evaluation/results/part5-synthesis
docker compose exec -T backend python -m app.benchmark golden --output /app/evaluation/results/part5-synthesis --modes standard-rerank pure-local
docker compose exec -T backend python -m app.benchmark golden --output /app/evaluation/results/part5-selectors --modes global-static global-dynamic global-hierarchical
docker compose exec -T backend python -m app.benchmark golden-routing --output /app/evaluation/results/part5-synthesis
```

Simple dynamic is the default. Set `GLOBAL_REPORT_SELECTION` to `static`, `dynamic` or `hierarchical` to override it. The optional [reranker](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1) scores the same 12 Qdrant candidates on CPU and keeps four. Its files are cached under the ignored `evaluation/results/reranker/` directory.

With [Langfuse configured](rag_graphrag_architecture.md#langfuse-cloud-setup), use the following command to replay completed checkpoints. It labels the replay, and Cloud visibility can be checked in **Experiments**.

```powershell
docker compose exec -T backend python -m app.benchmark golden --output /app/evaluation/results/part5-synthesis --export-experiment
```

Current Golden Set SHA-256 `218b5041f62c2d34388525b52f63625ec95b1aedb8bdcf0a73f29e5c811322f0`. Q01–Q08 and Q13–Q16 retain their definitions. The six synthesis questions cover recovery and reconciliation, delivery and technical acceptance, safe retries, governance across policies, archive handoff and evidence of onboarding completion. The earlier 18-question definitions remain available separately. [Current questions](questions.json) · [Archived questions](questions.part5-v1.json)

The old system was measured on the new questions before migration. The matched seed has 34 documents, 170 vector passages and 74 graph chunks. The production graph snapshot is `64e1993a8844bfed2fb34a8edb8f08612752a69f52c3f70ae964eca9615ac7a2`. References and routing rules were fixed before measurement. Judge and generator were GPT-6 Luna. Exact-replay rows retain the originally measured configuration in the checkpoint.

### Schema, Free and entity resolution

| Mode | Entity occurrences | Relationship occurrences | Exact→normalized entities | Unique directed facts | Isolated | Components | Roots / singleton roots | Depth | Root modularity | Extraction input / output | Full-rate estimate |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Schema | 152 | 36 | 59→59 | 32 | 28/59 | 29 | 33/28 | 1 | 0.607 | 46,425 / 28,924 | $0.01910 |
| Free | 1106 | 601 | 985→983 | 595 | 156/983 | 398 | 402/156 | 2 | 0.973 | 40,031 / 174,452 | $0.09123 |

Schema reused all 74 archived successful outputs. Free completed the same 74 chunks at the 4,000-token cap after five truncated replies across the initial and retry attempts. Successful Free requests sum to 1,519 seconds of per-call work. Schema's archived requests sum to 287 seconds. The price column uses successful reported tokens and the recorded rates. Free's full spend including unrecorded unsuccessful attempts is unknown.

The simple undirected density was .01870 for Schema and .00123 for guarded Free, with maximum degree 5 and 11 respectively. Free used 380 normalized entity types and 277 distinct relationship kinds in the guarded graph. Degree histograms are archived. A seed-42 equal sample of 18 accepted relationships per mode was checked against the original documents. Schema supported 18/18. Free supported 13/18 directly, four lost a conditional or future qualifier, and one assigned the action to the object rather than the actor. For example, staff should bring prepared bundles to the desk, and a technical check was scheduled before station three could join training. Free restored useful access, review and retention evidence while producing many generic keys such as `Document`, `Record` and `Business document`. Its largest connected component contained 144 entities versus Schema's 31. Absolute singleton roots grew from 28 to 156, although their share fell from 85% to 39%. The largest Schema community connected Procurement, Beacon and Bridge North through supplier and incident facts. The largest Free root covered 40 entities spanning access policy, deployment, alerts and finance controls, with several generic process nodes. Modularity measures partition structure within each graph.

Normalized exact comparison preserves 152 entity and 36 relationship proof occurrences in Schema and 1,106/595 in Free. Six malformed Free edges had identical endpoints after resolution. The final builder discards those links, while the original extracted records and source quotes remain in the measurement archive. The added normalization merged two Free case variants, including `Team` vs `team`, and normalized case and separators in relationship names. Both the original and revised keys keep Atlas Archive separate from Atlas, Bridge North from Bridge, ClearID Audit from ClearID, and Nóra Váradi from Nóra Varga. Labels such as `Record` and `Document` remain ambiguous. Fuzzy and embedding similarity can nominate related labels or near names, while identity needs stronger evidence. The application uses deterministic resolution and preserves distinct directions, kinds and source quotes. [Neo4j resolver options](https://neo4j.com/docs/neo4j-graphrag-python/current/api.html)

Schema remains the default. With the same first expanded report policy, the original 601-edge Free Global control had higher Correctness (.606 vs .344) and higher query cost ($.135957 vs $.011478), along with weaker sampled relation support. The final facts-first Schema reports reached .628 using the simple selector. Free remains opt-in. The original control generated 448 reports in 453 calls with 275,486 input and 75,058 output tokens in 235 s. The guarded graph has 446 reports at three levels. A replay with the same report policy generated only 12 reports and reused 434 cache entries. The guarded Free Global recheck retained correctness 1.0 and .8 on Q02 and Q16. Q18 rose from .5 to .6. These three live probes cover the access case and questions affected by Bridge North content, with generation variation included. Schema has 36 reports at two levels, generated in 36 calls with 32,838 input and 7,573 output tokens in 28 s. Full-rate generation estimates were $0.06508 for Free and $0.00707 for Schema. Production reused all 36 verified report cache records.

The matched 18-question extraction comparison used the same Golden Set, generator, judge and code identity. Local used Standard fallback and is independent of reports. Both Global runs used simple dynamic selection and the first passage-enriched report policy. The Free control used the original 601-edge graph. The later 595-edge graph was checked on Q02, Q16 and Q18.

| Graph and search | Correctness | Source Recall | Full judge grades / 18 | Partial evidence / abstentions | App LLM calls | Input / output | App estimate |
|---|---:|---:|---:|---:|---:|---:|---:|
| Schema Local + fallback | .694 | .731 | 6 | 7 / 0 | 25 | 42,906 / 2,613 | $0.005008 |
| Free Local + fallback | .700 | .694 | 6 | 9 / 0 | 19 | 50,710 / 2,794 | $0.007743 |
| Schema Global dynamic | .344 | .380 | 1 | 5 / 9 | 64 | 120,699 / 7,756 | $0.011478 |
| Free Global dynamic | .606 | .593 | 4 | 6 / 4 | 198 | 1,008,182 / 23,245 | $0.135957 |

All four runs scored Correctness for all 18 questions. Partial evidence counts use retrieval status. Full grades count answers with judge score 1.0. The matched Schema report build used 31,102 input and 7,560 output tokens (full-rate estimate $0.006890). The original Free build cost $0.065078 at full rates. The guarded Free update used 12,927 input and 2,912 output tokens for its 12 new calls (full-rate estimate $0.002749). Production's later facts-first Schema report policy is a separate control.

### Source passages and Global selectors

In the quote-only Schema index, Q02's source policy was cited but its two limits were missing. The first expanded input included the exact 30-day and 5-day limits. The report still focused on vendor monitoring. Prioritizing the graph facts before the original passages recovered both limits and cited the policy within the same 2,400-token input and 700-token generation limits. On Q02, the old Global abstained and all three final variants answered both numbers. The final reports retain supplier annual and quarterly review and the 24-month and 12-month retention periods. On the archived numeric Q12, all final variants cite all three reference documents. Static and simple dynamic scored .800. The same selected retention report contained the 12-month value in all three trials. All positive Map parts fitted. The value was missing from the static and simple Map parts that reached Reduce. The hierarchical Map retained it and the answer scored 1.000. This single result includes Map generation variation. The final synthesis Q12 asks a separate lifecycle question.

All 36 old report titles, IDs and summaries matched the archived quote-only build. That build used 15,218 input and 3,381 output tokens ($0.00321 at full rates). The final build used 32,838 and 7,573 ($0.00707), an increase of $0.00386 for this seed index. The earlier build was sequential. The newer build batches independent reports within each level, so the two wall times also reflect different concurrency.

We compared correctness, reference coverage and critical fact loss before using latency and token cost to select the default. All rows below used the same final Schema graph and reports. The selector and judge each ran live.

| Selector | Source Recall | Correctness | Synthesis correctness | Original Faithfulness | Full / abstained | Selector / Map / Reduce calls | Input / output | Usage-based estimate | Uncached baseline | Mean s |
|---|---|---|---|---|---|---|---|---|---|---|
| Static | 0.759 | 0.528 | 0.583 | 0.926 | 2/2 | 0 / 594 / 16 | 229,335 / 20,035 | $0.033014 | $0.032951 | 22.59 |
| Simple dynamic | 0.602 | 0.628 | 0.500 | 0.949 | 4/2 | 18 / 32 / 17 | 112,714 / 7,065 | $0.015328 | $0.014804 | 14.77 |
| Hierarchical dynamic | 0.537 | 0.628 | 0.567 | 0.953 | 4/3 | 22 / 43 / 15 | 122,562 / 7,536 | $0.009793 | $0.016024 | 16.58 |

The simple selector retains more references than hierarchy at tied overall correctness and needs fewer calls, tokens and seconds. Hierarchy helps a subset of synthesis questions and produces the complete numeric Q12 answer. Static retains more reference documents while its judge rated fewer answers fully correct. The simple selector replaced static in production. The app estimates include Selector, Map and Reduce. All calls used GPT-6 Luna. Its per-million rates were $0.10 for ordinary input, $0.01 for a cache read, $0.125 for a cache write and $0.50 for output. Simple dynamic recorded 14,894 read tokens and 74,588 write tokens. The read discount was $0.00134046 and the write premium was $0.00186470. Its net $0.00052424 premium explains the cost above the uncached baseline. Hierarchical dynamic recorded 74,588 read and 19,280 write tokens. Its net cache discount was $0.00623092. DeepEval was separate at $0.040348 for simple dynamic and $0.037816 for hierarchical. Static had incomplete judge usage. [OpenAI pricing](https://developers.openai.com/api/docs/models/gpt-6-luna)

The full selector checkpoints aggregate usage per question and model. They keep separate phase call counts. For an independent check, the existing live Cloud traces give phase estimates (Selector / Map / Reduce / DeepEval): Q02 $0.00005704 / $0.00009990 / $0.00006230 / $0.00146340 and synthesis Q12 $0.00006155 / $0.00048790 / $0.00022220 / $0.00383060. Those probes have separate requests and cache behavior. See the checkpoints for selector candidate counts and per-question exclusions.

### Final comparison and controls

| Mode | Source Recall | Context Recall | Context Precision | Context Relevancy | MRR@4 | NDCG@4 |
|---|---|---|---|---|---|---|
| Standard | 0.528 | 0.407 | 0.610 | 0.197 | 0.574 | 0.499 |
| Local + fallback | 0.731 | 0.570 | 0.487 | 0.167 | 0.528 | 0.451 |
| Global | 0.602 | 0.394 | 0.941 | 0.988 | — | — |
| Pure Local | 0.676 | 0.501 | 0.365 | 0.095 | 0.426 | 0.353 |
| Standard + reranking | 0.667 | 0.613 | 0.716 | 0.297 | 0.741 | 0.652 |

| Mode | Faithfulness | Answer Relevancy | Correctness | Original Faithfulness | Full / 18 |
|---|---|---|---|---|---|
| Standard | 0.980 | 0.951 | 0.617 | — | 6 |
| Local + fallback | 1.000 | 0.991 | 0.694 | — | 6 |
| Global | 0.990 | 0.962 | 0.628 | 0.949 | 4 |
| Pure Local | 0.972 | 0.986 | 0.522 | — | 3 |
| Standard + reranking | 0.967 | 0.984 | 0.672 | — | 3 |

| Mode | Mean s | App calls | Input / output | App estimate USD | Judge calls | Judge estimate USD |
|---|---|---|---|---|---|---|
| Standard | 5.31 | 18 | 8,656 / 2,793 | 0.002280 | 305 | — |
| Local + fallback | 8.13 | 25 | 42,906 / 2,613 | 0.005008 | 737 | — |
| Global | 14.77 | 67 | 112,714 / 7,065 | 0.015328 | 319 | 0.040348 |
| Pure Local | 3.76 | 18 | 39,496 / 2,243 | 0.003819 | 951 | — |
| Standard + reranking | 3.76 | 18 | 8,295 / 2,807 | 0.002251 | 306 | 0.042371 |

| Mode | Fact lookup | Multi-hop | Synthesis |
|---|---|---|---|
| Standard | 0.833 / 0.833 / 0.800 | 0.611 / 0.389 / 0.583 | 0.139 / 0.000 / 0.467 |
| Local + fallback | 0.833 / 0.833 / 0.833 | 0.750 / 0.694 / 0.733 | 0.611 / 0.183 / 0.517 |
| Global | 0.833 / 0.800 / 0.800 | 0.556 / 0.250 / 0.583 | 0.417 / 0.200 / 0.500 |
| Pure Local | 0.500 / 0.500 / 0.333 | 0.861 / 0.861 / 0.733 | 0.667 / 0.142 / 0.500 |
| Standard + reranking | 0.833 / 0.833 / 0.733 | 0.750 / 0.722 / 0.717 | 0.417 / 0.283 / 0.567 |

Category cells show Source Recall / Contextual Recall / Answer Correctness. Scores average available observations. A missing score stays unavailable, and a partial usage record leaves total judge cost unknown. Standard reuses the matched new-question answers from the pre-migration run because the vector pipeline, model and corpus remained identical. The Local rows were measured on the unified Schema graph. Non-fallback Pure Local comparisons reuse identical answers and contexts. Reranking reused the Standard candidate lists and ran a fresh generator and judge after changing the order. The final reranking inference totaled 6.61 seconds for 18 pairs of retrieval conditions, with a separate 0.60-second model load. Mean correctness rose and the number of full grades fell from 6 to 3. Reranking stays optional. The historical AI-assisted review remains attached to the archived set.

The pre-migration search on the same questions measured Correctness .617 Standard, .661 Local and .378 Global. Expanded original context and the new selector help different stages. The first expanded-report static run scored .361 and retained no useful answer to Q02. The final facts-first static run scored .528. Simple dynamic reached .628 on that same final report set. Overall synthesis remains difficult. Some relevant sources are lost during selection or their details are lost during Reduce. The Golden Set and judge sample a small synthetic task.

### Routing and reproduction

The live Auto router chose 5 Standard, 12 Local and 1 Global routes, with 15/18 matches. Its derived answers scored .672 and cost `$0.005965` over 44,509 reported tokens. Cost-aware Auto chose 9 Standard, 6 Local and 3 Global routes, with 14/18 matches, .678 correctness and `$0.007261` over 48,963 tokens. The default router stays in place. Cost-aware is faster in this reconstruction, with a higher estimated cost and one fewer matched route. Only the routing calls are fresh in this comparison. The earlier rubric treated several enumerations as exclusively Global. The new rubric permits suitable alternate modes and binds each decision to the exact question wording.

The Multi-step checkpoint in `multi-step-recovered/` completed and judged 18/18 on the synthesis Golden Set with the recorded pipeline fingerprint `da38e515…`. Six scores of 1, two partial scores (.6 and .9), and ten evidence-based abstentions with score 0 give 7.5 / 18 = .417. The run used 62 application calls and an estimated $0.004518. The earlier interrupted `paired-controls/` checkpoint is separate and contains technical failures. The CLI now closes its owned HTTP client before the portal loop exits. The three recorded Golden Set comparisons were replayed in Langfuse and all 54 items were confirmed by readback. Eight separate live traces confirmed retrieval, graph expansion, routing, fallback, reranking, Global selection and Map–Reduce, and DeepEval.

The raw comparison artifacts are under `evaluation/results/feedback4/`, with `baseline/`, `final/`, `final-controls/`, `numeric-regression/`, `free/` and `semantic-review.json`. The named scopes identify actual calls, replay and source reviews separately. [Benchmark](../backend/app/benchmark.py) · [Architecture](rag_graphrag_architecture.md)

## Part 5 · 18-question Golden Set

The canonical Golden Set SHA-256 is `6e8c9cafb935de3a37cd364dfac7a7f7aeec55fd9f13f9230454c62b6ffe2591`. Q01–Q12 retain their original definitions. Q13–Q18 add two reference-checked items per category. All runs used the 34-document seed, 170 vector passages, the 1300/130 knowledge graph and its 33 root reports. The checkpoint records the exact corpus and graph fingerprints, report cut, prompts/settings fingerprint and the DeepEval 4.3.6 configuration. Both the generator and judge used `gpt-6-luna`. [Questions and references](questions.part5-v1.json)

### Retrieval

| Mode | Source Recall | Contextual Recall | Contextual Precision | Contextual Relevancy | MRR@4 | NDCG@4 |
|---|---:|---:|---:|---:|---:|---:|
| Standard | .639 | .509 | .586 | .231 | .713 | .634 |
| Local + fallback | .778 | .676 | .452 | .168 | .542 | .493 |
| Global | .500 | .436 | .769 | .963 | — | — |
| Standard + reranking | .704 | .669 | .804 | .238 | .917 | .764 |

### Generation

| Mode | Faithfulness | Answer Relevancy | Answer Correctness | Original Source Faithfulness | Full by judge / 18 |
|---|---:|---:|---:|---:|---:|
| Standard | .986 | .958 | .594 | — | 6 |
| Local + fallback | .980 | .989 | .728 | — | 6 |
| Global | .981 | .972 | .433 | .993 | 1 |
| Standard + reranking | .986 | .973 | .683 | — | 4 |

Global had usable Reduce context for 13/18 questions. Its three contextual metrics and two faithfulness scores average those 13 observations. Answer Relevancy and Correctness include all 18 answers. No document-ranking metric applies to Global's Map ranking. Source Recall uses distinct retrieved reference documents even where the final answer cites fewer sources. A full grade here means 1.00 from the fixed G-Eval rubric. It differs from the content grading used in Part 4.

| Mode | Fact lookup | Multi-hop | Portfolio |
|---|---|---|---|
| Standard | .833 / .833 / .800 | .611 / .389 / .533 | .472 / .306 / .450 |
| Local + fallback | .833 / .833 / .817 | .750 / .694 / .800 | .750 / .500 / .567 |
| Global | .333 / .333 / .283 | .694 / .361 / .683 | .472 / .625 / .333 |
| Standard + reranking | .833 / .833 / .800 | .750 / .833 / .717 | .528 / .339 / .533 |

Each cell gives **Source Recall / Contextual Recall / Answer Correctness**. Local with fallback had the highest average correctness in all three categories. For facts the advantage over Standard was .017. Four fact questions used vector fallback. Local's multi-hop advantage aligned with stronger retrieval. Global had Reduce context for four of six portfolio questions. Those four contexts had higher mean Contextual Recall than Local's six, while Global's mean correctness over all six questions was lower. Both Global and Local faithfulness averages were near one. Global correctness was .433 overall. Q04 faithfully paraphrased the wrong event duration, so checking entailment against a cited passage could not detect the wrong event by itself.

The pure Local control reused the 12 exact non-fallback answers and freshly reran only Q02, Q04, Q13, Q14, Q15 and Q17. Pure Local scored .704 Source Recall and .506 Correctness, with four full answers. Local with fallback scored .778 and .728, with six full answers. Application cost rose from $0.004453 to $0.006663. Q14's pure-Local Contextual Precision exceeded the judge output limit twice, leaving that score unavailable. Its other metrics were scored. The pure-Local judge's complete cost is unknown because the provider did not return usage for the truncated calls.

### Cost and reranking

| Mode | Mean response s | App calls | App input / output | Embedding calls / tokens | App estimate | Judge calls | Judge input / output | Judge estimate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Standard | 11.41 | 18 | 8,801 / 2,496 | 18 / 863 | $0.002145 | 306 | 196,712 / 42,306 | $0.041146 |
| Local + fallback | 8.04 | 24 | 42,718 / 2,751 | 24 / 1,216 | $0.006663 | 744 | 584,954 / 109,778 | $0.118345 |
| Global | 9.50 | 607 | 163,451 / 15,586 | 0 / 0 | $0.024138 | 278 | 151,260 / 25,068 | $0.027975 |
| Standard + reranking | 11.96 | 18 | 8,510 / 2,966 | 18 / 863, shared | $0.002351 | 306 | 196,380 / 42,083 | $0.041033 |

The app and judge estimates use OpenAI's short-context Standard prices checked on 2026-12-01, in USD per million tokens. Luna input $0.10, cache read $0.01, cache write $0.125 and output $0.50. Embeddings $0.02. Estimates use the provider's recorded usage. Local cache hits make no new API call. Provider cache tokens are charged at the appropriate rate. Concurrent request times include provider and database latency. Local ran 132 vector index searches and 108 graph queries. Global used 594 Maps plus 13 Reduces and 18 report queries. [Chat tariff](https://developers.openai.com/api/docs/models/gpt-6-luna) · [Embedding tariff](https://developers.openai.com/api/docs/models/text-embedding-3-small)

The existing graph and community index were reused. The earlier index build used one embedding batch of 1,868 tokens for changed entities and 36 report calls with 15,218/3,381 tokens. At the stated full input/output rates this is about $0.00325, excluding original extraction and the initial vector index. This one-time cost is separate from the current evaluations.

Reranking reused exactly 216 Standard candidates and changed the final four-chunk order on all 18 questions. The cold process loaded cached weights in 1.05 s and used 18.99 s of CPU inference across 18 questions. Including the shared retrieval time made mean rerank and baseline latency comparable. The model assets occupy about 136 MB, with roughly 517 MB additional process RSS in a Windows probe. Average correctness improved chiefly on multi-hop questions (.533 → .717). Full marks dropped from six to four even as average correctness rose. This supports an optional control for harder questions. It leaves the production Standard policy unchanged.

### Cost-aware routing

Both prompts made 18 new decisions before comparing them with the preset accepted routes. They received the question text. For quality, latency and full-path cost, each decision was joined to the exact saved answer of its selected search mode. These path totals are derived. The only fresh calls in this comparison were the routers.

| Router | Standard / Local / Global | Accepted choices | Correctness | Full / 18 | Derived mean s | Derived input / output | Derived app estimate |
|---|---|---:|---:|---:|---:|---:|---:|
| Current Auto | 6 / 11 / 1 | 10/18 | .694 | 5 | 9.70 | 41,847 / 3,811 | $0.006747 |
| Cost-aware control | 9 / 4 / 5 | 13/18 | .628 | 6 | 11.28 | 66,980 / 7,084 | $0.010486 |

The control more often followed the preset routes, yet it called Global more often and cost an estimated 55% more. On Q10, choosing Global instead of Local increased correctness from .60 to .80 at about $0.00148 additional estimated cost. On Q12 and Q18, the more expensive route abstained. On Q05, replacing Local with Standard cut the grade from 1.00 to .40. The production Auto policy remains the original one. Separate live API probes verified routing and search end to end on Q01 for Auto and Q05 for the cost-aware control. Both selected Local. [Golden Set](questions.json)

### AI-assisted reference review

The ten-answer sample used document evidence and the actual prompt context to grade five complete, two partial, two abstaining and one materially incorrect answer. The score was fixed before reading each judge record. The reference anchors were 0 for no useful correct facts, .25 for mostly wrong, .50 for partial, .75 for substantially complete with an important omission and 1 for complete and supported. This was an AI-assisted review. A human review has yet to run.

| Mode and ID | Reference | Judge | Main finding |
|---|---:|---:|---|
| Standard Q01 | 1 | 1 | Name and target date supported |
| Standard Q14 | 1 | 1 | Fourth working day supported |
| Local fallback Q04 | .75 | .90 | Correct 35 minutes and events, missed reconciliation exclusion |
| Local Q05 | 1 | 1 | Full ClearID → Bridge → lead → department chain |
| Local Q12 | 1 | 1 | All policy periods and triggers present |
| Local fallback Q15 | 0 | .70 | Abstained without any requested fact |
| Global Q02 | 0 | 0 | Abstained with no usable Map evidence |
| Global Q04 | 0 | .20 | Cited September's 42-minute outage for the October rehearsal |
| Global Q06 | 1 | .90 | Correct chain, judge demanded additional specificity |
| Global Q11 | .50 | .60 | Three correctly scoped incident causes, three incomplete or missing |

Mean absolute difference was **.125** with **9/10** agreement on the strict full/not-full decision. Q15 was the widest discrepancy. The judge rewarded safe abstention despite the reference rubric requiring useful facts. Both faithfulness scores for Global Q04 were 1.00 because the cited event really lasted 42 minutes. A valid citation still has to support the event and question under review. A small synthetic corpus cannot establish general ranking or routing accuracy. The bilingual setup, the model's handling of legal names and its preference for safe wording may influence the judge.

Reproduce the full comparison with `docker compose exec -T backend python -m app.benchmark golden --output /app/evaluation/results/part5-golden`. Checkpoints store actual generator contexts and rubric reasons under the ignored `evaluation/results/part5-golden/` directory. Only identical saved inputs can resume. Langfuse Cloud visibility remains pending project keys. [Setup and controls](../README.md#part-5--evaluation--observability)

## Previous 12-question results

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

**C · Static and dynamic selection.** On all 12 questions the dynamic selector chose 24 reports across queries versus 408 for static level 0. Including selector calls, projected logical calls fell from 418 to 46, tokens from 105,494/10,651 to 33,435/3,219 and full-rate cost from $0.01587 to $0.00495. Coverage fell from 69.4% to 66.7% while full answers rose from 3/12 to 5/12. The selector removed distractors on Q01 and Q03 but lost two incident causes on Q11. The actual extra work was 12 selectors and six Reduces with saved Maps. The 5.31 s mean wall time includes replay. The static level-0 run was the production reference for this historical experiment.

## Reproduction and limits

From the repository root, activate the project virtual environment. For model calls, configure the provider, populated seed indexes and existing `EXTRACTION_CACHE_DIR`. The statistics command reads the extraction archive for the configured graph profile. The chunk replay uses saved replies. Local score measurements and a new Part 4 comparison can make paid calls.

```powershell
$env:PYTHONPATH = 'backend'
python -m app.benchmark part4-stats --seed-dir data/seed --archive evaluation/results/feedback3-chunks-1300.json
python -m app.benchmark chunk-sizes --seed-dir data/seed --output evaluation/results --replay-only
python -m app.benchmark local-evidence --seed-dir data/seed --questions evaluation/questions.json --output evaluation/results
python -m app.benchmark static-global --seed-dir data/seed --questions evaluation/questions.json --output evaluation/results
```

Use the archived questions and matching reports for historical Part 4. The command checkpoints answers, phase timings and Map results, and supports `--answers PATH` for compatible saved Standard and Local answers.

```powershell
python -m app.benchmark part4 --seed-dir data/seed --questions evaluation/questions.part5-v1.json --output evaluation/results/part4-1300 --archive evaluation/results/feedback3-chunks-1300.json
```

For the 2,600-character control, select its matching reports and extraction archive `feedback3-chunks-2600.json` and a separate output directory. The 650-character control requires its own isolated graph and `extraction.json`.

The 1300-profile checkpoints are `production-1300-index.json`, `local-evidence-64e1993a8844.json` and `static-global-64e1993a8844.json`. Local evidence trials preserve answer hashes and the per-question content review. Static Global retains each structured Map reply, the report identity, selection and Reduce cost. The alternative prompt and trial are recorded under `1300-map-matching-pilot.json` and `matching-control-1300/`. For the historical `feedback3-local` scoring replay, point the backend at the matching graph snapshot and chunk profile. On resume, the Local benchmark reruns retrieval for each score using the saved query vectors. It checks the context, sources, subgraph, retrieval diagnostics and search counts against the checkpoint before reusing an answer. Changed inputs or retrieval require a separate output directory. `feedback3-chunks-*.json` contains the separate extraction checkpoints. `feedback3-local-baseline.json` preserves the old and new graph contexts for the same query vectors. `feedback3-answers-*.json` stores per-snapshot contexts, answers and costs. `feedback3-content-review.json` records per-question grades and exact answer hashes. `feedback3-global-2600.json`, `feedback3-routing.json`, `feedback3-multistep.json` and `feedback3-index-2600.json` preserve the final measured runs.

Local run artifacts under `evaluation/results/` retain raw evidence separately from this report. `extraction.json` contains the validated occurrences, `context-controlled.json` the fixed-vector comparisons and `final-evaluation/evaluation.json` the Nov 28 Compose answers. `part4.json` holds the 36 direct answers, 12 routes, 456 distinct Map results and controlled experiments. `part4-index.json` and `part4-live-smoke.json` record the original report build and matched API costs. [Benchmark implementation](../backend/app/benchmark.py) · [Evaluation implementation](../backend/app/evaluation.py)

The schema, synthetic corpus, 12 questions and review rubric constrain every quality claim. Exact quotations establish provenance. An assessor must still check whether the cited text entails the claim, whether every requested fact is present, and whether an alternative source covers the same fact. Across different graphs even a higher modularity score can reflect changed graph density or isolated components.
