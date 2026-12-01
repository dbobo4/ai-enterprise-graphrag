# Enterprise GraphRAG

A knowledge assistant for company documents and uploads with Standard RAG, Multi-step RAG, Local Graph RAG, Global Graph RAG and automatic routing. Answers include source citations.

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
   docker compose up --build
   ```

3. In Chat, use **Prepare documents** to index the built-in corpus for vector search.
4. Once Neo4j is ready, build the automatic graph for **Local Graph RAG**. This uses OpenAI for extraction and entity embeddings. Repeat the command to reuse cached work.

   ```powershell
   docker compose exec backend python -m app.extraction
   ```

5. In Chat, use **Build community reports** under **Community index** to enable Global Graph RAG for the built-in corpus. The backend uses the pinned `graspologic-native` and `networkx` packages from [requirements.txt](backend/requirements.txt).

6. Open the interfaces:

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

## Part 1  Naive RAG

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

## Part 2 Graph & Schema

- Neo4j document and chunk graph with `CONTAINS` and `NEXT_CHUNK` links
- Typed business entities and edges with exact source quotes in the automatic graph
- Batched, idempotent Neo4j writes
- [Archived Cypher exercises](https://github.com/dbobo4/ai-enterprise-graphrag/blob/ea4197df315d202ef692d1af080343f97a52f61a/backend/graph.cypher)

### Results and observations

- In the November 18 historical baseline, reviewed Graph RAG finished 12/12 questions with 91.7% source coverage and a 5.53 s average response time.
- Multi-hop and global source coverage reached 100%. Q04 was unsupported, and Q12 omitted the 12-month retention rule for public training materials despite finding all expected documents.

Source coverage measures how many expected source documents were retrieved. Answer correctness requires a separate review.

## Part 3 Extraction & Local Search

- Schema-guided entity and relationship extraction with literal source verification and conservative deduplication
- Neo4j vector indexes for concrete entity types, bounded graph traversal and a token-limited context
- Evidence-aware Local search with Standard document fallback and a display of the sources used for the final answer
- Three-mode seed evaluation with a separate downloadable run report

### Results and observations

- The 34 seed documents yield 170 vector passages and 74 graph passages. At 1,300 characters, extraction retained 59 entities and 32 source-supported directed links. This profile recovers the SafeDesk–Beacon Lab assignment and misses Procurement’s NovaCloud contract ownership. [Chunk and traversal experiments](evaluation/baseline_answers.md#feedback-3--chunk-size-and-local-search)
- On the 12 fixed questions, cited passages reduced Local context by 29% against full chunks on the same 1,300-character graph. Pure Local gave five fully supported answers and Local with fallback gave six. Q05 gained the complete relationship chain; Q11 lost one incident cause.
- Multi-step finished Q02 with insufficient evidence. Question-level results and extraction experiments are in [the benchmark report](evaluation/baseline_answers.md).
- In matched source audits, distribution-guided DEQC found 11 vs. 6 errors on HelioWorks and 20 vs. 16 on A Christmas Carol compared with density. Automatic repairs remained unreliable. DEQC stays experimental and outside the application. [DEQC research results](evaluation/deqc.md)

## Part 4 Communities & Global Search

- Hierarchical Leiden groups the extracted business graph and records isolated entities as singletons. Neo4j stores memberships, hierarchy and community reports with verified source references.
- **Global Graph RAG** uses the current community reports. Its selectors share one Map and Reduce path. Reports preserve verified evidence and fit original source passages within the report budget.
- **Auto** chooses Standard, Local or Global from the question and shows the selected mode. Multi-step remains directly selectable.
- The Part 4 benchmark compares Standard, Local and Global on the original 12 built-in questions. Auto and Multi-step can be included as additional runs.

On the 1,300-character HelioWorks graph, Leiden finds 33 level-0 communities and three child communities. Static selection considers all 33 roots, including the 28 singleton communities. [Archived 12-question results](evaluation/baseline_answers.md#previous-12-question-results)

The archived HelioWorks graph has 60 entities, 31 business relationships and 29 isolated entities. At resolution 1.0, seed 42 and size threshold 8, Leiden found 34 level-0 communities and three level-1 communities. Weighted modularity was 0.633 at level 0. Its 34 reports cover the graph. The level-1 view uses 36 reports because it retains branches that ended at level 0. The first build generated all 37 reports in 111 seconds with 16,906 reported tokens. [Part 4 measurements and experiments](evaluation/baseline_answers.md)

The historical Part 4 comparison finished all 36 runs. Standard, Local and Global reached 62.5%, 66.7% and 69.4% required-document coverage respectively. The separate content review found 5, 6 and 3 fully correct answers out of 12. Auto's live routing decisions met the preset criteria on 8 of 12 questions. [Question-level results](evaluation/baseline_answers.md#communities-routing-and-global-controls)

With the project virtual environment active, the following PowerShell command recomputes the community statistics and ten-document estimates from the existing extraction archive.

```powershell
$env:PYTHONPATH = "backend"
python -m app.benchmark part4-stats --seed-dir data/seed --archive evaluation/results/feedback3-chunks-1300.json
```

With backend settings loaded in the shell and the built-in vector, graph and community indexes ready, run the model comparisons and controlled experiments.

```powershell
python -m app.benchmark part4 --seed-dir data/seed --questions evaluation/questions.part5-v1.json --output evaluation/results/part4-1300 --archive evaluation/results/feedback3-chunks-1300.json
```

This command makes API calls and checkpoints answers, phase measurements and reusable Map outputs in the selected output directory's `part4.json`. With `--answers PATH`, it can import already measured Standard and Local answers from the same setup.

## Part 5 – Evaluation & Observability

The HelioWorks Golden Set extends the original 12 questions to 18, with six fact lookups, six multi-hop questions and six synthesis questions. Global questions focus on cross-document themes, patterns and responsibilities. Evaluation uses the built-in corpus. The question file supplies references to the judges after search and answer generation. Run the three main modes from the [Evaluation page](http://127.0.0.1:3000/evaluate) or use the resumable CLI.

```powershell
docker compose exec -T backend python -m app.benchmark golden --output /app/evaluation/results/part5-synthesis
```

The report includes document-level Source Recall, MRR and NDCG at four distinct ranked documents when a document ranking exists. DeepEval scores Contextual Recall, Precision and Relevancy, then separately measures Faithfulness, Answer Relevancy and rubric-based Answer Correctness. Global also measures Source Faithfulness against the original quotations and passages admitted to the selected reports when their provenance can be verified. Search and judging have separate token, cost and timing figures. [Golden Set](evaluation/questions.json) · [Measurements](evaluation/baseline_answers.md)

On the archived first 18-question set, average answer correctness was 0.594 for Standard, 0.728 for Local with fallback and 0.433 for Global. Global's Reduce faithfulness was 0.981 on the 13 questions with context. The high entailment score includes a correctly quoted duration for the wrong event. Reranking improved Standard's ranking and average correctness, with fewer answers receiving a full grade. The limited synthetic set and the judge's scoring variation constrain these results. [Archived question set](evaluation/questions.part5-v1.json) · [18-question comparison](evaluation/baseline_answers.md#part-5--18-question-golden-set)

On the current synthesis set, Answer Correctness was .617 for Standard, .694 for Local with fallback and .628 for Global with simple dynamic selection. Static Global scored .528 on the same reports. Simple dynamic reduced Global application calls from 610 to 67 and preserved the two access deadlines in the Q02 regression. The paired controls also show the reference sources lost during selection and the 12-month detail omitted by Map in the simple selector's numeric Q12 run. [Synthesis measurements](evaluation/baseline_answers.md#feedback-4--synthesis-golden-set)

The Standard control keeps four chunks from a common pool of 12 Qdrant candidates. The optional reranker scores those same candidates against the question and supplies the new top four. Its Apache-2.0 multilingual cross-encoder runs locally on CPU. The model assets are cached under the ignored `evaluation/results/reranker/` directory on first use. The normal Chat Standard mode keeps its current ranking. [Reranker model](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1)

```powershell
docker compose exec -T backend python -m app.benchmark golden --output /app/evaluation/results/part5-synthesis --modes standard-rerank pure-local
```

Production uses simple dynamic selection. It matches hierarchical selection on overall answer correctness, keeps more reference sources and requires fewer calls. Compare all three selectors over the same graph and reports with a separate output directory. Set `GLOBAL_REPORT_SELECTION` to `static`, `dynamic` or `hierarchical` to override the default search mode's report selection.

```powershell
docker compose exec -T backend python -m app.benchmark golden --output /app/evaluation/results/part5-selectors --modes global-static global-dynamic global-hierarchical
```

The router control makes new route decisions and combines them with the saved answers for the selected modes. The checkpoint identifies this as a derived comparison. The Evaluation page can also run the two Auto variants end to end.

```powershell
docker compose exec -T backend python -m app.benchmark golden-routing --output /app/evaluation/results/part5-synthesis
```

### Langfuse Cloud setup

1. Sign in to [Langfuse Cloud](https://cloud.langfuse.com) and create an **Enterprise GraphRAG** project.
2. In the project settings, open **API Keys** and create a key pair. In the local `.env` file, place the public value in `LANGFUSE_PUBLIC_KEY` and the secret value in `LANGFUSE_SECRET_KEY`. Set `LANGFUSE_BASE_URL` to `https://cloud.langfuse.com` or to the official endpoint of your project's region.
3. Recreate the backend so it reads the updated environment.

   ```powershell
   docker compose up -d --no-deps --force-recreate backend
   ```

4. Run one of the modes in Evaluation for live tracing, or replay a completed local comparison below. A replay publishes the saved metrics and answers with a replay label.

   ```powershell
   docker compose exec -T backend python -m app.benchmark golden --output /app/evaluation/results/part5-synthesis --export-experiment
   ```

5. In Langfuse, open **Experiments**, select `HelioWorks standard`, `HelioWorks local-graph` or `HelioWorks global-graph`, and inspect the item results and traces. A live run includes phase observations and model calls. The export status remains pending until Cloud visibility is checked.

Local Evaluation and its checkpoints are available without keys. Langfuse experiments are restricted to the maintained synthetic seed corpus and Golden Set. [SDK experiments](https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk) · [Regional endpoints](https://langfuse.com/security/data-regions)

For a network that performs HTTPS inspection, the backend build accepts the local trusted root certificate as a BuildKit secret. Use your trusted PEM path in place of `trusted-root.pem`. The resulting local image uses that certificate for both dependency installation and runtime HTTPS verification.

```powershell
docker build --secret id=local_ca,src=trusted-root.pem -t ai-enterprise-graphrag-backend:latest backend
```
