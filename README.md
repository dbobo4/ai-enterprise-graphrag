# Enterprise GraphRAG

A knowledge assistant for company documents and uploads with Standard RAG, Multi-step RAG, Local Graph RAG, Global Graph RAG and automatic routing. Answers include source citations.

## Architecture & Design

- Keep HTTP validation in routes, workflows in services and database access at their edges so each can be tested separately.
- Validate shared settings at API startup so configuration errors surface before requests.
- Type streaming events, evaluation results and graph records so their fields are explicit at each boundary.
- Load each document under a stable identity. The same splitter produces 650/65-character passages for vector search and 1,300/130-character passages for graph extraction.
- Keep normalized entity descriptions separate from exact source quotes so entity merges preserve every original reference.
- Publish validated files atomically so parallel requests can reuse the same complete upload.
- Write each document with its chunks in Neo4j. Batch business entities by label and directed relationships by type, using indexed endpoint IDs.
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
- [Eight Cypher exercises for the historical reviewed graph](backend/graph.cypher)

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
- **Global Graph RAG** searches current community reports at level 0. It scores question-specific partial answers and synthesizes the ones that fit the Reduce context.
- **Auto** chooses Standard, Local or Global from the question and shows the selected mode. Multi-step remains directly selectable.
- Evaluation compares Standard, Local and Global on the same 12 built-in questions. Auto and Multi-step can be included as additional runs.

On the 1,300-character HelioWorks graph, Leiden finds 33 level-0 communities and three child communities. The default Global search reads the 33 root reports. [Current results and limitations](evaluation/baseline_answers.md#current-results)

The archived HelioWorks graph has 60 entities, 31 business relationships and 29 isolated entities. At resolution 1.0, seed 42 and size threshold 8, Leiden found 34 level-0 communities and three level-1 communities. Weighted modularity was 0.633 at level 0. Its 34 reports cover the graph. The level-1 view uses 36 reports because it retains branches that ended at level 0. The first build generated all 37 reports in 111 seconds with 16,906 reported tokens. [Part 4 measurements and experiments](evaluation/baseline_answers.md)

The historical Part 4 comparison finished all 36 runs. Standard, Local and Global reached 62.5%, 66.7% and 69.4% required-document coverage respectively. The separate content review found 5, 6 and 3 fully correct answers out of 12. Auto's live routing decisions met the preset criteria on 8 of 12 questions. [Question-level results](evaluation/baseline_answers.md#communities-routing-and-global-controls)

With the project virtual environment active, the following PowerShell command recomputes the community statistics and ten-document estimates from the existing extraction archive.

```powershell
$env:PYTHONPATH = "backend"
python -m app.benchmark part4-stats --seed-dir data/seed --archive evaluation/results/feedback3-chunks-1300.json
```

With backend settings loaded in the shell and the built-in vector, graph and community indexes ready, run the model comparisons and controlled experiments.

```powershell
python -m app.benchmark part4 --seed-dir data/seed --questions evaluation/questions.json --output evaluation/results/part4-1300 --archive evaluation/results/feedback3-chunks-1300.json
```

This command makes API calls and checkpoints answers, phase measurements and reusable Map outputs in the selected output directory's `part4.json`. With `--answers PATH`, it can import already measured Standard and Local answers from the same setup.
