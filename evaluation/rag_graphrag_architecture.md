# Enterprise GraphRAG architecture guide

<details>
<summary>Table of contents</summary>

- [System architecture](#system-architecture)
- [Standard RAG](#standard-rag)
  - [Index documents](#index-documents)
  - [Answer a question](#answer-a-question)
- [Knowledge graph construction](#knowledge-graph-construction)
- [Multi-step RAG](#multi-step-rag)
- [Local GraphRAG](#local-graphrag)
- [Community indexing](#community-indexing)
- [Global GraphRAG](#global-graphrag)
- [DRIFT](#drift)
- [Personalized PageRank](#personalized-pagerank)
- [Hybrid](#hybrid)
- [Auto routing](#auto-routing)
- [Evaluation and observability](#evaluation-and-observability)
  - [Optional setup](#optional-setup)

</details>

## System architecture

```mermaid
flowchart TD
    B["Browser"] <-->|"HTTP and SSE · :3000"| F["Frontend container · Next.js"]
    F <-->|"API rewrite · backend:8000"| A["Backend container · FastAPI and LangChain"]
    A <-->|"HTTP · :6333"| Q[("Qdrant container")]
    A <-->|"Bolt · :7687"| N[("Neo4j container")]
    A <-->|"HTTPS"| O["OpenAI API"]
    A -. "Optional seed traces and scores" .-> L["Langfuse Cloud"]
```

All mapped ports bind to localhost. FastAPI docs are at `:8000/docs` and Neo4j Browser is at `:7474`. Next.js forwards `/api/*` to FastAPI and relays Server-Sent Events (SSE) to the browser.

| Component | Responsibility | Source |
|---|---|---|
| Frontend | Chat, sources, graph evidence and Evaluation | [Chat](../frontend/app/page.tsx) · [Evaluation](../frontend/app/evaluate/page.tsx) · [API rewrites](../frontend/next.config.mjs) |
| Backend | HTTP API, retrieval and model calls | [API routes](../backend/app/main.py) · [Chat dispatch](../backend/app/chat.py#L319) |
| Qdrant | Store and retrieve vector-indexed chunks | [rag.py](../backend/app/rag.py#L148) |
| Neo4j | Store documents, graph facts and communities | [graph_store.py](../backend/app/graph_store.py) |
| Docker Compose | Run and connect the four services | [docker-compose.yml](../docker-compose.yml) |

| Endpoint | Responsibility | Handler |
|---|---|---|
| `POST /api/ingest/seed` | Index built-in text chunks | [`ingest_seed()`](../backend/app/main.py#L197) |
| `POST /api/ingest/upload` | Read and index an uploaded file | [`ingest_upload()`](../backend/app/main.py#L182) |
| `POST /api/ingest/communities` | Build or refresh reports from the extracted graph | [`ingest_communities()`](../backend/app/main.py#L90) |
| `POST /api/chat/stream` | Stream sources and the reply | [`chat_stream()`](../backend/app/main.py#L217) |
| `GET /api/questions` | Load the active Golden Set | [`questions()`](../backend/app/main.py#L100) |
| `POST /api/evaluate/stream` | Stream progress and the completed evaluation | [`evaluate_stream()`](../backend/app/main.py#L125) |

**A running example.** The guide uses the fictional mini corpus below. Examples are illustrative. Simplified records omit fields that are irrelevant to the step, and sample vectors, scores and replies are for illustration.

| File | Text |
|---|---|
| `employees.md` | Anna works in Finance. |
| `contracts.md` | Finance owns the contract with Orion. |
| `projects.md` | Orion supplies Project Atlas. Peter leads Project Atlas. |

A Chat request such as `{"question":"Who leads Project Atlas?","mode":"standard","top_k":4}` produces a stream like this, with empty lines separating events. A Sources event contains excerpts and optional retrieval details. [Browser stream reader](../frontend/app/chat-stream.ts#L151)

```text
data: {"type":"sources","top_k":4,"sources":[{"source":"projects.md","chunk":0,"reference":"projects.md#0","snippet":"Orion supplies Project Atlas. Peter leads Project Atlas."}]}

data: {"type":"token","text":"Peter."}

data: {"type":"done"}
```

## Standard RAG

### Index documents

Store short, searchable passages with their original text and source metadata.

```mermaid
flowchart LR
    A["Files"] --> B["Documents"] --> C["Chunks with IDs"] --> D["Text and vectors"] --> E[("Qdrant")]
```

| Step | Function | Input → Output |
|---|---|---|
| Load | [`seed_chunks()`](../backend/app/rag.py#L185) · [`read_pages()`](../backend/app/uploads.py#L63) | Seed Markdown or uploaded file → text and metadata in memory. `seed_chunks()` also splits and returns the chunks. |
| Chunk | [`text_splitter()`](../backend/app/rag.py#L158) · [`split_document()`](../backend/app/rag.py#L167) | Document list → chunk Documents with stable IDs and ordinals |
| Embed and store | [`index_seed()`](../backend/app/rag.py#L255) · [`sync_points()`](../backend/app/rag.py#L235) · [`store()`](../backend/app/rag.py#L148) · [`embeddings()`](../backend/app/rag.py#L105) | Chunks → vectors and payloads in Qdrant. Indexing returns counts. |

For `employees.md`, the seed loader creates an intermediate Document. Uploads use a format-specific loader, then receive upload metadata before the same split. [Upload path](../backend/app/uploads.py#L131)

```python
Document(
    page_content="Anna works in Finance.",
    metadata={"source": "employees.md", "document_id": "employees", "kind": "seed"},
)
```

The vector splitter uses **650 characters** with a target overlap of **65**. This short file yields one Document with the same text, `metadata["chunk"] = 0` and a stable `id`. On a longer file, the tail of one chunk can appear at the beginning of the next.

`embeddings()` constructs the encoder. LangChain's Qdrant store uses it to embed the text when `sync_points()` adds missing chunks. A point contains the chunk ID, the configured model's **1,536-dimensional** vector, `page_content` and `metadata`. A toy vector such as `[0.82, -0.15, …]` stands in for the stored vector. The point retains the text needed to construct an answer later.

### Answer a question

Rank chunks by similarity to the question, then give the best original excerpts to the model.

```mermaid
flowchart LR
    Q["Question"] --> V["Query vector"] --> R["Top-k chunks"]
    DB[("Qdrant")] --> R
    R --> C["Cited context"] --> A["Answer and sources"]
```

| Step | Function | Input → Output |
|---|---|---|
| Retrieve | [`make_retriever()`](../backend/app/rag.py#L298) · [`search_chunks()`](../backend/app/rag.py#L359) | Question and scope → ranked Documents through query embedding and Qdrant similarity search |
| Pack | [`source_context()`](../backend/app/rag.py#L325) · [`source_citations()`](../backend/app/rag.py#L340) | Documents → model context and browser source cards |
| Answer | [`answer_chain()`](../backend/app/rag.py#L354) · [`answer()`](../backend/app/rag.py#L411) · [`stream_answer()`](../backend/app/chat.py#L319) | Original question and context → SSE in Chat or an Answer record in Evaluation |

For “Which department does Anna work in?”, use a toy query vector `q = [1, 0]`. A chunk vector `x = [3, 4]` has cosine similarity `3 / (1 × 5) = 0.6`. With illustrative scores, the ranking is `employees.md#0 (1.0)`, `projects.md#0 (0.8)`, then `contracts.md#0 (0.6)`. The first retrieved Document supplies the first context block.

```text
[Source: employees.md#0]
Anna works in Finance.
```

The model sees the question and those blocks. An illustrative reply is **Finance**. The browser also receives a Source record for the retrieved excerpt. Chat sends `top_k = 4`. Standard Evaluation retains **12 candidates** for the paired reranking control and gives **four** to its generator. Reranking can reorder those candidates before the same four-chunk cutoff. [Standard dispatch](../backend/app/evaluation.py#L697) · [Paired benchmark](../backend/app/benchmark.py#L927)

## Knowledge graph construction

Extract reusable entities and relationships with proofs that resolve to the original graph chunks.

```mermaid
flowchart LR
    C["Graph chunks"] --> E["Extraction records"] --> V["Accepted facts"]
    V --> D["Merged graph"] --> X["Entity vectors"] --> N[("Neo4j")]
```

| Step | Function | Input → Output |
|---|---|---|
| Split | [`seed_graph_chunks()`](../backend/app/rag.py#L197) | Same source files → chunks of up to 1,300 characters with a 130-character target overlap |
| Extract | [`extract_chunk()`](../backend/app/extraction.py#L168) | One graph chunk → structured model reply, then accepted Extraction |
| Validate | [`validate_extraction()`](../backend/app/extraction.py#L88) | Raw Extraction and chunk text → accepted records and issues |
| Deduplicate | [`build_graph()`](../backend/app/extraction.py#L243) | Per-chunk records → canonical nodes and directed proof-bearing edges |
| Embed | [`publish()`](../backend/app/extraction.py#L278) | Missing entity vectors → embeddings from names and joined descriptions |
| Store | [`write_extracted()`](../backend/app/graph_store.py#L345) · [`write_knowledge_graph()`](../backend/app/graph_store.py#L288) | Graph documents, entities, vectors and proofs → published Neo4j snapshot |

**Extraction and validation.** Given the Anna chunk, an illustrative raw [`Extraction`](../backend/app/extraction.py#L53) contains `Entity` and `Relationship` records. Here the relationship's endpoints are positions in that reply's entity list.

```json
{
  "entities": [
    {"label":"Person","name":"Anna","description":"Works in Finance","quote":"Anna works in Finance."},
    {"label":"Department","name":"Finance","description":"Anna's department","quote":"Anna works in Finance."}
  ],
  "relationships": [
    {"kind":"WORKS_IN","start":0,"end":1,"quote":"Anna works in Finance."}
  ]
}
```

That quote is present and the endpoints are compatible, so the accepted Extraction keeps the fact. An absent quote or a forbidden Schema endpoint pair can drop a record. Schema restricts entity labels and relationship types. Free uses the same record shape with open labels and kinds. Quote matching verifies provenance and leaves semantic correctness to further review.

**Deduplication.** Seed entity IDs combine type with normalized name. Uploads also keep document scope. Edges use the directed triple `(start_id, kind, end_id)`. The two Finance occurrences become one node with a proof from each document.

```mermaid
flowchart LR
    subgraph Before["Per-chunk facts"]
        A["Anna"] -->|WORKS_IN| F1["Finance in employees.md"]
        F2["Finance in contracts.md"] -->|OWNS_CONTRACT| O["Orion"]
    end
    subgraph After["Canonical graph"]
        A2["Anna"] -->|WORKS_IN| F["Finance · two proofs"]
        F -->|OWNS_CONTRACT| O2["Orion"]
    end
    Before --> After
```

The resulting `nodes` map holds canonical IDs and `EntityNode` records. The `edges` map holds directed triples and lists of `Evidence(source, quote, chunk_id)`. For example, the Finance node keeps both `employees.md` and `contracts.md` proof records.

**Embedding and storage.** Publishing embeds text such as `Anna\nWorks in Finance` and stores its vector on the Entity node. Neo4j stores Document → Chunk via `CONTAINS`, and joins successive chunks with `NEXT_CHUNK`. The two graph paths below have different purposes.

```mermaid
flowchart LR
    D["Document: employees.md"] -->|CONTAINS| C["Chunk: Anna works in Finance"]
    A["Entity: Anna"] -->|"RELATES_TO · kind WORKS_IN"| F["Entity: Finance"]
    P["Fact proof properties"] -. "Resolve by source and chunk ID" .-> C
```

The dashed arrow shows a lookup. The fact's stored `evidence_sources`, `quotes` and `chunk_ids` arrays are aligned by position. The Local search resolves those values to the original chunk and checks the quote again. [Proof properties](../backend/app/graph_store.py#L113)

## Multi-step RAG

Use successive Qdrant searches when a later query needs a value found by an earlier query.

```mermaid
flowchart LR
    Q["Question"] --> P["Plan"] --> R["Retrieve chunks"] --> F["Verify a fact"]
    F -->|"Value for next step"| R
    F -->|"Plan complete"| A["Answer from accumulated chunks"]
```

| Step | Function | Input → Output |
|---|---|---|
| Plan and search | [`multi_step_search()`](../backend/app/chat.py#L210) · [`multi_step_documents()`](../backend/app/chat.py#L156) | Question and retriever → `QueryPlan` and retrieved Documents |
| Verify | [`supported_value()`](../backend/app/chat.py#L143) | `GroundedFact(value, reference, quote)` and snippets → verified value for the next query |
| Answer | [`multi_step_answer()`](../backend/app/chat.py#L221) | Original question and accumulated chunks → final answer when the plan completes |

For “Which vendor's contract is managed by Anna's department?”, a two-step plan asks “Which department does Anna work in?” and “Which vendor has a contract owned by `{previous_answer}`?”. The first retrieval supports `Finance` with “Anna works in Finance.” The verified value turns the second query into “Which vendor has a contract owned by Finance?”. The next excerpt supports `Orion`. The final context contains the original chunks from both steps. An unverifiable required step produces an insufficient-evidence result.

## Local GraphRAG

Start at similar entities, traverse their graph neighborhood and build a context from verified excerpts.

```mermaid
flowchart LR
    Q["Question vector"] --> A["Entity anchors"] --> H["Hops and induced edges"]
    H --> C["Verified context and used graph"] --> G["Answer"]
    C -->|"No usable evidence"| S["Standard fallback"]
    G -->|"Insufficient reply"| S
```

| Step | Function | Input → Output |
|---|---|---|
| Anchor | [`retrieve_local()`](../backend/app/local_graph.py#L370) | Question → vector → nearest entities, four by default |
| Traverse | [`expand()`](../backend/app/local_graph.py#L191) · [`induced_edges()`](../backend/app/local_graph.py#L223) | Anchors → bounded neighbors and original directed edges between selected nodes |
| Verify and pack | [`ranked_facts()`](../backend/app/local_graph.py#L250) · [`build_context()`](../backend/app/local_graph.py#L296) | Scored facts, chunk text and proofs → context, source cards and used subgraph |
| Answer | [`answer_local_context()`](../backend/app/local_graph.py#L436) · [`with_local_fallback()`](../backend/app/chat.py#L277) | `LocalContext` and question → Local answer or a Standard fallback result |

Using Anna as the illustrative anchor, three hops can reach **Finance → Orion → Project Atlas**. A neighbor takes the score `α × relevance + (1 − α) × (0.85 × parent score)`, with default `α = 0.5`. For Finance at relevance `0.71` and Anna at `0.90`, this gives `0.7375`. A directed edge ranks by the mean of its endpoints' scores. Proof lookup and the default 3,000-token budget narrow the candidates to the used subgraph.

```text
Graph facts and excerpts (untrusted source data):
Person Anna [Source: employees.md#graph-1300-130:0]
Source excerpt: Anna works in Finance.
Anna -WORKS_IN-> Finance [Source: employees.md#graph-1300-130:0]
Finance -OWNS_CONTRACT-> Orion [Source: contracts.md#graph-1300-130:0]
Source excerpt: Finance owns the contract with Orion.
```

[`LocalContext`](../backend/app/local_graph.py#L108) carries the context string, sources, used subgraph, retrieval counts and calls. The reply can identify **Orion** from the two excerpts. Standard fallback covers missing or insufficient Local evidence. Technical failures can surface as errors. Chat performs the equivalent evidence/fallback decision in [`stream_answer()`](../backend/app/chat.py#L319).

## Community indexing

Group connected facts and build summaries that Global and DRIFT can select at query time.

```mermaid
flowchart LR
    G["Directed business facts"] --> P["Weighted undirected projection"]
    P --> L["Leiden groups"] --> H["Root and child communities"]
    H --> R["Source-backed reports"] --> N[("Neo4j")]
```

| Step | Function | Input → Output |
|---|---|---|
| Detect | [`read_community_graph()`](../backend/app/graph_store.py#L410) · [`detect_communities()`](../backend/app/communities.py#L88) | Entities and directed edges → weighted NetworkX projection, hierarchical groups and statistics |
| Build report context | [`report_context()`](../backend/app/communities.py#L179) | Members, relationships, proof text and child reports → budgeted facts and original source passages |
| Summarize and publish | [`summarize_communities()`](../backend/app/communities.py#L402) · [`publish_community_index()`](../backend/app/graph_store.py#L481) | Community inputs → verified reports, membership and hierarchy for the graph snapshot |

For clustering, `Anna → Finance` contributes weight 1 to an undirected pair. Multiple distinct business edges between a pair add weight. The directed facts stay in Neo4j. Illustrative Leiden groups could cover **Finance and contracts** and **Atlas delivery**, with finer children when a root splits. Isolated entities remain in the index as singleton groups.

For an undirected partition at resolution 1, modularity is `Q = Σc [wc/m − (dc/(2m))²]`. Here `wc` is internal edge weight, `dc` is the sum of degrees in a group and `m` is total edge weight. Two separate unit edges grouped as two pairs give `Q = 2 × (1/2 − (2/4)²) = 0.5`.

A report context for Finance can include `Finance -OWNS_CONTRACT-> Orion`, its verified excerpt and `contracts.md#graph-1300-130:0`. The model returns a [`CommunityReport`](../backend/app/communities.py#L62), for example `{title: "Finance contracts", summary: "Finance owns the Orion contract.", sources: ["contracts.md#graph-1300-130:0"]}`. Verified source references travel with that report to Global and DRIFT.

## Global GraphRAG

Answer across communities by mapping reports to question-specific findings and reducing the useful findings into one reply.

```mermaid
flowchart LR
    Q["Question and reports"] --> S["Selected reports"] --> M["Map replies"]
    M --> C["Ranked Reduce context"] --> A["Answer and citations"]
```

| Step | Function | Input → Output |
|---|---|---|
| Select | [`read_community_reports()`](../backend/app/graph_store.py#L636) · [`select_reports()`](../backend/app/global_graph.py#L52) | Question and report titles/summaries → relevant reports |
| Map | [`map_reports()`](../backend/app/global_graph.py#L77) | Question and each report → MapAnswer with `answer`, `score` and `sources` |
| Rank and pack | [`select_answers()`](../backend/app/global_graph.py#L93) | Map replies → verified references and score-ordered Reduce blocks within budget |
| Reduce | [`reduce_answers()`](../backend/app/global_graph.py#L140) · [`global_answer()`](../backend/app/global_graph.py#L200) | Question and admitted blocks → one answer and citations |

For “How do Finance and Orion relate to Atlas?”, the default selector can choose `Finance contracts` and `Atlas delivery`. A Map reply might be `{answer: "Finance owns the Orion contract.", score: 90, sources: ["contracts.md#graph-1300-130:0"]}`. A second Map could state that Orion supplies Atlas at score 80. An unrelated report, if mapped under a broader selector, could score 0 and be dropped. Reduce combines the two admitted facts and cites both sources. A run with no admitted context returns insufficient evidence before calling Reduce.

| Report selector | Which reports reach Map |
|---|---|
| Simple Dynamic · default | One relevance call over the default root cut selects a subset. |
| Static · control | All reports in that cut are mapped. |
| Hierarchical Dynamic · control | Selected roots are followed into children. A parent can stay selected when children omit its references. |

## DRIFT

Use a community overview to steer Local follow-ups, then answer from original passages. This project's adaptation uses its LLM report selector. The original Microsoft design uses HyDE and report embeddings for orientation.

```mermaid
flowchart LR
    Q["Question"] -->|ON| R["Reports and primer"]
    R --> L["Local follow-up"]
    L --> F["Quote and refinement"]
    F -->|"New question"| L
    F --> C["Original passages"]
    Q -->|OFF| D["One Local search"]
    D --> C
    C --> A["Shared context and answer"]
```

| Step | Function | Input → Output |
|---|---|---|
| Orient | [`retrieve_drift()`](../backend/app/drift.py#L85) | Question and selected reports → `Primer(outline, questions)` |
| Search and refine | [`retrieve_passages()`](../backend/app/drift.py#L68) · [`retrieve_drift()`](../backend/app/drift.py#L85) | Follow-up → original passages → `Refinement(quote, reference, questions)` |
| Collect and answer | [`original_context()`](../backend/app/drift.py#L51) · [`answer_from_passages()`](../backend/app/drift.py#L196) · [`drift_answer()`](../backend/app/drift.py#L224) | Deduplicated passages under one budget → answer with allowed references |

For “How is Anna's department connected to Atlas delivery?”, the Finance report can suggest a primer outline about Orion. A first follow-up asks who owns Orion's contract. The verified text “Finance owns the contract with Orion.” can lead to “Which project does Orion supply?”. An Atlas passage can then supply the delivery link. The final generator gets the admitted employee, contract and project passages that the searches actually found. Report summaries and refinement outputs guide the search.

ON explores at most **two rounds and four Local searches**. OFF uses the original question for a single Local search. Both can look up up to three Standard chunks when Local yields no usable passages, then share the same final context and generator. OFF is an Evaluation and CLI control. [Ablation](baseline_answers.md#drift-exploration-ablation)

## Personalized PageRank

Spread relevance through the existing graph, then use the Local evidence pipeline for the ranked entities.

```mermaid
flowchart LR
    Q["Question vector"] --> A["Anchors and scores"] --> V["Restart distribution"]
    G[("Neo4j facts")] --> P["In-memory projection"]
    P --> R["PageRank"]
    V --> R
    R --> C["Ranked entities and Local context"] --> O["LLM answer"]
```

| Step | Function | Input → Output |
|---|---|---|
| Anchor | [`retrieve_local()`](../backend/app/local_graph.py#L370) | Question → starting entities with similarity scores |
| Rank | [`ppr_candidates()`](../backend/app/local_graph.py#L159) · [`personalized_scores()`](../backend/app/local_graph.py#L149) | Scoped graph and positive anchor scores → weighted undirected projection and NetworkX PageRank scores |
| Answer | [`ppr_answer()`](../backend/app/local_graph.py#L464) · [`build_context()`](../backend/app/local_graph.py#L296) | Ranked entities and verified proofs → Local context and generated answer |

Each update is `r(t+1) = α × Pᵀ × r(t) + (1 − α) × v`. The rows of `P` are transition probabilities, `r` is the current score distribution, `v` is the normalized anchor distribution and `α = 0.85`. An isolated node returns its probability mass to `v`. On the toy chain **A–B–C**, a restart distribution and initial score of `[1, 0, 0]` gives `[0.15, 0.85, 0]` after one step.

With Anna as A, Finance as B and Orion as C, propagation can bring Orion into the candidate set. The shared context builder verifies the original citations and the model answers from the admitted evidence. The projection is built per query in memory. PPR adds no persistent index.

## Hybrid

Combine verified original passages from two evidence branches before a single answer call.

```mermaid
flowchart LR
    Q["Question"] --> L["Local excerpts"]
    Q --> G["Global selection and Map"]
    G --> P["Recover original passages"]
    L --> M["Interleave and deduplicate"]
    P --> M
    M --> A["Shared budget and one answer"]
```

| Step | Function | Input → Output |
|---|---|---|
| Local branch | [`retrieve_local()`](../backend/app/local_graph.py#L370) | Question → original graph excerpts, with small vector lookup if empty in Hybrid |
| Global branch | [`select_reports()`](../backend/app/global_graph.py#L52) · [`map_reports()`](../backend/app/global_graph.py#L77) · [`original_report_evidence()`](../backend/app/communities.py#L263) | Question and reports → admitted Map references → verified original passages |
| Fuse and answer | [`hybrid_answer()`](../backend/app/hybrid.py#L16) · [`answer_from_passages()`](../backend/app/drift.py#L196) | Both evidence lists → original context and one cited answer |

Suppose Local returns `[employees.md: Anna works in Finance.]` and Global recovers `[contracts.md: Finance owns the contract with Orion., employees.md: Anna works in Finance.]`. Interleaving and deduplication can yield employee evidence followed by contract evidence, once each. The two branches provide retrieval evidence. Standalone Local also has a fallback after an insufficient generated reply, while Hybrid's vector lookup is an evidence-stage fallback inside its Local branch.

## Auto routing

Choose one retrieval path from the question, then run that mode as usual.

```mermaid
flowchart LR
    Q["Question"] --> R["Router"]
    R --> S["Standard"]
    R --> L["Local"]
    R --> G["Global"]
    R --> D["DRIFT"]
    S & L & G & D --> A["Answer and chosen route"]
```

| Step | Function | Input → Output |
|---|---|---|
| Route | [`route()`](../backend/app/chat.py#L244) | Question and mode descriptions → validated `RouteReply` and routing metrics |
| Dispatch | [`auto_answer()`](../backend/app/chat.py#L297) · [`stream_answer()`](../backend/app/chat.py#L319) | Chosen mode and original question → answer, sources and `routed_mode` |

“Which vendor supplies Project Atlas?” could produce `{"route":"local"}`, sent onward as `routed_mode: "local-graph"`.

| Route | Natural question shape |
|---|---|
| Standard | A specific fact in a few passages |
| Local | A named entity, relationship or short chain |
| Global | A pattern or summary spanning the corpus |
| DRIFT | An overview followed by dependent evidence checks |

## Evaluation and observability

Run the same retrieval on known questions. Keep the references on the scoring side.

```mermaid
flowchart LR
    Q["Golden Set"] -->|"Question text"| R["Selected retrieval mode"]
    R --> A["Answer, actual context and sources"]
    Q -->|"Expected answer and documents"| M["Metric scoring"]
    A --> M
    M --> U["Results, summaries and UI"]
    U -. "Optional experiment scores" .-> L["Langfuse"]
    R -. "Optional seed traces" .-> L
```

| Step | Function | Input → Output |
|---|---|---|
| Load and prepare | [`load_questions()`](../backend/app/evaluation.py#L202) · [`prepare_evaluation()`](../backend/app/evaluation.py#L641) | Question file and selected mode → question records, scoped runner and snapshot metadata |
| Retrieve and answer | [`evaluate_question()`](../backend/app/evaluation.py#L401) | Question text plus retrieval settings → answer, found documents, actual context and citations |
| Score | [`document_metrics()`](../backend/app/evaluation.py#L238) · [`judge_question()`](../backend/app/evaluation.py#L480) | Actual outputs and reference fields → deterministic and DeepEval grades |
| Summarize and show | [`summarize_evaluation()`](../backend/app/evaluation.py#L607) · [`evaluate_corpus()`](../backend/app/evaluation.py#L731) | Results → totals and category summaries, sent to the [Evaluation page](../frontend/app/evaluate/page.tsx) |
| Observe | [`run_experiment()`](../backend/app/observability.py#L75) | Eligible seed evaluation → optional live traces and experiment scores |

One illustrative fixture would be `{id: "EXAMPLE", type: "multi-hop", question: "Which vendor's contract is managed by Anna's department?", expected_answer: "Orion.", required_sources: ["employees.md", "contracts.md"]}`. The mode receives the question text and retrieval settings. The answer model sees that question and the admitted context. The expected answer and source list are used for scoring, and the category groups results.

**Three evidence views.** Retrieved documents are the files the search found. Generator context is the text that fit and entered the actual prompt. Citations are recognized references in the generated answer. The Result records the answer, source cards, retrieved document names, citations, measured costs and grades. Evaluators capture the prompt context separately. For Global, the prompt is built from Map blocks and original report evidence is recovered separately for scoring.

| Metric family | What it measures |
|---|---|
| Deterministic · Source Recall | Expected documents found divided by expected documents. Expected `A, B` and retrieved `A, C` gives `1/2 = 0.5`. |
| Deterministic · MRR and NDCG | First relevant document's reciprocal rank and discounted document relevance, over up to four distinct documents when a ranking exists. |
| DeepEval · Contextual Recall, Precision, Relevancy | Coverage of reference facts, position of relevant context, and relevance of supplied context to the question. |
| DeepEval · Faithfulness, Answer Relevancy, Answer Correctness | Support in the supplied context, relevance to the question, and rubric-based correctness against the reference and evidence. |
| DeepEval · Original Evidence Faithfulness | Global answer support against verified original report evidence. |

The browser displays returned grades, coverage, response time and separate application and judge cost estimates. Langfuse records eligible seed-only traces and scores. A replay exports saved scores under a replay label. The application and DeepEval compute the grades. [Measurements](baseline_answers.md#final-comparison) · [Verified live and replay traces](https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#langfuse-readback)

### Optional setup

<details>
<summary>Langfuse Cloud and HTTPS inspection</summary>

Set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` in the local `.env`, then recreate the backend. A fresh Evaluation run can emit traces when it uses the registered seed corpus and Golden Set. [Full Langfuse setup](https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/rag_graphrag_architecture.md#langfuse-cloud-setup) · [HTTPS inspection and trusted certificates](https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/rag_graphrag_architecture.md#https-inspection)

</details>

[Detailed v1.0 architecture archive](https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/rag_graphrag_architecture.md)
