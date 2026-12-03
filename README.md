# Enterprise GraphRAG

A knowledge assistant for company documents and uploads. Ask a question with text, graph or community-based search, then inspect the sources used to answer it.

## Architecture & Design

Next.js serves the Chat and Evaluation UI. FastAPI streams responses and uses OpenAI for embeddings and generation. Qdrant stores text chunks for similarity search. Neo4j stores extracted facts, original evidence and community reports.

[Data flow and source code guide](evaluation/rag_graphrag_architecture.md) · [Measured results](evaluation/baseline_answers.md)

## Getting started

1. Copy `.env.example` to `.env` and set `OPENAI_API_KEY` with access to the configured models.
2. Start Docker Compose.

   ```bash
   docker compose up -d --build --wait
   ```

3. Open [Chat](http://localhost:3000) and click **Prepare documents**. Standard and Multi-step can search once the vector index is ready.
4. To enable Local and PPR, build the knowledge graph. This uses API credits for extraction and entity embeddings.

   ```bash
   docker compose exec backend python -m app.extraction
   ```

5. Under **Community index**, click **Build community reports** for Global and DRIFT. New summaries use API credits. Matching reports are reused.
6. Ask a question in [Chat](http://localhost:3000) or compare modes in [Evaluation](http://localhost:3000/evaluate). Inspect [API docs](http://localhost:8000/docs) or open the [Neo4j Browser](http://localhost:7474) to work directly with the graph.

To add a document, use **Upload a document** in Chat. Enable **Extract knowledge graph facts** to make its facts available to graph search. Standard and Multi-step can filter by saved filename. For an extracted upload, select its filename under **Community scope** to build reports for it.

Use the built-in Neo4j settings in [.env.example](.env.example). If you override `NEO4J_PASSWORD`, set it before the first start. An existing volume retains its original password.

[Optional Langfuse and HTTPS setup](evaluation/rag_graphrag_architecture.md#optional-setup) · [Benchmark CLI](evaluation/baseline_answers.md#reproduction) · [Legacy database migration](https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/README.md#getting-started)

## Part 1 – Naive RAG

- Next.js frontend, FastAPI backend
- Multi-stage Docker, Docker Compose
- LangChain + OpenAI + Qdrant
- Synthetic HelioWorks corpus: 34 business documents split into 170 chunks, similar project names and multiple suppliers
- Vector Standard (top_k=4) and Multi-step RAG with verified intermediate evidence and bounded structured-output retries
- Document upload: TXT, MD, PDF, DOCX, HTML, XLSX
- Streaming chat with source references
- Seed-only evaluation on 12 local, multi-hop and global questions
- Backend and frontend regression tests

### Results and observations

- In the November 18 baseline, both vector modes finished 12/12 questions. Standard reached 62.5% source coverage in 2.53 s on average, and Multi-step reached 76.4% in 7.25 s.
- Global coverage was 37.5% for both. Multi-step stopped on some questions when intermediate evidence could not be verified.

Use **Download evaluation report** to save a separate `evaluation-run.md`. The historical comparisons are in [evaluation/baseline_answers.md](evaluation/baseline_answers.md).

## Part 2 – Graph & Schema

- Neo4j document and chunk graph with `CONTAINS` and `NEXT_CHUNK` links
- Typed business entities and edges with exact source quotes in the automatic graph
- Batched, idempotent Neo4j writes
- [Archived Cypher exercises](https://github.com/dbobo4/ai-enterprise-graphrag/blob/ea4197df315d202ef692d1af080343f97a52f61a/backend/graph.cypher)

### Results and observations

- In the November 18 historical baseline, reviewed Graph RAG finished 12/12 questions with 91.7% source coverage and a 5.53 s average response time.
- Multi-hop and global source coverage reached 100%. Q04 was unsupported, and Q12 omitted the 12-month retention rule for public training materials despite finding all expected documents.

Source coverage measures how many expected source documents were retrieved. Answer correctness requires a separate review.

## Part 3 – Extraction & Local Search

- Schema-guided entity and relationship extraction with literal source verification and conservative deduplication
- Neo4j entity vector search, bounded graph traversal and a token-limited context
- Evidence-aware Local search with Standard document fallback and a display of the sources used for the final answer
- Three-mode seed evaluation with a separate downloadable run report

### Results and observations

- The 34 seed documents yield 170 vector passages and 74 graph passages. At 1,300 characters, extraction retained 59 entities and 32 source-supported directed links. This profile recovers the SafeDesk–Beacon Lab assignment and misses Procurement’s NovaCloud contract ownership. [Chunk and traversal experiments](https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#feedback-3--chunk-size-and-local-search)
- On the 12 fixed questions, cited passages reduced Local context by 29% against full chunks on the same 1,300-character graph. Pure Local gave five fully supported answers and Local with fallback gave six. Q05 gained the complete relationship chain; Q11 lost one incident cause.
- Multi-step finished Q02 with insufficient evidence. Question-level results and extraction experiments are in [the benchmark report](evaluation/baseline_answers.md).
- In matched source audits, distribution-guided DEQC found 11 vs. 6 errors on HelioWorks and 20 vs. 16 on A Christmas Carol compared with density. Automatic repairs remained unreliable. DEQC stays experimental and outside the application. [DEQC research results](evaluation/deqc.md)

## Part 4 – Communities & Global Search

- Hierarchical Leiden groups the business graph and retains isolated entities as singleton communities.
- Source-backed community reports feed Global Map–Reduce with static and dynamic report selectors.
- Auto initially routed questions to Standard, Local or Global search.

### Results and observations

- On the historical 12-question set, Standard, Local and Global found 62.5%, 66.7% and 69.4% of required documents. They produced 5, 6 and 3 fully correct answers respectively. Broader document coverage alone did not guarantee a more complete answer. [Part 4 measurements and reproduction](https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#communities-routing-and-global-controls)

## Part 5 – Evaluation & Observability

- An 18-question Golden Set covers fact lookup, multi-hop and global synthesis, with deterministic retrieval metrics and DeepEval answer and context metrics.
- Seed-only Langfuse experiments show search and judge traces. Tokens, time and estimated API costs are tracked separately for generation and judging.
- Standard includes an optional multilingual reranker. The graph supports both Schema and Free extraction, with Schema as the default.

### Results and observations

- On the synthesis set, Answer Correctness was .617 for Standard, .694 for Local with fallback and .628 for Global with simple dynamic selection. Adding original passages to community reports recovered both access deadlines in Q02. Simple dynamic selection cut Global application calls from 610 to 67 on the same reports.
- Reranking improved average Standard correctness on the archived set, with fewer answers receiving a full grade. It remains optional. [Part 5 measurements and reproduction](https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/evaluation/baseline_answers.md#feedback-4--synthesis-golden-set)

## Part 6 – Modern GraphRAG

- Community-guided DRIFT with bounded follow-up searches and four-way Auto routing.
- Personalized PageRank (PPR) retrieval and a Local–Global evidence Hybrid.
- Shared indexes and a measured document update that reuses cached work before publishing the refreshed graph.

### Results and observations

- DRIFT helped selected synthesis questions. Overall Correctness was .472 against Local's .672. DRIFT won 6 of 18 paired completeness comparisons with Local plus fallback.
- PPR had the best standalone Source Recall (.796). The exploratory Hybrid led Correctness (.756) and Source Recall (.926) on the same Golden Set used to select its two branches.
- Across 18 answers, the estimated application cost was $0.014320 for DRIFT, $0.006738 for Local, and $0.010748 for Hybrid. Updating the graph for one document took 6.538 s and $0.00037946 to the Local-ready phase, or 14.965 s and $0.00105366 with community refresh.

[DRIFT data flow](evaluation/rag_graphrag_architecture.md#drift) · [Original hypothesis and spectrum description](https://github.com/dbobo4/ai-enterprise-graphrag/blob/v1.0/README.md#before-implementation) · [Measurements and controls](evaluation/baseline_answers.md#modern-graphrag)

## Final project · v1.0

[Final project report](evaluation/final_report.md) · [Final measurement summary](evaluation/baseline_answers.md#final-comparison) · [Architecture guide](evaluation/rag_graphrag_architecture.md) · [DRIFT ablation](evaluation/baseline_answers.md#drift-exploration-ablation)

The **DRIFT · exploration off** Evaluation control and the CLI's `drift-off` mode use a single Local search with the same grounded answer generator.

## Application screenshots

### Chat and graph evidence

![Local GraphRAG answer with graph evidence and sources](evaluation/figures/chat.png)

Local GraphRAG answering a HelioWorks multi-hop question. Saved answer and graph evidence replayed in the Chat UI.

### Evaluation in progress

![Evaluation controls and progress during a replay](evaluation/figures/evaluation_running.png)

The real progress indicator receiving replayed completion events from a saved comparison. The timing is illustrative.

### Evaluation results

![Retrieval, generation and performance tables in Evaluation](evaluation/figures/evaluation_results.png)

Four saved Part 6 runs replayed in the Evaluation UI with original scores. The [final summary](evaluation/baseline_answers.md#final-comparison) also includes the later judge recoveries.

### Question-level evaluation

![Question detail modal with expected and generated answers, scores and evidence](evaluation/figures/evaluation_details.png)

One saved Local result opened from its question tile.
