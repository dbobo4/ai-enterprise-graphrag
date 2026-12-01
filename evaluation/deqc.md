# DEQC — Distribution-Guided Extraction Quality Control

Author: Adam Kovacs

**EXPERIMENTAL / NOT INTEGRATED**

Reviewing every extraction with a language model adds cost to every chunk. Density ranks unusually small or large outputs. Two equally dense outputs can contain very different types of claims. DEQC keeps both count and composition information and uses statistical surprise to choose a review sample. The source check determines whether an extraction needs a correction.

The statistic selects chunks, the Judge diagnoses problems, and the evidence and claim gates check proposed edits. At matched review budgets, DEQC found more errors than density or random selection in both source audits. Automatic correction remained unreliable.

## Walkthrough: four chunks of 100 tokens

This synthetic example uses three entity types and two directed relations.

```mermaid
flowchart LR
    P[PERSON] -->|WORKS_AT| O[ORG]
    O -->|LOCATED_IN| G[GEO]
    style P fill:#3977b8,color:#fff
    style O fill:#cc7b25,color:#fff
    style G fill:#328668,color:#fff
```

In chunk 1, Anna and Csilla work at Google. Béla and Dániel work at Microsoft. Google is located in California and Microsoft in Washington. That gives four people, two organizations, two places and six directed claims. Chunks 2 and 3 have the same count pattern. Chunk 4 has two people working at one organization in one place, so its counts are half as large.

![Four schematic chunk graphs, expected and observed relation counts, the Generalized KL curve and all four leave-one-out scores](figures/deqc-walkthrough.svg)

### 1. Count three representations

| Chunk | Tokens | E: PERSON, ORG, GEO | R: WORKS_AT, LOCATED_IN | T: typed directed claims |
|---|---:|---|---|---|
| 1 | 100 | [4, 2, 2] | [4, 2] | [4, 2] |
| 2 | 100 | [4, 2, 2] | [4, 2] | [4, 2] |
| 3 | 100 | [4, 2, 2] | [4, 2] | [4, 2] |
| 4 | 100 | [2, 1, 1] | [2, 1] | [2, 1] |

E counts distinct entities **within the chunk**. R counts distinct directed claims by relation name. T counts them by full structure, such as PERSON–WORKS_AT–ORG and ORG–LOCATED_IN–GEO. Multiple proofs for the same entity or claim count once.

### 2. Estimate a reference without the current chunk

Let $L_i$ be chunk $i$'s token length and $n_{ij}$ its count of type $j$. Estimate each type's rate from **the other chunks**, then scale it to the current chunk's length.

$$
\lambda_{-i,j}=\frac{\sum_{h\ne i}n_{hj}+\alpha}{\sum_{h\ne i}L_h},
\qquad
\mu_{ij}=L_i\lambda_{-i,j}.
$$

The pseudocount $\alpha$ smooths types missing from the reference. The measured experiments use $\alpha=0.1$. This walkthrough uses **$\alpha=0$** to keep the arithmetic visible.

For chunk 4, the other chunks contain 12 WORKS_AT and 6 LOCATED_IN claims in 300 tokens. Their rates are $12/300=0.04$ and $6/300=0.02$ per token. A 100-token chunk therefore expects $\mu_R=[4,2]$. A 200-token chunk with the same reference would expect $200\times0.04=8$ WORKS_AT claims. Length scaling prevents a longer excerpt looking excessive merely because it contains more text.

Chunk 4's entity expectation is $\mu_E=[4,2,2]$. Chunk 1 has a different leave-one-out reference: chunks 2–4 contain $[10,5]$ relation counts in 300 tokens, giving $\mu_R=[10/3,5/3]$. Every chunk receives its own reference.

### 3. Compare observed and expected counts

For one representation, Generalized KL is

$$
D(n,\mu)=\sum_j\left[n_j\ln\frac{n_j}{\mu_j}-n_j+\mu_j\right].
$$

The log is natural. Counts and expectations are not normalized away. For chunk 4's relations:

$$
D_R
=2\ln(2/4)-2+4+1\ln(1/2)-1+2
=0.920558.
$$

The two contributions are $d(2,4)=0.613706$ and $d(1,2)=0.306853$. Matching an expectation gives $d(\mu,\mu)=0$.

Normalized proportions give $q=p=[2/3,1/3]$ and ordinary KL of zero. Generalized KL retains the difference between three observed claims and six expected claims. The source determines whether any claims are actually missing.

| Held-out chunk | D_E | D_R | D_T |
|---|---:|---:|---:|
| 1 | 0.125239 | 0.093929 | 0.093929 |
| 2 | 0.125239 | 0.093929 | 0.093929 |
| 3 | 0.125239 | 0.093929 | 0.093929 |
| 4 | 1.227411 | 0.920558 | 0.920558 |

The first three scores are positive because each reference includes the smaller fourth extraction. Chunk 4's larger score makes it a review candidate. Its source may simply contain fewer relevant facts.

### 4. Separate quantity from composition

Write $N=\sum_jn_j$, $M=\sum_j\mu_j$, $q=n/N$ and $p=\mu/M$. When the totals are positive,

$$
D(n,\mu)=D_{\mathrm{quantity}}+D_{\mathrm{structure}},
$$

$$
D_{\mathrm{quantity}}=N\ln(N/M)-N+M,
\qquad
D_{\mathrm{structure}}=N\,\mathrm{KL}(q\parallel p).
$$

The split follows by substituting $n_j=Nq_j$, $\mu_j=Mp_j$ and $\ln(n_j/\mu_j)=\ln(N/M)+\ln(q_j/p_j)$ into the summed score.

With a fixed expectation of $[4,2]$, these cases isolate the two effects:

| Case | Observed counts | Total N | Quantity | Structure | Generalized KL |
|---|---|---:|---:|---:|---:|
| A: reference pattern | [4, 2] | 6 | 0.0000 | 0.0000 | 0.0000 |
| B: type shift | [2, 4] | 6 | 0.0000 | 1.3863 | 1.3863 |
| C: one type disappears | [6, 0] | 6 | 0.0000 | 2.4328 | 2.4328 |
| D: half the count | [2, 1] | 3 | 0.9206 | 0.0000 | 0.9206 |
| E: twice the count | [8, 4] | 12 | 2.3178 | 0.0000 | 2.3178 |

![Observed type counts beside quantity and structure contributions for five synthetic cases](figures/deqc-quantity-structure.svg)

At a fixed token length and entity count, A, B and C have the same entity-plus-claim density. B and C still have unusual relation composition. D and E have the expected proportions, so normalized KL misses their count difference. The actual density comparator uses distinct entities plus directed claims per 1,000 tokens and reviews both tails.

Zero counts have explicit meanings:

- An observed zero contributes its expectation: $d(0,\mu)=\mu$.
- If every observed count is zero, the structure term is zero and the quantity score is $M$.
- A positive count with zero expectation yields infinity without smoothing.
- If both vectors are zero, the score is zero. A zero reference with positive observations has no reference type proportions.

A naturally sparse excerpt can score highly. A false claim with unchanged type counts can score zero.

### 5. Keep E, R and T separate

Each representation gets its own score and percentile threshold. DEQC selects chunks **strictly above** the E, R or T threshold. The union can exceed 5% at p95.

In both fixed schemas, every relation has one allowed endpoint pair. R and T are a one-to-one relabeling and give equal scores under aligned support and identical smoothing. Free extraction can use one relation name with several endpoint-type pairs and produce different R and T scores.

## From an unusual count to a supported edit

Flagged chunks go through source review before any edit is proposed.

```mermaid
flowchart TD
    A[Initial extraction and original source] --> B[Count E, R and T for each chunk]
    B --> C[Leave-one-out expectations and Generalized KL]
    C --> D{Above any separate percentile threshold?}
    D -->|No| O[Retain original extraction]
    D -->|Yes| E[Judge diagnoses source-grounded problems]
    E --> F[Align diagnosis evidence to a unique original span]
    F --> G[Deterministic Router]
    G -->|Valid| O
    G -->|Uncertain, ambiguous or unsupported| H[Retain original and send for review]
    G -->|Grounded problem| I[One atomic proposal attempt per arm]
    I --> J[Check schema, indices, dependencies and evidence spans]
    J -->|Schema or dependency failure| Q[Reject edit group]
    J -->|Evidence unresolved| H
    J -->|Passed| K[Claim validator checks support against original source]
    K --> L{Adds SUPPORTED and removals CONTRADICTED?}
    L -->|Unsupported| Q
    L -->|Uncertain or unresolved evidence| H
    L -->|Yes| M[Apply only the validated edit group]
    Q --> O
    H --> O
    M --> N[Recompute diagnostic scores with the fixed reference]
    N --> P[Return original facts plus accepted edits]
```

Each measured atomic policy allowed one proposal attempt per eligible case. Rejected or uncertain edits stayed for review. The final offline re-scoring step used the fixed per-case expectations. Claim acceptance depended on the source and schema.

The Judge receives the original source, the extraction and its diagnostics. It identifies a specific omission, unsupported assertion, identity problem or schema problem. The Router keeps valid extractions, sends uncertain or ungrounded diagnoses to review and permits proposals for grounded problems. An added edge requires both endpoints. A replacement groups its removal and addition together.

The mechanical gate checks schema, indices, dependency groups and evidence. The separate claim validator asks whether the **original source entails each claim**. An addition needs SUPPORTED and source evidence. A deletion needs explicit counterevidence and must preserve dependent facts and other original proofs. Rejected or uncertain groups leave the original untouched.

### Align quotes to their original source

A model can flatten an original line break.

```text
Original source:
Scrooge walked
through the door.

Returned quote:
Scrooge walked through the door.
```

A whitespace-only match maps back to the unique original character span **[0, 32)**, with an exclusive end position. The saved proof keeps the original line break. Ambiguous matches stay unresolved.

| Evidence policy | Allowed matching | Saved proof |
|---|---|---|
| A: exact | A unique literal match at valid lexical boundaries | Original source span |
| B: whitespace | A, then whitespace-only differences such as line breaks | Original source span and character positions |
| C: robust | B plus selected Unicode, typography and line-wrap rules. Explicit HTML input has its own rules. | Original source span, positions and matching method |

Whitespace mode preserves words, numbers, punctuation and negation. Robust mode also handles NFC, specified quote and hyphen forms, ligatures and wrapped line breaks. Both require a deterministic match. The claim validator checks what the located passage actually says.

The matcher rejects a quote that drops **not** from “Scrooge did not walk through the door.” A literal quote of the complete sentence passes provenance. Its negation contradicts the positive claim that Scrooge walked through the door.

## Measured results

### Error selection at a fixed review budget

GPT-6 Luna extracted typed claims from 650-character chunks with 65-character overlap. HelioWorks used the business schema across 170 chunks and 11,393 o200k tokens. The literary corpus used Character, Place, Event and Object across 329 chunks and 40,370 o200k tokens from the five narrative staves of *A Christmas Carol*. [Project Gutenberg ebook 24022 mirror](https://gutenberg.pglaf.org/cache/epub/24022/pg24022.txt)

DEQC used a pseudocount of 0.1 and took the union of chunks strictly above each p95 threshold. Density reviewed both tails of distinct entities plus directed claims per 1,000 tokens, giving an odd extra slot to the low tail. Random used seed 42. All three policies received the same number of chunks within each corpus.

AI reviewers checked the source and frozen extraction with selector scores and Judge decisions withheld. The HelioWorks audit covered 42 distinct selected chunks and 17 outside-union controls. It labeled 18 errors, 36 clean cases and 5 uncertain cases. The Carol audit labeled 57 errors, 35 clean cases and 12 uncertain cases across 104 chunks, including outside-union controls. Precision excludes uncertain cases. Audit recall divides confirmed errors found by all confirmed errors in that audit sample. These labels came from AI source review. Human ground truth and full-sample reviewer agreement were unavailable.

![Confirmed source-audit errors found by density, DEQC and random at matched review budgets within each corpus](figures/deqc-selection-audits.svg)

| Source audit | DEQC hits / precision / audit recall | Density hits / precision / audit recall | Random hits / precision / audit recall |
|---|---|---|---|
| HelioWorks, 59 cases | 11/17 · 68.8% · 61.1% | 6/17 · 37.5% · 33.3% | 4/17 · 28.6% · 22.2% |
| A Christmas Carol, 104 cases | 20/30 · 76.9% · 35.1% | 16/30 · 59.3% · 28.1% | 18/30 · 66.7% · 31.6% |

In HelioWorks, DEQC caught a Project Beacon excerpt that omitted the named Procurement team. Both DEQC and density missed an Atlas Archive excerpt with a missing AFFECTS claim.

| Schema-guided extraction | p95 E / R / T thresholds | p95 union |
|---|---:|---:|
| HelioWorks | 3.9387 / 3.5287 / 3.5287 | 17/170 |
| A Christmas Carol | 4.02649 / 4.93260 / 4.93260 | 30/329 |

In the HelioWorks p95 comparison, each signal flagged nine chunks and the entity and relation selections overlapped at one. The union covered 12.9% at p90 and 1.8% at p99. Each predicate in the two schemas has one endpoint-type pair, so R and T scores were identical. On ten free-extraction chunks, 59 relation types produced 63 endpoint structures, with a maximum score gap of 14.4334.

A separate control using manually declared HelioWorks facts had 142 empty rows among 170 chunks. At p95 the thresholds were 2.6492/3.1598/3.1598. The entity and relation signals flagged seven and nine chunks, with six shared, for a union of 10/170. Synthetic controls gave a score of 6 for a naturally sparse chunk with an empty extraction and zero for a wrong claim with unchanged frequencies.

| HelioWorks review policy | Calls | Reported tokens | Estimated cost |
|---|---:|---:|---:|
| DEQC | 22 | 34,566 | $0.0171 |
| Density tails | 25 | 34,828 | $0.0176 |
| Seeded random | 29 | 33,987 | $0.0181 |

The combined HelioWorks review counted overlapping cases once and used 61 calls, 83,333 reported tokens and an estimated $0.0426. Six calls failed validation before reporting usage. The estimates exclude 125,804 tokens from the shared initial extraction. The Carol comparison measured selection at equal chunk budgets. Per-selector pipeline costs were unavailable. [GPT-4.1 mini API model and prices](https://developers.openai.com/api/docs/models/gpt-4.1-mini)

### Evidence recovered from original spans

Robust alignment located **399/402** Carol quotes with whitespace mismatches in unique original spans. The remaining three were ambiguous. Whitespace alone recovered the same 399. The robust policy found two additional typographic matches outside that set. One failed the name check and the other depended on that rejected endpoint.

| Carol evidence gate | Entity records | Directed link records |
|---|---:|---:|
| Original extraction gate | 716 | 144 |
| A · Unique exact | 686 | 131 |
| B · Whitespace | 926 | 272 |
| C · Robust | 926 | 272 |

Relative to the original gate, B recovered 240 entity and 141 link records. The net gain was 210 entities and 128 links after withholding ambiguous original quotes and dependent records. A 12-record AI source audit of recovered records found eight supported, three uncertain and one unsupported.

Recomputing the reference on realigned extractions was a separate sensitivity check. Carol's p95 union went from 30 to 26 chunks, with nine entering and thirteen leaving. Thresholds changed to 4.44481/7.27082/7.27082. HelioWorks went from 154 entity and 36 link records to 152 and 34. Its 17-chunk selection exchanged one chunk. The paired correction comparison used fixed initial extractions and case IDs across all policies.

On 23 text controls, exact, whitespace and robust matching handled 16, 18 and 23 cases correctly. The controls covered changes to negation, names, numbers and meaningful hyphens. Three additional opt-in HTML controls also passed.

### Corrections and their failure modes

GPT-4.1 mini diagnosed cases and proposed changes. Mini and GPT-6.1 Sol independently validated the same numbered claims against their sources. Sol used low reasoning. Whole rewrites allowed one repair retry. Atomic policies allowed one proposal request per eligible case.

All seven model-accepted HelioWorks rewrites added unsupported records. The audit found two recovered entities alongside 11 unsupported entities and four unsupported triplets. Claim-level revalidation with mini still passed eight of 16 unsupported edits. In a claim-level check, both models rejected a proposal that treated Bence Molnár's conditional budget approval as project leadership. A separate atomic holdout added one proof for an existing fact.

The paired correction test sampled unaudited p80-tail and lower-scoring control cases outside the original audit and p95 sets. Baseline audit labels were five errors, four clean and one uncertain across ten HelioWorks cases, and five errors, five clean and two uncertain across 12 Carol cases. All 32 HelioWorks diagnosis quotes aligned under every policy. Missing endpoints blocked 21 of 23 proposed groups, and both validators retained the original extraction.

| Paired Carol cases | A · Exact | B · Whitespace | C · Robust |
|---|---:|---:|---:|
| Aligned diagnosis quotes | 14/30 | 23/30 | 23/30 |
| Cases routed to proposal | 2 | 6 | 6 |
| Proposed edit groups | 1 | 14 | 14 |
| Mechanically valid groups | 0 | 6 | 6 |
| Groups applied by Sol | 0 | 5 | 5 |
| Groups applied by mini | 0 | 6 | 6 |
| Independently verified useful groups | 0 | 0 | 0 |

The Carol audit classified Sol's five accepted groups as three unsupported and two uncertain. Mini accepted four unsupported and two uncertain groups. Both preserved the original proofs. Across the paired test on both corpora, the audit confirmed zero new facts or factual corrections.

In a separate set of 12 frozen Carol cases, whole rewrites yielded no usable result and exact-evidence atomic proposals produced no edits. Aligning 16 of 22 nonliteral diagnosis quotes increased proposal eligibility from one to seven cases. Of 16 groups proposed for the six newly eligible cases, four passed mechanical checks. Sol applied two and mini four. The audit found all four unsupported.

Predicate definitions mattered in controlled tests. In the literary schema, KNOWS required acquaintance apart from kinship, RELATED_TO denoted kinship, and a uniquely designated character was admissible. A focused proposal prompt yielded four groups, two of which passed mechanical checks. Sol rejected a sound extra kinship proof. Mini accepted it, and both models accepted a KNOWS edge based on kinship alone. Supplying the definitions resolved Sol's false rejection. Both models still accepted the unsupported KNOWS edge.

On a separate fixed control with two supported and two unsupported edits, Sol applied the two supported edits. Mini applied one supported and both unsupported edits. Fixed controls bypass diagnosis and proposal generation and measure claim verification alone.

| Correction workload | Calls | Reported tokens | Estimated cost |
|---|---:|---:|---:|
| Fresh paired tests on both corpora | 44 | 67,928 | $0.04848 |
| Six cases made eligible by alignment | 10 | 17,374 | $0.01816 |
| Focused proposal control | 10 | 12,497 | $0.01098 |
| Predicate definition control | 4 | 3,680 | $0.00654 |
| Total | 68 | 101,479 | $0.08416 |

The totals count shared calls once. Estimates use standard uncached rates per million input/output tokens of $0.40/$1.60 for mini and $2/$10 for Sol. Initial extraction and independent AI audit work are outside these estimates. Matching, schema validation and diagnostic re-scoring use no model calls.

## Limits and decision

The two audits support DEQC as a way to prioritize review within the measured budgets. Full-corpus recall, comparative performance on other corpora and the reliability of automatic correction remain open. Rare types, document mix, chunk length and biased initial extractions affect the reference. Repeated mistakes and wrong facts with unchanged counts can still look statistically ordinary.

Evidence alignment recovered original quotes. Claim validation still accepted unsupported statements, so DEQC remains outside the application. The article preserves the method, figures and measured results. Exact replay would require the original model traces, case rosters and audit files, which are no longer retained.

A future source-first approach could extract explicit, schema-valid facts directly from the source and compare them deterministically with the original extraction. Only new or changed claims would go to semantic validation. This remains an untested hypothesis.

## Future research considerations

A corpus-wide reference can give a correct extraction from a rare document type high review priority simply because its distribution differs from the corpus average. A future study could compare document-level and document-type references where enough observations are available to estimate them reliably. A separate mathematical question is how the discrepancy statistic relates to Poisson deviance under explicit assumptions and normalization.
