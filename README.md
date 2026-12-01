# Enterprise GraphRAG

A knowledge assistant for company documents and uploads with Standard RAG, Multi-step RAG, Local Graph RAG, Global Graph RAG, DRIFT, PPR and automatic routing. Answers include source citations.

## Architecture & Design

- Keep HTTP validation in routes, workflows in services and database access at their edges so each can be tested separately.
- Validate shared settings at API startup so configuration errors surface before requests.
- Type streaming events, evaluation results and graph records so their fields are explicit at each boundary.
- Load each document under a stable identity. The same splitter produces 650/65-character passages for vector search and 1,300/130-character passages for graph extraction.
- Keep normalized entity descriptions separate from exact source quotes so entity merges preserve every original reference.
- Publish validated files atomically so parallel requests can reuse the same complete upload.
- Write each document with its chunks in Neo4j. Store all business facts as `Entity` nodes and directed `RELATES_TO` edges. Business types and kinds are properties. One vector index per seed or upload scope serves every entity type.
- Evaluate every retrieval mode on the same built-in corpus and keep uploaded facts out of that scope.
- Cache model replies by model, prompt, schema, output limit and submitted text so graph rebuilds can revalidate facts without another model call.
- Rank unvisited neighbors by query similarity, collect directed links between selected entities and include the verified paragraph or exact quote once per admitted source passage.
- Build source-backed community reports from a known graph snapshot. Rebuild the index explicitly after the underlying facts change.

[Architecture guide](evaluation/rag_graphrag_architecture.md)

## Getting started

1. Copy `.env.example` to `.env` and set `OPENAI_API_KEY`.
2. Start the application:

   ```bash
   docker compose up -d --build --wait
   ```

3. In Chat, use **Prepare documents** to index the built-in corpus for vector search.
4. Once Neo4j is ready, build the automatic graph for **Local Graph RAG**. This uses OpenAI for extraction and entity embeddings. Repeat the command to reuse cached work.

   ```powershell
   docker compose exec backend python -m app.extraction
   ```

5. In Chat, use **Build community reports** under **Community index** to enable Global Graph RAG for the built-in corpus. The backend uses the pinned `graspologic-native` and `networkx` packages from [requirements.txt](backend/requirements.txt).

6. Ask a question in Chat and run a mode from Evaluation. For a one-question CLI smoke test, run `docker compose exec -T backend python -m app.benchmark modern --limit 1 --modes standard --output /app/evaluation/results/smoke`. The built-in corpus and questions are sufficient for fresh runs. Archived benchmark reproduction uses the separately documented checkpoints.

   Interfaces:

   - Chat: [http://localhost:3000](http://localhost:3000) — Choose a retrieval mode, ask questions and inspect sources.
   - Evaluation: [http://localhost:3000/evaluate](http://localhost:3000/evaluate) — Run each search system and compare results side by side.
   - API: [http://localhost:8000/docs](http://localhost:8000/docs) — FastAPI Swagger documentation.
   - Neo4j Browser: [http://localhost:7474](http://localhost:7474) — Inspect the graph and run Cypher queries.

After changing built-in documents, use **Prepare documents**, rerun extraction and use **Refresh community reports**. Community reporting calls the model for new inputs and reuses matching cached reports on subsequent builds.

Uploads store searchable passages in Qdrant and original graph evidence passages in Neo4j under the same document identity. A larger graph profile has its own stable chunk IDs and citations. Retry the same file to complete a partial write. Enter a saved filename in either vector mode to search matching uploads. Select **Extract knowledge graph facts (uses API credits)** when uploading to send the excerpts to OpenAI for extraction. If extraction fails, the file is still available through vector search.

After extracting an upload in Chat, select its filename in **Community scope** to build its reports. The API also accepts `document_id` for an earlier extracted upload. Global Graph chat can use current reports from the built-in corpus and indexed uploads. Evaluation uses the built-in corpus.

Neo4j settings are listed in [.env.example](.env.example). `NEO4J_PASSWORD` initializes the password on first start; an existing volume keeps its original password. `NEO4J_DATABASE` defaults to `neo4j`. Compose sets the backend connection to `bolt://neo4j:7687` with username `neo4j`; outside Docker, use `NEO4J_URI` and `NEO4J_USERNAME` for the local connection. Neo4j data persists in the `neo4j_data` volume.

For an existing Part 5 database with business-type labels, take a Neo4j backup and stop the backend before running the one-time conversion. The conversion retains fact IDs, proofs and vectors. After starting the updated backend, refresh seed community reports to apply the new source-context policy. The vector index is independent of this migration.

```powershell
docker compose build backend
docker compose stop backend
docker compose run --rm --no-deps backend python -m app.extraction --migrate
docker compose up -d --no-deps backend
```

`EXTRACTION_MODE=schema` is the default. Set it to `free` for open extraction, or select `--mode free --measure-only --output PATH` for a run that saves extraction results without publishing them. Both modes use the same chunking, deduplication, Neo4j store and searches.

Optional setup: [Langfuse Cloud](evaluation/rag_graphrag_architecture.md#langfuse-cloud-setup) · [Trusted certificates for HTTPS inspection](evaluation/rag_graphrag_architecture.md#https-inspection)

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

- The 34 seed documents yield 170 vector passages and 74 graph passages. At 1,300 characters, extraction retained 59 entities and 32 source-supported directed links. This profile recovers the SafeDesk–Beacon Lab assignment and misses Procurement’s NovaCloud contract ownership. [Chunk and traversal experiments](evaluation/baseline_answers.md#feedback-3--chunk-size-and-local-search)
- On the 12 fixed questions, cited passages reduced Local context by 29% against full chunks on the same 1,300-character graph. Pure Local gave five fully supported answers and Local with fallback gave six. Q05 gained the complete relationship chain; Q11 lost one incident cause.
- Multi-step finished Q02 with insufficient evidence. Question-level results and extraction experiments are in [the benchmark report](evaluation/baseline_answers.md).
- In matched source audits, distribution-guided DEQC found 11 vs. 6 errors on HelioWorks and 20 vs. 16 on A Christmas Carol compared with density. Automatic repairs remained unreliable. DEQC stays experimental and outside the application. [DEQC research results](evaluation/deqc.md)

## Part 4 – Communities & Global Search

- Hierarchical Leiden groups the business graph and retains isolated entities as singleton communities.
- Source-backed community reports feed Global Map–Reduce with static and dynamic report selectors.
- Auto initially routed questions to Standard, Local or Global search.

### Results and observations

- On the historical 12-question set, Standard, Local and Global found 62.5%, 66.7% and 69.4% of required documents. They produced 5, 6 and 3 fully correct answers respectively. Broader document coverage alone did not guarantee a more complete answer. [Part 4 measurements and reproduction](evaluation/baseline_answers.md#communities-routing-and-global-controls)

## Part 5 – Evaluation & Observability

- An 18-question Golden Set covers fact lookup, multi-hop and global synthesis, with deterministic retrieval metrics and DeepEval answer and context metrics.
- Seed-only Langfuse experiments show search and judge traces. Tokens, time and estimated API costs are tracked separately for generation and judging.
- Standard includes an optional multilingual reranker. The graph supports both Schema and Free extraction, with Schema as the default.

### Results and observations

- On the synthesis set, Answer Correctness was .617 for Standard, .694 for Local with fallback and .628 for Global with simple dynamic selection. Adding original passages to community reports recovered both access deadlines in Q02. Simple dynamic selection cut Global application calls from 610 to 67 on the same reports.
- Reranking improved average Standard correctness on the archived set, with fewer answers receiving a full grade. It remains optional. [Part 5 measurements and reproduction](evaluation/baseline_answers.md#feedback-4--synthesis-golden-set)

## Part 6 – Modern GraphRAG

- DRIFT is the primary modern search direction and the fourth Auto route. PPR is a standalone mode, and the measured Local–Global hybrid is available as an Evaluation and CLI control.

### Before implementation

Before implementation, we chose DRIFT to test whether community-level orientation followed by targeted Local evidence searches helps questions that need both synthesis and verification. We expect little added value and greater cost on direct lookups Q02 and Q14, and expect Local to suffice for the short chains in Q05 and Q08. We expect targeted follow-ups to help Q15 and Q16, with the most informative comparisons on Q09, Q12, Q17 and Q18. DRIFT should require more model calls than direct Standard or Local search, and its cost and quality relative to Global are empirical questions. PPR should be most useful on multi-hop questions where score propagation can reach evidence missed by bounded Local traversal, although the sparse graph and isolated entities may limit it. We expect no automatic PPR improvement on lookups or corpus-wide synthesis, and PageRank itself has no model calls. The registered DRIFT limits are two follow-up rounds and four Local searches.

### Results and observations

DRIFT sits between Local traversal and Global synthesis: it uses the shared Neo4j graph and starts from relevant community reports. Extraction, embeddings, Leiden and report generation happen during indexing and are shared across modes. At query time the adaptation selects reports with the existing LLM selector in place of HyDE and report embeddings. The primer guides bounded Local follow-ups, and one generator answers from verified original passages. DRIFT helped on Q09, Q15 and Q18, lost on the short Q05 and Q08 chains, and abstained on Q17. The predicted gains held for some questions, with overall Correctness of .472 against Local's .672. Use DRIFT selectively for questions that need an overview and dependent evidence checks.

- **Paired control.** DRIFT won 6 of 18 completeness comparisons with Local plus fallback, including ties in the denominator. The Microsoft Research result was a 78% paired preference in a different benchmark. [Original research post](https://www.microsoft.com/en-us/research/blog/introducing-drift-search-combining-global-and-local-search-methods-to-improve-quality-and-efficiency/)
- **PPR and Hybrid.** PPR led standalone Source Recall at .796, with mixed correctness gains. The Local–Global hybrid raised Correctness to .756 and Source Recall to .926 on the same Golden Set used to select the pair. It remains experimental.
- **Cost.** DRIFT, PPR and Hybrid reuse the common indexes. Across 18 answers DRIFT cost an estimated $0.014320, Local $0.006738 and Hybrid $0.010748. Adding one document took 6.538 s and $0.00037946 through the Local-ready phase, and 14.965 s and $0.00105366 with community refresh.

[Part 6 measurements and reproduction](evaluation/baseline_answers.md#part-6--modern-graphrag) · [DRIFT and PageRank architecture](evaluation/rag_graphrag_architecture.md#drift-retrieves-details-after-a-community-level-orientation)

## Final project · v1.0

The [final project report](evaluation/final_report.md) summarizes the retrieval spectrum, measured gains and regressions, and operating costs. Evaluation's **DRIFT · exploration off** control and the CLI's `drift-off` mode use a single Local search with the same grounded answer generator. [Ablation results and command](evaluation/baseline_answers.md#drift-exploration-ablation)
