# Enterprise GraphRAG architecture guide

## System overview

Retrieval-augmented generation (RAG) finds source evidence before a large language model (LLM) writes the answer. **Standard RAG** finds relevant text. **Multi-step RAG** uses verified intermediate answers to drive further searches. **Local Graph RAG** follows entity relationships back to text, and **Global Graph RAG** combines answers from community reports to cover the wider corpus. **Auto** chooses Standard, Local or Global from the question. Each route returns an answer with source references.

```mermaid
flowchart TB
    subgraph Ingest["Prepare and index evidence"]
        direction TB
        Files["Built-in documents or uploads"] --> Load["Load text and document identity"]
        Load --> Vectors["Split for vector search and embed passages"]
        Load --> GraphChunks["Split for graph extraction"]
        GraphChunks --> Documents["Prepare document and graph chunk links"]
        GraphChunks -.-> Extract["Extract structured facts when requested"]
        Vectors --> Qdrant[("Qdrant")]
        Documents --> Neo4j[("Neo4j")]
        Extract --> Verify["Validate and merge facts"]
        Verify --> EntityVectors["Embed entity names and descriptions"]
        EntityVectors --> Neo4j
        Neo4j --> Detect["Detect communities when requested"]
        Detect --> Reports["Generate community reports"]
        Reports --> Neo4j
    end
    Ingest -. Indexed evidence .-> Retrieve
    subgraph Retrieve["Retrieve and answer"]
        direction TB
        Question["User question"] --> Standard["Standard RAG · Qdrant"]
        Question --> Multi["Multi-step RAG · Qdrant"]
        Question --> Local["Local Graph RAG · Neo4j"]
        Question --> Global["Global Graph RAG · Community reports"]
        Question --> Auto["Auto · Choose a search"]
        Auto -.-> Standard
        Auto -.-> Local
        Auto -.-> Global
        Standard --> Context["Evidence context"]
        Multi --> Context
        Local --> Context
        Local -. Insufficient graph evidence .-> Standard
        Global --> Map["Map + rank + pack"]
        Map --> Reduce["Reduce from the selected partial answers"]
        Reduce --> Answer
        Context --> Model["Generate a grounded answer"]
        Model --> Answer["Answer, sources and optional used subgraph"]
    end

    classDef db fill:#eee8ff,stroke:#7955a7,color:#271b3b
    classDef text fill:#e0f2fe,stroke:#427fa8,color:#142d40
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    class Qdrant,Neo4j db
    class Load,Context text
    class Verify,EntityVectors,Detect,Reports entity
```

The guide follows one **fictional seed corpus**. Its filenames and sentences are chosen for teaching. The UUIDs and token counts are computed from the example text. The extraction records, vectors, retrieval scores and generated answers are illustrative fixtures.

| File | Original text | Question it helps answer |
|---|---|---|
| `employees.md` | Anna works in Finance. | Which department does Anna work in? |
| `contracts.md` | Finance owns the contract with Orion. | Which vendor has a contract owned by Finance? |
| `projects.md` | Orion supplies Project Atlas.<br>Peter leads Project Atlas. | Who supplies or leads Atlas? |

The main question is **Which vendor's contract is managed by Anna's department?** To answer it, the system needs both Anna’s department and the vendor whose contract that department owns.

## Documents and chunking

The built-in loader reads UTF-8 Markdown recursively under `data/seed`. **Prepare documents** synchronizes those chunks to Qdrant. The separate `python -m app.extraction` command publishes the built-in documents, their chunks and the extracted facts to Neo4j. Uploads accept TXT, MD, PDF, DOCX, HTML and XLSX up to 10 MiB. A format-specific loader yields text and any available location metadata. For example, a PDF loader yields page text, and the spreadsheet loader emits nonempty sheets with cached cell values separated by ` | `.

```mermaid
flowchart TB
    Seed[["Built-in Markdown"]] --> Load["Read text"]
    Upload[["Uploaded file"]] --> Parse["Format-specific loader"]
    Parse --> Load
    Load --> Split["Recursive text splitter, parameterized by size"]
    Split --> Vector["Vector passages · 650 characters / 65 overlap"]
    Split --> Graph["Graph passages · 1,300 characters / 130 overlap"]
    Vector --> Qdrant[("Qdrant")]
    Graph --> Proof["Original text for graph evidence in Neo4j"]
    classDef document fill:#e8ecf6,stroke:#657598,color:#202c43
    classDef chunk fill:#e0f2fe,stroke:#427fa8,color:#142d40
    class Seed,Upload document
    class Vector,Graph,Proof chunk
```

Standard and Multi-step retrieve passages of up to **650 characters** with **65 characters** of target overlap. Graph extraction uses the same splitter with `GRAPH_CHUNK_SIZE` (default **1,300 characters**) and one tenth of that size as target overlap (**130 characters**). A longer passage can bring two actors and the sentence connecting them into one extraction request. The splitter prefers paragraph boundaries, newlines and spaces before splitting individual characters, so actual overlap depends on the text.

Consider a longer Atlas log with 12 lines following the pattern `Project Atlas coordination log entry 01 records vendor status.` The real splitter produces a 629-character chunk with lines 01–10 and a 188-character chunk with lines 10–12. Line 10 is visible in both.

```mermaid
flowchart TB
    Original[["Atlas log · lines 01–12"]]
    Original --> First["Chunk 0 · lines 01–09 + 10 · 629 chars"]
    Original --> Second["Chunk 1 · line 10 + lines 11–12 · 188 chars"]
    First --- Repeated["Shared line 10"]
    Second --- Repeated
    classDef document fill:#e8ecf6,stroke:#657598,color:#202c43
    classDef chunk fill:#e0f2fe,stroke:#427fa8,color:#142d40
    classDef focus fill:#fff1cf,stroke:#9c681d,color:#3c2913
    class Original document
    class First,Second chunk
    class Repeated focus
```

The three short files each produce one chunk in either branch. For the teaching example, configure the graph splitter to the legacy 650/65 profile to reproduce the short citations and the exact context token counts shown below. The two sentences in `projects.md` share a chunk, with a single line break between them.

| Alias | Citation | Stable chunk UUID |
|---|---|---|
| A | `employees.md#0` | `547e48ba-7200-54ad-875a-1423492d9252` |
| B | `contracts.md#0` | `e991e371-df4d-54b3-b11a-deabb77362b1` |
| C | `projects.md#0` | `0449e2bd-8cc5-52f4-b877-03813b41668d` |

A citation identifies the actual passage used. At 650/65 the reference is the source path and zero-based ordinal. Its storage ID is UUIDv5 in the URL namespace over `origin:index:SHA-256-of-text`, using `seed:<relative path>` or `upload:<SHA-256 of file bytes>` as the origin. This preserves existing Qdrant points, graph evidence and cached extractions at that profile.

For a different graph split, the profile is included in both the origin and the citation. At 1,300/130, B has graph reference `contracts.md#graph-1300-130:0` and UUID `56163fed-f139-550b-bd73-c28a4e239fa5`. Its vector reference remains `contracts.md#0`. A long document can now have different boundaries at position zero, or different numbers of chunks altogether. Neo4j stores the original graph passage. The two branches share the **document** identity, which Evaluation uses when scoring source coverage.

Each passage carries its source, document identifier, position and seed/upload kind. A page or sheet can supply location metadata. Identical uploaded bytes retain the original accepted filename. The Qdrant index depends only on the vector passages.

*In the code* · `split_document()` assigns `Document.id` and the citation profile. `seed_chunks()` and `seed_graph_chunks()` choose the seed passages for each index. `read_pages()` and `upload_document()` do the same for a saved upload. [Chunking and IDs](../backend/app/rag.py) · [Upload loading](../backend/app/uploads.py)

## Vector indexing

An embedding represents a text passage as a vector. Texts with related meanings can have nearby vectors even when their wording differs. The configured `text-embedding-3-small` model produces **1,536 coordinates** per chunk or query. For the worked cosine calculation later in the guide, imagine the chunk vectors have just two coordinates.

| Chunk | Toy vector | Embedded input |
|---|---:|---|
| A | `[1, 0]` | Anna works in Finance. |
| B | `[3, 4]` | Finance owns the contract with Orion. |
| C | `[4, 3]` | Both Atlas sentences in the same chunk |

Qdrant’s `enterprise_seed_text_embedding_3_small_v1` collection stores each chunk as a vector point. The UUID is the point ID, the vector is indexed with cosine similarity, and the payload holds `page_content` and nested `metadata`. A search result therefore gives the application the text and citation data in one lookup.

Synchronization compares the desired UUIDs with the indexed UUIDs in the same scope. It embeds missing chunks and removes obsolete points in that scope. A built-in sync leaves uploads alone. An upload sync targets only that document, so repeating it can reuse current vectors and complete missing writes.

*In the code* · `sync_points()`, `ensure_collection()` and `embeddings()`. [Vector indexing](../backend/app/rag.py) · [Model and dimension settings](../backend/app/config.py)

## Knowledge graph construction

### Extract entities and directed relationships

A chunk is short enough for a focused extraction. The model receives its text and instructions to identify named entities, describe them briefly, and support each entity and relationship with an exact quote. In normal operation the structured reply follows the business schema.

| Relationship | Direction |
|---|---|
| `HAS_DEPARTMENT` | Company → Department |
| `WORKS_IN` | Person → Department |
| `LEADS` | Person → Project |
| `SUPPLIES` | Vendor → Project |
| `AFFECTS` | Incident → Project |
| `APPROVES` | Department → Policy |
| `OWNS_CONTRACT` | Department → Vendor |

Chunk A can yield this entity list.

| Index | Label | Name | Example description | Quote |
|---:|---|---|---|---|
| 0 | Person | Anna | Works in Finance | Anna works in Finance. |
| 1 | Department | Finance | Anna’s department | Anna works in Finance. |

| Kind | Start | End | Relationship’s own quote |
|---|---:|---:|---|
| `WORKS_IN` | 0 | 1 | Anna works in Finance. |

The `start` and `end` values are positions in **this reply’s entity list**. They let the model connect entities within the chunk before the application knows which global nodes they will become.

```mermaid
flowchart LR
    Anna["0 · Person · Anna"] -->|WORKS_IN| Finance["1 · Department · Finance"]
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    class Anna,Finance entity
```

| Extraction mode | What the model receives | Role in the project |
|---|---|---|
| `schema` | One chunk and the allowed labels and directed relationships | Automatic graph construction and baseline measurement |
| `free` | One chunk and the same structured record shape, with open type names | Comparison with schema-constrained extraction |
| `gleaning` | One chunk, the schema and that chunk’s prior accepted extraction | Find additional supported claims for the benchmark |

Gleaning receives the previous extraction for the **same chunk**. It uses the original chunk as evidence and the earlier reply to see what has already been extracted.

### Validate the reply

The reply must first parse into typed entities and relationships. Schema validation then checks labels and relationship types, nonblank names and descriptions, valid surviving endpoint indexes, compatible endpoint labels and literal quotes in the original chunk. An entity name must occur as a whole name in the normalized chunk text. When an entity is rejected, accepted entities are reindexed and relationships referring to rejected endpoints are discarded.

For A, `WORKS_IN(0, 1)` with the sentence shown above passes. `LEADS(0, 1)` fails because Finance is a Department. An otherwise valid `WORKS_IN` with `Anna works in finance.` fails the literal quote check because the supplied excerpt capitalizes Finance.

These checks establish structure and traceability. Semantic support is a separate question. For example, `Peter leads Project Atlas.` occurs in C and would pass the literal quote check if attached to `Orion SUPPLIES Project Atlas`. The sentence itself supplies evidence about Peter’s role. The extraction prompt asks for explicit support. Mechanical validation checks that the quote exists in the right chunk. A parsed reply can contribute just its valid records. A failed reply stops publication of the extraction batch.

### Merge occurrences into one graph

The chunk replies yield seven entity occurrences and four relationships.

| Chunk | Entities in local order | Directed connections |
|---|---|---|
| A | Anna, Finance | `0 WORKS_IN 1` |
| B | Finance, Orion | `0 OWNS_CONTRACT 1` |
| C | Orion, Project Atlas, Peter | `0 SUPPLIES 1`, `2 LEADS 1` |

The merge key is **label + normalized name** in the built-in scope. Name normalization handles Unicode, case, whitespace and trailing periods. A deterministic UUIDv5 with a seed or upload prefix gives each key a stable entity ID. Upload keys also include the document’s canonical source, so two uploads with the same entity name stay separate. Benchmarks can keep occurrences apart by adding the chunk UUID and entity position to the key.

The builder processes chunks in source and chunk order. It maps each local index to the corresponding entity ID, keeps the first display name, and accumulates distinct descriptions and exact proofs. For example, Finance can retain both `Owns the Orion contract` from B and `Anna’s department` from A, in that source order. A relationship uses the key `(start entity ID, kind, end entity ID)`, with a separate list of its own proofs. Repeating an edge can add a new source without creating a duplicate edge.

```mermaid
flowchart TB
    subgraph Raw["Before · 7 entity occurrences"]
        direction LR
        A1["A · Anna"] -->|WORKS_IN| F1["A · Finance"]
        F2["B · Finance"] -->|OWNS_CONTRACT| O1["B · Orion"]
        O2["C · Orion"] -->|SUPPLIES| T1["C · Atlas"]
        P1["C · Peter"] -->|LEADS| T1
    end
    Raw --> Merge["Merge by label and normalized name"]
    Merge --> Joined
    subgraph Joined["After · 5 entities and 4 relationships"]
        direction LR
        A["Anna"] -->|WORKS_IN| F["Finance"]
        F -->|OWNS_CONTRACT| O["Orion"]
        O -->|SUPPLIES| T["Project Atlas"]
        P["Peter"] -->|LEADS| T
    end
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    class A1,F1,F2,O1,O2,T1,P1,A,F,O,T,P entity
```

Deduplication is an identity decision governed by the key. Entity similarity comes into play later, when a question needs relevant starting points.

### Embed the merged entities

An entity vector is computed from `name + newline + joined descriptions`. With a name and description together, the query can find Finance through words about contracts, even if it never mentions Finance by name. Claim text and original quotes remain available separately for evidence.

```mermaid
flowchart LR
    Anna["Anna · Person"] --> AnnaText["Anna + Works in Finance"] --> AnnaVec["Toy vector · [0.9, 0.1, 0.2]"]
    Finance["Finance · Department"] --> FinanceText["Finance + joined descriptions"] --> FinanceVec["Toy vector · [0.7, 0.4, 0.3]"]
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    classDef vector fill:#eee8ff,stroke:#7955a7,color:#271b3b
    class Anna,Finance entity
    class AnnaVec,FinanceVec vector
```

The real vectors are 1,536-dimensional, like the chunk vectors. Each eligible Neo4j entity label has its own cosine vector index in each extraction scope. The model, entity ID, name and joined description must match before the stored vector is reused. A change only to the quote list can reuse the existing vector.

*In the code* · `extract_chunk()` reads the cache or requests a structured response, then calls `validate_extraction()`. `build_graph()` derives stable entity IDs as it merges facts, and `publish()` reuses or creates embeddings before writing the graph. [Extraction and graph construction](../backend/app/extraction.py) · [Entity labels, relationship schema and vector reuse](../backend/app/graph_store.py)

## Neo4j storage and synchronization

Neo4j holds a **document graph** and a **knowledge graph**. Real document edges record ownership and order. Real knowledge edges record business relationships, such as Finance owning Orion’s contract. Evidence refers to the source graph through properties. A dashed arrow below shows how the application resolves such a reference.

```mermaid
flowchart TB
    subgraph Facts["Knowledge graph"]
        direction LR
        Finance["Finance · Department"] -->|OWNS_CONTRACT| Orion["Orion · Vendor"]
    end
    Facts -.- Proof["Edge properties<br/>source + quote + chunk UUID"]
    Proof -.-> Chunk
    File[["contracts.md · Document"]] -->|CONTAINS| Chunk["B · Chunk 0"]
    First["Longer document · Chunk i"] -->|NEXT_CHUNK| Next["Same document · Chunk i + 1"]
    classDef document fill:#e8ecf6,stroke:#657598,color:#202c43
    classDef chunk fill:#e0f2fe,stroke:#427fa8,color:#142d40
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    classDef evidence fill:#fff1cf,stroke:#9c681d,color:#3c2913
    class File document
    class Chunk,First,Next chunk
    class Finance,Orion entity
    class Proof evidence
```

Each sample file has one chunk. The pair marked `i` and `i + 1` illustrates how a longer file gets a `NEXT_CHUNK` edge.

| Stored element | Main properties and structure |
|---|---|
| `Document` node | Stable `id`, `source`, `document_id`, `dataset` and available file metadata |
| `Chunk` node | Graph-passage UUID as `id`, zero-based `chunk`, `text`, `dataset`, profile-specific citation when needed and optional location metadata |
| `CONTAINS` / `NEXT_CHUNK` | Directed edges from document to chunk or from a chunk to its successor within the same document, with `dataset` |
| Business entity node | Concrete business label, `id`, `name`, joined `description`, `dataset`, `seed_embedding` or `upload_embedding`, and proofs. An uploaded entity also carries `upload_document_id`. |
| Business relationship | Directed typed edge with `dataset` and its own proofs |
| Proof properties | Three aligned arrays called `evidence_sources`, `quotes` and `chunk_ids`. Entries at the same position form one proof. |

When a seed passage cited by the historical reviewed graph is retired, Neo4j preserves `(:HistoricalDocument)-[:CONTAINS]->(:HistoricalChunk)` so exercise 8 can still follow the original quote. Active retrieval reads the current `Document` and `Chunk` nodes. [Historical Cypher exercises](../backend/graph.cypher)

The document datasets `helioworks-seed-v1` and `uploads` supply evidence to `extracted-seed` and `extracted-uploads` respectively. Constraints keep node IDs unique within labels. Each document reaches Neo4j with its chunk records. The writer creates the ownership edges, orders the chunks by ordinal and writes `NEXT_CHUNK` from each predecessor to its successor. For business facts, the writer batches entities by label and relationships by kind. The schema supplies the endpoint labels for each directed relationship.

**Caching and publishing serve different purposes.** The SQLite extraction cache keeps the parsed model reply, usage and timing. Its key identifies the model request by model, prompt, strict output schema, input and maximum output tokens. Gleaning includes the previous extraction in that input. Existing chunk-specific keys still work and take precedence for the original chunk if older independent requests produced different valid replies. A repeated request can reuse the reply and apply current validation. A per-key lock avoids duplicate concurrent extraction requests for that key.

Neo4j keeps a publication marker with the ordered chunk-ID fingerprint, the accepted-fact snapshot and the embedding model. The fingerprint tells retrieval whether the seed graph matches the current graph passages. The vector corpus manifest is computed from its separate search passages. The snapshot and model help detect whether a publication changed. Within the write transaction, the application updates the marker, synchronizes the seed document graph when needed, checks that every claimed source owns the chunk with the exact quote, writes facts, and removes obsolete records only in the scope being synchronized. A failed proof rolls the transaction back.

An upload validates and saves the file, then indexes its vector passages in Qdrant. The graph branch uses the graph passages from the same parsed pages. Optional extraction publishes the business facts with their source evidence. Each database synchronizes within the document scope, so a retry can reuse the saved file and existing vectors. Previously published evidence still resolves to its original text until the corresponding business graph is replaced.

*In the code* · `document_rows()`, `write_documents()`, `write_knowledge_graph()`, `sync_upload()` and `write_extracted()`. [Neo4j storage](../backend/app/graph_store.py) · [Upload orchestration](../backend/app/uploads.py)

## Community indexing

### Project an undirected business graph

Community indexing starts from the automatic knowledge graph already published in Neo4j. The detector needs entity IDs and edge weights. Document nodes, chunks, technical links and vectors stay outside this projection. For each distinct business triple, the projection gives its unordered endpoint pair one unit of weight. Two different triples on the same pair add two units. Multiple quotes for the same triple still contribute one unit. The original directed edges and their evidence remain available for the reports.

In the example, Finance → Orion and Orion → Atlas become two undirected links. The same projected path connects Anna, Finance, Orion, Atlas and Peter. This lets the partition use structural proximity. The report still distinguishes who owns the contract, who supplies the project and who leads it.

```mermaid
flowchart LR
    subgraph Business["Directed facts and evidence"]
        F["Finance"] -->|OWNS_CONTRACT| O["Orion"]
        O -->|SUPPLIES| A["Project Atlas"]
        P["Peter"] -->|LEADS| A
    end
    subgraph Projection["Weighted clustering input"]
        U["Finance"] ---|1| V["Orion"]
        V ---|1| W["Project Atlas"]
        W ---|1| X["Peter"]
    end
    Business --> Projection
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    class F,O,A,P,U,V,W,X entity
```

### Detect and interpret the hierarchy

The hierarchical Leiden implementation first finds a coarse partition. It then runs the algorithm inside communities that meet the size threshold, retaining the returned parent and child assignments. The default resolution is **1.0**, the seed is **42**, and the inclusive size threshold is **8**. A community that cannot be usefully split can remain at or above that size. The implementation processes all connected components and supplies a sorted input. An entity with no usable links has its own marked singleton community. [Native Leiden package](https://pypi.org/project/graspologic-native/1.3.1/)

For the undirected projection, weighted modularity compares internal edge weight with the internal weight expected from the communities’ total degrees:

$$
Q = \sum_C \left(\frac{L_C}{m} - \gamma\left(\frac{K_C}{2m}\right)^2\right).
$$

Here $m$ is the total edge weight, $L_C$ the weight of edges internal to community $C$, $K_C$ the sum of its weighted degrees and $\gamma$ the resolution. Each internal edge adds weight once to $L_C$ and twice to $K_C$. With the toy path Anna—Finance—Orion—Atlas—Peter, a split after Finance has $L_1=1$, $L_2=2$, $K_1=3$, $K_2=5$ and $m=4$. At $\gamma=1$, its modularity is $0.75-34/64=0.21875$. A larger resolution makes the degree-based penalty stronger and generally favors smaller groups. Use a shared resolution when comparing partitions by modularity. On an edgeless graph the score is undefined. [Weighted modularity formula](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.community.quality.modularity.html) · [Hierarchical Leiden](https://graspologic-org.github.io/graspologic/reference/reference/partition.html)

Consider a level-0 community with Anna and Finance and a second one with Orion, Atlas and Peter. If the second community splits, a level-1 view uses its children and keeps the first community. This branch-wise selection still represents all five entities exactly once. It needs no duplicate copy of the unsplit branch.

```mermaid
flowchart TB
    C0["Level 0 · Anna, Finance"]:::chosen
    C1["Level 0 · Orion, Atlas, Peter"]
    C1 --> D0["Level 1 · Orion"]:::chosen
    C1 --> D1["Level 1 · Atlas, Peter"]:::chosen
    Key["Highlighted communities form the level-1 selection"]:::chosen
    classDef chosen fill:#e4f3e5,stroke:#548668,color:#183324
```

Neo4j stores the communities, their entity memberships and the hierarchy within a knowledge graph scope. A community's deterministic ID comes from its level and its sorted entity IDs. Each community holds its own title, summary and source references. Built-in results and results for individual uploads stay in separate scopes.

```mermaid
flowchart LR
    Original["Existing business entity"] -->|MEMBER_OF| Coarse["Community · level 0"]
    Original -->|MEMBER_OF| Fine["Community · level 1"]
    Fine -->|SUBCOMMUNITY_OF| Coarse
    Index["CommunityIndex · scope, graph snapshot, configuration"] -->|HAS_COMMUNITY| Coarse
    Index -->|HAS_COMMUNITY| Fine
    Coarse -. References .-> Chunk["Original evidence chunks"]
    Fine -. References .-> Chunk
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    classDef chunk fill:#e0f2fe,stroke:#427fa8,color:#142d40
    class Original,Coarse,Fine entity
    class Chunk chunk
```

Solid arrows are stored relationships. Dotted arrows show report citations backed by exact chunk UUIDs. A source change can therefore invalidate a report even when the document keeps the same filename and chunk position. The same entity can belong to a parent and a child. Membership is read from the relationships, so the index can derive community sizes for display.

### Build source-backed reports from leaves to roots

The report generator uses entity descriptions, directed relationships and literal quotes that resolve to the original chunks. This includes supported edges between communities. For example, the Finance–Orion relationship can appear in reports on either side of that link with the verified quote “Finance owns the contract with Orion.” from `contracts.md#0`. The model returns a title, summary and source references. The application checks that the references come from the evidence supplied to that call.

A community whose facts fit within the 2,400-token evidence budget uses those facts directly, even when it has children. An oversized parent uses its children's reports and relevant links between the child communities or out to neighboring communities. If the input remains oversized, the generator keeps a deterministic selection of evidence within budget and tracks the omissions. Each finer community therefore has a report available for level comparisons and dynamic selection.

```mermaid
flowchart TB
    Graph["Business facts + verified quotes"] --> Budget{"Do the community facts fit?"}
    Budget -->|Yes| Direct["Use original facts"]
    Budget -->|No, with children| Rollup["Use child reports + links between children"]
    Budget -->|No, leaf| Bound["Fit a deterministic evidence selection"]
    Rollup --> Bound
    Direct --> Generate["Generate title, summary and citations"]
    Bound --> Generate
    Generate --> Verify["Check cited references against allowed sources"]
    Verify --> Store[("Publish complete index in Neo4j")]
    classDef evidence fill:#fff1cf,stroke:#9c681d,color:#3c2913
    classDef db fill:#eee8ff,stroke:#7955a7,color:#271b3b
    class Graph,Verify evidence
    class Store db
```

The report cache keys include the report input, model, prompt, schema and relevant settings. A second build can reuse the complete index when the graph snapshot and configuration still match. A changed graph makes the old reports stale. Publication verifies the snapshot again before replacing the selected scope in a transaction, so a failed model call or write cannot publish just part of the new index. The trigger is explicit for both the built-in corpus and extracted uploads.

*In the code* · `detect_communities()` builds the projection and hierarchy, and `summarize_communities()` generates reports. `build_community_index()` checks freshness and orchestrates the build. The graph store supplies the original evidence and owns publication and readback. [Community indexing](../backend/app/communities.py) · [Neo4j storage](../backend/app/graph_store.py)

## Standard RAG retrieval

Standard RAG handles the question in one vector lookup. It embeds the question with the same model used for the chunks, then requests the top `k` matches from Qdrant. The Chat UI sends `k = 4`, and the vector API accepts 1–12. The default chat lookup covers built-in chunks and uploads. A filename restricts it to uploads with that exact saved name, ignoring case. For older entries the last component of the source path supplies the name. If no upload matches, there is no vector lookup or final model call.

The toy query vector for the main question is `[1, 0]`. Cosine similarity compares vector directions. The dot product gives their alignment, and dividing by both lengths removes the effect of scale.

$$
\operatorname{cos}(q,x)=\frac{q\cdot x}{\lVert q\rVert\,\lVert x\rVert}
$$

For B, the dot product of `[1, 0]` and `[3, 4]` is 3. Their lengths are 1 and 5, since $\sqrt{3^2+4^2}=5$. The result is $3/(1\cdot5)=0.60$. The same calculation gives C a score of 0.80 and A a score of 1.00.

| Rank | Chunk | Toy cosine | With `k = 2` |
|---:|---|---:|---|
| 1 | A · Anna’s department | 1.00 | Included |
| 2 | C · Atlas supplier and lead | 0.80 | Included |
| 3 | B · Finance’s contract | 0.60 | Outside the cutoff |

```mermaid
flowchart TB
    Question["Question about Anna’s department"] --> Embed["Toy query · [1, 0]"]
    Embed --> Search[("Qdrant · cosine")]
    Search --> Rank["A 1.00, C 0.80, B 0.60"]
    Rank --> Include["Keep A and C"]
    Include --> Prompt["Full chunks with source labels"]
    classDef db fill:#eee8ff,stroke:#7955a7,color:#271b3b
    classDef chunk fill:#e0f2fe,stroke:#427fa8,color:#142d40
    class Search db
    class Include chunk
```

For this teaching lookup, the model receives A and C in retrieval order.

```text
[Source: employees.md#0]
Anna works in Finance.

[Source: projects.md#0]
Orion supplies Project Atlas.
Peter leads Project Atlas.
```

The excerpts identify Anna’s department and the Atlas supplier. The contract ownership needed to connect the two is in B. A grounded answer should report insufficient evidence for the main question. For the direct question **Who leads Project Atlas?**, C supports **Peter**. This is the trade-off of a single ranking of pieces of text. With all three chunks retrieved, Standard RAG can also answer the main question.

*In the code* · Both Standard chat paths use `search_chunks()`, which calls `make_retriever()` with the optional filename filter. `source_context()` formats the text for generation and `source_citations()` formats the references for the client. [Vector retrieval](../backend/app/rag.py) · [Chat dispatch](../backend/app/chat.py)

## Multi-step RAG retrieval

Multi-step RAG treats the intermediate result as a more precise search term. The planner returns 1–3 ordered search questions. The first stands alone. A dependent step contains the literal `{previous_answer}` once and uses the immediately preceding verified value.

| Step | Planned search | Verified value and evidence |
|---|---|---|
| 1 | Which department does Anna work in? | **Finance** from `employees.md#0`, “Anna works in Finance.” |
| 2 | Which vendor has a contract owned by `{previous_answer}`? | The search substitutes **Finance**. **Orion** is verified against `contracts.md#0`, “Finance owns the contract with Orion.” |

```mermaid
flowchart TB
    Q["Which vendor’s contract is managed by Anna’s department?"] --> Plan["Plan two ordered searches"]
    Plan --> S1["Search Qdrant for Anna’s department"]
    S1 --> A["Extract and verify Finance in A"]
    A --> S2["Search Qdrant for the contract owned by Finance"]
    S2 --> B["Extract and verify Orion in B"]
    B --> Context["Collect full retrieved chunks in first-seen order"]
    Context --> Model["Answer the original question"]
    A -.-> Stop["Stop if evidence stays unverified"]
    B -.-> Stop
    classDef evidence fill:#fff1cf,stroke:#9c681d,color:#3c2913
    classDef chunk fill:#e0f2fe,stroke:#427fa8,color:#142d40
    class A,B evidence
    class Context chunk
```

After each lookup, the fact extractor receives **that step’s returned chunks**. Its structured reply provides a short value, source reference and quote. The source reference must identify one of those chunks. The quote must match the chunk and contain the value after limited normalization for differences such as case, whitespace, dashes and markup. Word and numeric boundaries prevent a partial match from passing as the whole fact. These checks give substitution a specific source while leaving semantic interpretation to the model.

Recognized structured-output failures in the plan receive one retry. The fact extractor can also retry once on invalid output or unverified evidence, using the same excerpts. If a step finds nothing or its fact stays unverified, the workflow returns insufficient evidence with the collected sources and skips final generation. A repeated structured-output exception remains an error.

In the successful example, the final model receives the original question and the full text of A and B, plus any other chunks retrieved by the steps. It sees one copy per source and chunk position, in first-seen order. The intermediate values guide the searches. The source chunks support the answer **Orion**, with A linking Anna to Finance and B linking Finance to Orion.

*In the code* · `QueryPlan`, `GroundedFact`, `supported_value()`, `multi_step_documents()` and `multi_step_answer()`. [Multi-step retrieval](../backend/app/chat.py)

## Local Graph RAG retrieval

### Find the starting entities

The main question gets a query embedding using the same model as the entity embeddings. Neo4j searches the cosine vector indexes for entities in available extraction datasets. A seed graph is ready when it has vectors, the marker matches the current seed fingerprint and embedding model, and all seed entity indexes are online. Chat can also search the upload graph when it has vectors and its indexes are online. Evaluation searches the seed graph only.

The default anchor count is **4**. For this example, set it to **1** so each hop is easy to follow. Each active index is asked for up to `k + 1` candidates. The query filters by dataset and merges the index results, ordering by descending score and then entity ID. It keeps at most `k + 1` globally and the application uses the first `k` as anchors. The extra result indicates whether `k` cut off another candidate. The scores below are illustrative values on Neo4j’s 0–1 vector-index scale. `vector.similarity.cosine` uses the corresponding similarity scale for neighbors. Identical vectors score 1, orthogonal vectors 0.5 and opposite vectors 0.

```mermaid
flowchart LR
    Q["Question embedding"] --> Indexes[("Neo4j entity indexes")]
    Indexes --> Rank["Toy candidate order<br/>Anna .90 · Finance .71<br/>Orion .62 · Atlas .21 · Peter .17"]
    Rank --> A["Anchor · Anna .90"]
    Rank -.-> Cutoff["Finance is the extra result at k = 1"]
    classDef db fill:#eee8ff,stroke:#7955a7,color:#271b3b
    classDef anchor fill:#ead9f9,stroke:#7955a7,color:#271b3b,stroke-width:3px
    class Indexes db
    class A anchor
```

Only Anna starts with her index score in this run. Finance and Orion will later receive scores from traversal. The Local Graph Chat route uses `LOCAL_GRAPH_TOP_K` for anchors. Vector modes use their own chunk count.

### Expand the neighborhood one hop at a time

The **frontier** is the set of nodes first reached in the previous hop, initially the anchors. For each frontier node, Neo4j follows business relationships in either direction within its scope, filters out visited nodes, and groups matches by neighboring entity. Two different relationships to Finance still consume only one neighbor slot. An eligible entity needs a finite, nonzero vector with the right dimension. Neo4j ranks unique neighbors by similarity to the question, breaking ties by entity ID. It requests one extra candidate per frontier node to record when the limit excluded an eligible entity.

```mermaid
flowchart TB
    subgraph H0["Hop 0 · starting frontier"]
        direction LR
        A0["Anna · anchor"]
    end
    subgraph H1["Hop 1 · expand Anna"]
        direction LR
        A1["Anna · expand"] -->|WORKS_IN| F1["Finance · new"]
    end
    subgraph H2["Hop 2 · expand Finance"]
        direction LR
        A2["Anna"] -->|WORKS_IN| F2["Finance · expand"]
        F2 -->|OWNS_CONTRACT| O2["Orion · new"]
    end
    subgraph H3["Hop 3 · expand Orion"]
        direction LR
        A3["Anna"] -->|WORKS_IN| F3["Finance"]
        F3 -->|OWNS_CONTRACT| O3["Orion · expand"]
        O3 -->|SUPPLIES| T3["Project Atlas · new"]
    end
    H0 --> H1 --> H2 --> H3
    classDef anchor fill:#ead9f9,stroke:#7955a7,color:#271b3b,stroke-width:3px
    classDef frontier fill:#e0f2fe,stroke:#427fa8,color:#142d40,stroke-width:3px
    classDef current fill:#e0f2fe,stroke:#427fa8,color:#142d40,stroke-dasharray:5 3
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    class A0,A1,A2,A3 anchor
    class F1,O2,T3 frontier
    class F2,O3 current
    class F3 entity
```

Purple highlights the anchor. A solid blue border marks newly reached nodes, which become the next frontier. A dashed blue border marks a frontier node being expanded. Green marks other previously reached nodes. At hop 3, Atlas is discovered. Reaching Peter through the incoming `Peter -LEADS-> Project Atlas` edge would require expanding Atlas at hop 4. The search stops at three hops.

| Limit | Current value | What it bounds |
|---|---|---|
| Anchors | Default 4, configurable 1–16 | Start nodes across active indexes |
| Hops | Default 3, configurable 1–3 | Frontier expansions |
| Neighbors | 12 unique, unvisited entities per frontier node | Highest query-to-entity similarities within each neighborhood |
| Candidate graph | 64 nodes, 96 directed edges | Selected entities and the highest-ranked business relationships connecting them |
| Proof lookup | 128 distinct chunk IDs | Original text fetched for candidate proofs |
| Context budget | Default 3,000 tokens, configurable 256–12,000 | The graph facts and excerpts assembled for the answer |

A new entity can be reached from two parents in the same hop. It receives the better candidate score before competing for the remaining node capacity. Only these newly admitted entities form the next frontier. The visited set grows every hop, so cycles cannot consume slots or send the search back along the same path.

Once the nodes are known, one batched query collects their **induced subgraph**. Every original directed business relationship whose two endpoints were selected and belong to the same scope qualifies. An edge between two anchors or between two branches can therefore contribute evidence even though traversal never followed it. When more than 96 relationships qualify, higher-ranked edges take priority and diagnostics record the cap.

### Score nodes and rank facts

The question gives each candidate a direct similarity $r$. The parent supplies a second signal $p$ through its relationship to the candidate. A high-scoring parent can lead to a useful intermediary even when that intermediary's own description hardly mentions the question. The controlled comparison evaluates three scores on the same traversal.

| Scoring condition | Neighbor score | Example for Finance, with $p=0.90$ and $r=0.71$ |
|---|---|---:|
| Propagation | $0.85p$ | 0.7650 |
| Semantic | $r$ | 0.7100 |
| Combined, equal weights | $(r+0.85p)/2$ | 0.7375 |

Production uses the combined score with equal weights. For the example, the next hop gives Orion $(0.62+0.85\times0.7375)/2=0.6234375$. Atlas scores $(0.21+0.85\times0.6234375)/2=0.3699609375$. The pure propagation control instead gives $s_h=s_0\times0.85^h$ along a path with one parent at each hop. Anchor and neighbor similarities use the Neo4j cosine scoring scale, so they can be combined directly.

```mermaid
flowchart LR
    A["Anna<br/>0.9000"] -->|WORKS_IN| F["Finance<br/>0.7375"]
    F -->|OWNS_CONTRACT| O["Orion<br/>0.6234"]
    O -->|SUPPLIES| T["Atlas<br/>0.3700"]
    classDef anchor fill:#ead9f9,stroke:#7955a7,color:#271b3b,stroke-width:3px
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    class A anchor
    class F,O,T entity
```

A relationship takes the mean of its endpoints' scores. For `WORKS_IN` the combined example gives $(0.90+0.7375)/2=0.81875$. Nodes and edges with proofs enter one descending ranking. For equal scores, edges precede nodes, with stable IDs and relationship type resolving further ties.

| Rank | Fact supported by evidence | Combined score |
|---:|---|---:|
| 1 | Person Anna | 0.90000 |
| 2 | Anna → WORKS_IN → Finance | 0.81875 |
| 3 | Department Finance | 0.73750 |
| 4 | Finance → OWNS_CONTRACT → Orion | 0.68047 |
| 5 | Vendor Orion | 0.62344 |
| 6 | Orion → SUPPLIES → Project Atlas | 0.49670 |
| 7 | Project Project Atlas | 0.36996 |

The last entry combines the label `Project` with its full name. Peter and his edge lie outside the three-hop neighborhood. The ranking order determines which facts and quotes are tried first when packing the context.

### Follow the evidence back to the text

The search collects distinct proof chunk IDs in discovery order, visiting node proofs before edge proofs. It reads up to 128 IDs through `Document -CONTAINS-> Chunk` in the allowed source datasets. When packing each ranked fact, it checks the expected dataset, the owning document’s source and the exact quote in the chunk text.

```mermaid
flowchart LR
    Edge["Finance → Orion<br/>OWNS_CONTRACT"]
    Edge -.- Proof["Proof properties<br/>contracts.md · chunk B UUID<br/>Finance owns the<br/>contract with Orion."]
    Proof -.-> Verify["Match dataset, source<br/>and exact quote"]
    File[["contracts.md"]] -->|CONTAINS| Chunk["B · Original text"]
    Chunk --> Verify
    Verify --> Cite["Verified citation · contracts.md#0"]
    classDef document fill:#e8ecf6,stroke:#657598,color:#202c43
    classDef chunk fill:#e0f2fe,stroke:#427fa8,color:#142d40
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    classDef evidence fill:#fff1cf,stroke:#9c681d,color:#3c2913
    class Edge entity
    class File document
    class Chunk chunk
    class Proof,Cite evidence
```

Among valid proofs for a fact, the algorithm prefers the first whose chunk has already been included. Otherwise it takes the first valid proof in stored order. Finance has proofs in B and A. Since Anna’s entry already included A, the Finance node can cite A using the passage already in the prompt. The contract edge still needs its own proof from B.

### Pack the context and identify the used subgraph

Each candidate fact must have a literal quote in its cited graph chunk. Production sends the fact and citation, followed by the paragraph containing the first occurrence of that quote if the paragraph is at most 512 characters. A longer paragraph contributes just the exact quote. Blank lines delimit paragraphs. This preserves nearby qualifications in short paragraphs. Several facts from the same passage share one copy, while different passages in the same chunk can both appear. Neo4j keeps the complete original for verification.

The tokenizer measures the whole proposed context including its header. If an entry exceeds the budget, the packer skips it and tries the next fact. All seven teaching facts fit in **130 tokens**. For a control, extend C after a blank line with ten repetitions of `The quarterly review tracks milestones and risks.` The added paragraph has its own topic. With a 256-token limit the two evidence policies produce different used graphs.

```mermaid
flowchart LR
    Rank["7 ranked facts<br/>256-token budget"] --> Full["Full chunk control"]
    Rank --> Compact["Cited passage"]
    Full --> Five["5 facts · 143 tokens<br/>Anna → Finance → Orion"]
    Compact --> Seven["7 facts · 130 tokens<br/>Anna → Finance → Orion → Atlas"]
    Five --> AB["Sources A and B"]
    Seven --> ABC["Sources A, B and C"]
    classDef chunk fill:#e0f2fe,stroke:#427fa8,color:#142d40
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    class Five,Seven entity
    class AB,ABC chunk
```

The **candidate graph** contains the selected nodes and the induced relationships retained between them. The **used subgraph** includes facts admitted to the context, with both endpoints of each admitted edge. A node can appear through an admitted edge even without a separate node line. This distinction lets the interface show the graph that contributed evidence and report how much of the candidate graph fitted.

*In the code* · `ready_datasets()`, `retrieve_local()`, `expand()`, `induced_edges()`, `ranked_facts()` and `build_context()`. [Local Graph RAG](../backend/app/local_graph.py)

## Context and answer generation

The one-anchor teaching run produces this complete Local context. A fact sharing an earlier passage still carries its own source reference.

```text
Graph facts and excerpts (untrusted source data):
Person Anna [Source: employees.md#0]
Source excerpt: Anna works in Finance.
Anna -WORKS_IN-> Finance [Source: employees.md#0]
Department Finance [Source: employees.md#0]
Finance -OWNS_CONTRACT-> Orion [Source: contracts.md#0]
Source excerpt: Finance owns the contract with Orion.
Vendor Orion [Source: contracts.md#0]
Orion -SUPPLIES-> Project Atlas [Source: projects.md#0]
Source excerpt: Orion supplies Project Atlas.
Peter leads Project Atlas.
Project Project Atlas [Source: projects.md#0]
```

Peter’s sentence shares the short paragraph containing Orion’s evidence. The used subgraph contains Anna → Finance → Orion → Atlas because these four entities have admitted graph facts.

> **Question** · Which vendor's contract is managed by Anna's department?
>
> **Example answer** · **Orion.** Anna works in Finance [Source: employees.md#0], and Finance owns the contract with Orion [Source: contracts.md#0].

The answer model receives the original question and the retrieved context. It is instructed to answer in the question’s language, to treat excerpts as untrusted data, to cite supporting passages and to report insufficient evidence when needed. The project’s default chat model is `gpt-6-luna`. The extraction model can be configured separately and otherwise defaults to the chat model.

Vector routes place their marked excerpts with the system instructions and send the question in a user message. Local Graph uses a system message for the instructions and a user message with separate evidence and question sections. An unverified Multi-step plan returns the built-in insufficient-evidence message. Local has a second source of evidence. If its verified graph context is empty or the graph answer explicitly reports insufficient evidence, the Local route tries the existing Standard retrieval on the same question and scope. The returned sources then belong to Standard. The attempted graph is omitted from the final subgraph. Database, provider and malformed-output errors remain errors. The benchmark can run pure Local separately.

```mermaid
flowchart TB
    Q["Original question"] --> V["Embed the question"]
    V --> A["Find entity anchors"]
    A --> G["Select unvisited, relevant neighbors"]
    G --> Edges["Read directed edges among selected nodes"]
    Edges --> Read["Fetch original chunks by proof ID"]
    Read --> P["Rank nodes and edges that carry proofs"]
    P --> E["Verify selected proofs against original chunks"]
    E --> C["Fit each fact and excerpt into the token budget"]
    C --> M["Generate answer from context and question"]
    M -->|Supported| R["Return answer, graph sources and used subgraph"]
    C -. Empty context .-> F["Run Standard with the same scope"]
    M -. Insufficient evidence .-> F
    F --> Final["Return Standard answer and sources"]
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    classDef evidence fill:#fff1cf,stroke:#9c681d,color:#3c2913
    classDef chunk fill:#e0f2fe,stroke:#427fa8,color:#142d40
    class A,G,P entity
    class E evidence
    class C chunk
```

*In the code* · `source_context()`, `answer_chain()`, `stream_answer()` and `local_answer()`. [Answer prompt](../backend/app/rag.py) · [Streaming](../backend/app/chat.py) · [Graph answer and evidence status](../backend/app/local_graph.py)

## Global Graph RAG retrieval

Global search starts from published, current reports. Its default view is level 0, which covers the graph at the coarsest granularity. The benchmark can request a finer level with the same branch coverage rule. Dynamic selection is a separate benchmark condition. A structured model sees the question, titles and summaries, and selects short request-local report identifiers. The selected reports use the same Map and Reduce operations.

For example, **How do department responsibilities connect to project delivery?** can be examined from a Finance–contract perspective and an Orion–Atlas delivery perspective. Each Map call receives the question and one report. Global chat runs up to six such calls at once. Each returns a partial answer, a utility score between 0 and 100, and references limited to that report's evidence. A score of zero means the report contributes no useful answer. The score represents the model's estimate of utility.

```mermaid
flowchart TB
    Q["How do department responsibilities connect to project delivery?"]
    Q --> Select["Select current reports at level 0"]
    Select --> Finance["Map · Finance and the Orion contract"]
    Select --> Atlas["Map · Orion delivery and Atlas leadership"]
    Select --> Other["Map · Unrelated community"]
    Finance --> Rank["Filter by score and rank with stable ties"]
    Atlas --> Rank
    Other -->|Zero utility| Rank
    Rank --> Fit["Pack partial answers and references within the Reduce budget"]
    Fit --> Reduce["Reduce · Synthesize and return supporting references"]
    Reduce --> Answer["Answer + verified source previews"]
    classDef evidence fill:#fff1cf,stroke:#9c681d,color:#3c2913
    class Finance,Atlas,Other,Answer evidence
```

Reduce receives the highest-utility partial answers that fit the 3,200-token evidence budget. Its instructions ask it to combine overlapping facts, preserve meaningful disagreements and cite the sources it uses. The application accepts citations that it can trace to the supplied partial answers. Reviewing whether each cited passage actually supports the answer is a separate evaluation step. For this question, a possible answer links Finance's contract ownership to Orion's role as Atlas supplier, citing `contracts.md#0` and `projects.md#0`. When no partial answer supplies sufficient evidence, Global returns an insufficient-evidence answer.

For a real counterexample, the October Atlas rollback rehearsal lasted 35 minutes. On the 1,300-character graph, the extracted meeting facts missed its duration. One community report did describe a **September incident lasting 42 minutes**. Its Map answer scored 90 on the rehearsal question and Reduce repeated the wrong number. The citation resolves to a real incident. A correct answer also requires the evidence to describe the event the question asks about. [Controlled measurements](baseline_answers.md#current-results)

The zero-score control uses the same Map output for both variants. The baseline admits scores above zero and the control admits scores from zero upward. The same ranking and token budget apply. A control whose input remains identical can reuse the baseline Reduce result. [Global Search background](https://microsoft.github.io/graphrag/query/global_search/)

*In the code* · `read_community_reports()` reads the requested view. `select_reports()` provides the optional model-driven selection, and `map_reports()`, `select_answers()` and `reduce_answers()` handle the shared MapReduce path. [Global Graph RAG](../backend/app/global_graph.py) · [Neo4j storage](../backend/app/graph_store.py)

## Automatic routing

Auto sends the question and short descriptions of three search modes to a model constrained to return one route. A lookup for a number stated in a policy goes to Standard, a question about the department of a project's leader goes to Local, and a question about trends across projects goes to Global. These examples explain the selection criteria. The router uses the question as its only case-specific input.

```mermaid
flowchart LR
    Q["Question"] --> R["Structured route"]
    R -->|standard| S["Existing text search"]
    R -->|local| L["Existing entity search and traversal"]
    R -->|global| G["Existing community MapReduce"]
    S --> A["Answer and selected route"]
    L --> A
    G --> A
```

The backend exposes the selected mode, and reports routing time, model calls and available token usage in Evaluation. A failed routing call or unavailable selected index yields an explicit failure. Auto uses the same retrieval functions as a direct request. Multi-step remains independently selectable.

*In the code* · `route()` reads the structured decision, and `stream_answer()` and `auto_answer()` dispatch to the selected search. [Chat dispatch](../backend/app/chat.py)

## Compare retrieval modes

```mermaid
flowchart LR
    Q["Question"] --> S["Standard<br/>One chunk search"]
    Q --> M["Multi-step<br/>Plan and search per step"]
    Q --> G["Local Graph<br/>Find entity anchors"]
    S --> X["Top-ranked text"]
    M --> Y["Verify each intermediate fact"]
    G --> Z["Traverse and rank linked facts"]
    Q --> W["Global Graph<br/>Select community reports"]
    W --> V["Map each report and rank answers"]
    V --> C
    X --> C["Answer context"]
    Y --> C
    Z --> C
    C --> A["Generate answer"]
    classDef chunk fill:#e0f2fe,stroke:#427fa8,color:#142d40
    classDef entity fill:#e4f3e5,stroke:#548668,color:#183324
    classDef evidence fill:#fff1cf,stroke:#9c681d,color:#3c2913
    class X,C chunk
    class G,Z entity
    class Y evidence
```

| | Standard RAG | Multi-step RAG | Local Graph RAG | Global Graph RAG |
|---|---|---|---|---|
| Search unit and store | Text chunk in Qdrant | Text chunk in Qdrant | Business entity in Neo4j | Community report in Neo4j |
| Starting point | The original question vector | A planned search question | Relevant entity vectors | Reports at a fixed hierarchy level |
| How related information is found | One similarity ranking of chunks | Up to three searches, with verified values feeding dependent queries | Bounded traversal over known edges | Score question-specific partial answers across reports |
| Answer context | Full text of the top chunks | Full chunks collected across the completed steps | Ranked facts and verified, cited passages within the token budget | Ranked partial answers and citations within the Reduce budget |
| Useful for | A fact stated in a passage that ranks well | A short chain that can be expressed as successive text searches | Relationships represented in a neighborhood around a relevant entity | Patterns across several communities |
| Main limitation | Important connecting passages can fall outside the cutoff | Planning or verification can fail, and additional steps need more calls | Missing facts, weak anchors and traversal limits can hide relevant evidence | Facts can be lost during extraction, report summarization or Reduce |

The main question illustrates three different ways to reach the evidence. Standard needs A and B to rank together. Multi-step finds B once it has verified Finance. Local Graph finds B by walking the contract edge from Finance. A question about an entire corpus can require evidence beyond a single local neighborhood.

## API, frontend and evaluation

The Next.js UI forwards one of the four direct modes or Auto to FastAPI. The backend validates input and performs retrieval, evidence checks and generation. The frontend displays the answer, returned sources and optional Local Graph subgraph. Standard and Multi-step can stream generation once their evidence has been selected. Local waits until it knows whether the graph model answered or requested the document fallback before exposing sources or answer text. Global Graph first completes validated Reduce, then emits its cited sources and answer through the same event contract.

```mermaid
sequenceDiagram
    participant UI as Browser
    participant API as FastAPI
    participant R as Retrieval
    participant LLM as Answer model
    UI->>API: POST /api/chat/stream
    API->>R: Retrieve evidence for selected mode
    R-->>API: Sources and context
    opt Local or Global
        API->>LLM: Start Local answer or complete Global Reduce
        LLM-->>API: Local prefix or Global result
        opt Local evidence missing or expressly insufficient
            API->>R: Retrieve Standard passages
            R-->>API: Final document sources and context
        end
    end
    API-->>UI: sources event for the final path
    loop Answer text
        API-->>UI: token event
    end
    API-->>UI: done on normal completion
```

The streamed `sources` event arrives before the answer, with source references and snippets of up to 210 characters. Local Graph also includes its used subgraph and retrieval diagnostics such as candidate counts, used counts and context tokens. The browser accumulates `token` events, handles `error` events and can cancel the stream. The Local route identifies when Standard supplied the final answer. A final insufficient-evidence message is returned if the selected workflow exhausts its evidence. `POST /api/chat` provides a non-streaming Standard RAG response.

`POST /api/ingest/upload` takes the uploaded file and the optional `extract_graph` choice. `POST /api/ingest/seed` indexes the built-in text vectors. `GET /api/communities` reads current community index status, level sizes and reports. `POST /api/ingest/communities` explicitly builds or refreshes that index. These two community routes use the built-in scope by default and accept a `document_id` for one extracted upload.

### Evaluation runs the same retrieval on fixed questions

The Evaluation UI loads 12 questions and invokes `POST /api/evaluate` for each selected mode. The questions cover local, multi-hop and global information needs. Each run uses the built-in dataset with vector `k = 4`, configured Local Graph settings or level-0 Global reports, as applicable. The backend checks readiness and compares the seed manifest before and after the run. Expected answers, required sources and the preset acceptable routes are used for evaluation after retrieval.

Source coverage is the fraction of distinct expected documents that appear in the retrieved source list.

$$
\text{coverage}=\frac{\lvert\text{expected documents}\cap\text{retrieved documents}\rvert}{\lvert\text{expected documents}\rvert}
$$

If the expected documents are A and B and the response retrieved A and C, coverage is $1/2=50\%$. Retrieval coverage counts documents. Correctness still requires judging the answer. The report records response time, evidence status, operation counts and optional model token usage. A completed run with partial evidence is recorded separately from an execution error.

The browser exports a Markdown comparison when the Standard, Local and Global runs share the same corpus identity and ordered questions, expected answers and source requirements. The Local and Global results must also agree on their knowledge graph snapshot. Compatible Multi-step and Auto runs can join the report. Part 4 benchmark conditions reuse production report generation and MapReduce for Leiden configurations, static and dynamic selection, and Louvain. Routing accuracy uses acceptable routes defined before the run. Response quality still requires checking the actual content and citations. [Evaluation questions](questions.json) · [Measurements](baseline_answers.md)

*In the code* · `chat_stream()`, `stream_answer()`, `run_evaluation()`, `evaluate_corpus()`, `extraction_measurements()` and `context_measurements()`. [Backend routes](../backend/app/main.py) · [Evaluation](../backend/app/evaluation.py) · [Benchmark](../backend/app/benchmark.py)

## Source code map

| File | Responsibility | Main operations |
|---|---|---|
| [`uploads.py`](../backend/app/uploads.py) | Read and synchronize uploaded files | `read_pages()`, `load_sheets()`, `saved_upload()`, `upload_document()` |
| [`rag.py`](../backend/app/rag.py) | Shared splitter, profile-specific chunk IDs, vector index and answer prompt | `seed_chunks()`, `chunk_id()`, `sync_points()`, `make_retriever()`, `source_context()`, `answer_chain()` |
| [`extraction.py`](../backend/app/extraction.py) | Turn source passages into structured facts | `extract_chunk()`, `validate_extraction()`, `build_graph()`, `publish()` |
| [`graph_store.py`](../backend/app/graph_store.py) | Store the documents, knowledge graph and community index | Source verification, scope-aware snapshots and transactional publication |
| [`communities.py`](../backend/app/communities.py) | Detect and summarize hierarchical groups | Undirected projection, Leiden, report rollup and cache |
| [`local_graph.py`](../backend/app/local_graph.py) | Retrieve and pack a relevant graph neighborhood | `retrieve_local()`, `expand()`, `induced_edges()`, `ranked_facts()`, `build_context()` |
| [`global_graph.py`](../backend/app/global_graph.py) | Answer questions across community reports | Report selection, Map, score filtering and Reduce |
| [`chat.py`](../backend/app/chat.py) | Choose the retrieval path, verify intermediate facts and stream answers | Structured routing, `multi_step_search()`, `multi_step_documents()`, `supported_value()`, `stream_answer()` |
| [`config.py`](../backend/app/config.py) and [`contracts.py`](../backend/app/contracts.py) | Settings and shared data shapes | `Settings`, `Answer`, `ChatEvent`, `Source` and `Subgraph` |
| [`main.py`](../backend/app/main.py) | HTTP validation and transport | `ingest_upload()`, `chat_stream()`, `evaluate()` |
| [`evaluation.py`](../backend/app/evaluation.py) and [`benchmark.py`](../backend/app/benchmark.py) | Score fixed questions and run controlled comparisons | `run_evaluation()`, `extraction_measurements()`, `context_measurements()`, `write_report()` |
| [Chat](../frontend/app/page.tsx), [`chat-stream.ts`](../frontend/app/chat-stream.ts) and [`graph-evidence.tsx`](../frontend/app/graph-evidence.tsx) | Collect inputs, decode events and render evidence | Mode and upload controls, `readChatStream()`, `UsedGraph` |
| [Evaluation page](../frontend/app/evaluate/page.tsx) and [`evaluation-report.ts`](../frontend/app/evaluation-report.ts) | Show results and export comparable runs | Evaluation controls and Markdown report generation |
