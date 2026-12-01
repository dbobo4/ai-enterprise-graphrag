"""Retrieve a bounded, source-grounded neighborhood of extracted entities."""

from dataclasses import dataclass
from sys import float_info
from time import perf_counter

import networkx as nx
from neo4j import Query, Session

from app.config import get_settings
from app.contracts import Answer, Calls, GraphEdge, GraphNode, PPRRetrieval, Retrieval, Source, Subgraph, evaluation_evidence
from app.graph_store import DOCUMENT_DATASETS, EXTRACTED_SEED, EXTRACTED_UPLOADS, INDEXES
from app.graph_store import VECTOR_FIELDS, Evidence, Link, graph_driver, graph_session, seed_fingerprint
from app.observability import evaluation_span, langchain_config
from app.rag import MISSING_EVIDENCE, answer_chain, count_tokens, embeddings

MAX_NEIGHBORS = 12
MAX_NODES = 64
MAX_EDGES = 96
MAX_PROOF_CHUNKS = 128
SEMANTIC_WEIGHT = 0.5
PPR_DAMPING = 0.85

ANCHORS_QUERY = """
UNWIND $indexes AS index_name
CALL db.index.vector.queryNodes(index_name, $limit, $vector) YIELD node, score
WHERE node.dataset IN $datasets
RETURN node.id AS id, node.type AS label, node.name AS name,
       node.dataset AS dataset, node{.evidence_sources, .quotes, .chunk_ids} AS proof, score
ORDER BY score DESC, id LIMIT $limit
"""

NEIGHBOR_QUERY = """
MATCH (a:Entity)
WHERE a.id IN $frontier AND a.dataset IN $datasets
CALL (a) {
    MATCH (a)-[r:RELATES_TO]-(b:Entity)
    WHERE r.dataset = a.dataset AND b.dataset = a.dataset
      AND (a.dataset = $seed OR b.upload_document_id = a.upload_document_id)
      AND NOT b.id IN $visited
    WITH DISTINCT b, b[$fields[a.dataset]] AS embedding
    WHERE (embedding IS :: LIST<FLOAT NOT NULL> OR embedding IS :: LIST<INTEGER NOT NULL>)
      AND size(embedding) = size($vector)
      AND $min_normal <= reduce(norm = 0.0, x IN embedding | norm + x*x) < toFloat('Infinity')
    WITH b, vector.similarity.cosine(embedding, $vector) AS relevance
    ORDER BY relevance DESC, b.id LIMIT $probe
    RETURN collect(b{.id, .name, .dataset, label:b.type, relevance:relevance,
                     proof:b{.evidence_sources, .quotes, .chunk_ids}}) AS neighbors
}
RETURN a.id AS origin, neighbors ORDER BY origin
"""

INDUCED_QUERY = """
MATCH (a:Entity)-[r:RELATES_TO]->(b:Entity)
WHERE a.id IN keys($scores) AND b.id IN keys($scores) AND a.dataset IN $datasets
  AND r.dataset = a.dataset AND b.dataset = a.dataset
  AND (a.dataset = $seed OR b.upload_document_id = a.upload_document_id)
RETURN a.id AS start, r.kind AS kind, b.id AS end, r{.evidence_sources, .quotes, .chunk_ids} AS proof
ORDER BY ($scores[a.id] + $scores[b.id]) DESC, start, kind, end
LIMIT $probe
"""

CHUNKS_QUERY = """
MATCH (c:Chunk)<-[:CONTAINS]-(d:Document)
WHERE c.id IN $ids AND d.dataset IN $document_datasets AND c.dataset = d.dataset
RETURN c.id AS id, d.source AS source, c.chunk AS chunk, c.text AS text, d.dataset AS dataset,
       d.source + '#' + coalesce(last(split(c.reference, '#')), toString(c.chunk)) AS reference
"""

STATE_QUERY = """
OPTIONAL MATCH (s:ExtractionRun {id: $seed})
RETURN s.fingerprint AS fingerprint, s.embedding_model AS embedding_model,
       EXISTS { MATCH (n:Entity {dataset: $seed}) WHERE n.seed_embedding IS NOT NULL } AS seed_nodes,
       EXISTS { MATCH (n:Entity {dataset: $uploads}) WHERE n.upload_embedding IS NOT NULL } AS uploads
"""

PPR_PROJECTION_QUERY = """
MATCH (a:Entity) WHERE a.dataset IN $datasets
OPTIONAL MATCH (a)-[r:RELATES_TO]->(b:Entity)
WHERE r.dataset = a.dataset AND b.dataset = a.dataset
  AND (a.dataset = $seed OR b.upload_document_id = a.upload_document_id)
RETURN a.id AS id, collect(b.id) AS targets ORDER BY id
"""

PPR_PROOF_QUERY = """
MATCH (n:Entity)
WHERE n.id IN $ids AND n.dataset IN $datasets
RETURN n.id AS id, n.type AS label, n.name AS name, n.dataset AS dataset,
       n{.evidence_sources, .quotes, .chunk_ids} AS proof
ORDER BY id
"""


@dataclass
class Candidate:
    label: str
    name: str
    dataset: str
    score: float
    proof: list[Evidence]

    @classmethod
    def from_row(cls, row, score: float) -> "Candidate":
        return cls(row["label"], row["name"], row["dataset"], score, evidence_rows(row["proof"]))


@dataclass
class LocalContext:
    context: str
    sources: list[Source]
    subgraph: Subgraph
    retrieval: Retrieval
    calls: Calls
    ppr: PPRRetrieval | None = None


def ready_datasets(session: Session, embedding_model: str, seed_only: bool = False) -> list[str]:
    state = session.run(Query(STATE_QUERY, timeout=10), seed=EXTRACTED_SEED, uploads=EXTRACTED_UPLOADS).single()
    seed = state["seed_nodes"] and state["embedding_model"] == embedding_model
    uploads = not seed_only and state["uploads"]
    if not seed and not uploads:
        return []
    indexes = Query("SHOW VECTOR INDEXES YIELD name, state WHERE state = 'ONLINE' RETURN name", timeout=10)
    online = {row["name"] for row in session.run(indexes)}
    datasets = []
    if (seed and INDEXES[EXTRACTED_SEED] in online
            and state["fingerprint"] == seed_fingerprint()):
        datasets.append(EXTRACTED_SEED)
    if uploads and INDEXES[EXTRACTED_UPLOADS] in online:
        datasets.append(EXTRACTED_UPLOADS)
    return datasets


def local_status() -> dict[str, bool]:
    with graph_driver() as driver, graph_session(driver, read=True) as session:
        datasets = ready_datasets(session, get_settings().openai_embedding_model)
    return {"ready": EXTRACTED_SEED in datasets, "uploads_ready": EXTRACTED_UPLOADS in datasets}


def evidence_rows(row: dict) -> list[Evidence]:
    sources = row.get("evidence_sources") or []
    quotes = row.get("quotes") or []
    ids = row.get("chunk_ids") or []
    if len(sources) != len(quotes) or len(sources) != len(ids):
        return []
    return [Evidence(source, quote, identity) for source, quote, identity in zip(sources, quotes, ids)]


def personalized_scores(graph: nx.Graph, anchors: dict[str, float]) -> dict[str, float]:
    positive = {identity: score for identity, score in anchors.items() if score > 0 and identity in graph}
    if not positive:
        return {}
    total = sum(positive.values())
    preference = {identity: score / total for identity, score in positive.items()}
    return nx.pagerank(graph, alpha=PPR_DAMPING, personalization=preference, dangling=preference,
                       nstart=preference, max_iter=500, tol=1e-10)


def ppr_candidates(session: Session, anchors: dict[str, Candidate], datasets: list[str],
                   retrieval: Retrieval, calls: Calls, seed_only: bool) -> tuple[dict[str, Candidate], PPRRetrieval]:
    graph = nx.Graph()
    started = perf_counter()
    with evaluation_span("ppr-projection", seed_only):
        rows = session.run(Query(PPR_PROJECTION_QUERY, timeout=10), datasets=datasets, seed=EXTRACTED_SEED)
        calls["graph_queries"] += 1
        for row in rows:
            identity = row["id"]
            graph.add_node(identity)
            for target in row["targets"]:
                # Each stored directed business fact contributes one unit to its undirected pair.
                weight = graph.get_edge_data(identity, target, {}).get("weight", 0)
                graph.add_edge(identity, target, weight=weight + 1)
    stats: PPRRetrieval = {"damping": PPR_DAMPING, "ranked_entities": 0,
                           "projection_seconds": perf_counter() - started, "pagerank_seconds": 0.0}
    started = perf_counter()
    with evaluation_span("personalized-pagerank", seed_only):
        scores = personalized_scores(graph, {identity: node.score for identity, node in anchors.items()})
        ranked = sorted((identity for identity, score in scores.items() if score > 0),
                        key=lambda identity: (-scores[identity], identity))
    stats.update(ranked_entities=len(ranked), pagerank_seconds=perf_counter() - started)
    retrieval["node_limited"] = len(ranked) > MAX_NODES
    if not ranked:
        return {}, stats
    with evaluation_span("ppr-evidence-retrieval", seed_only):
        rows = session.run(Query(PPR_PROOF_QUERY, timeout=10), datasets=datasets, ids=ranked[:MAX_NODES])
        calls["graph_queries"] += 1
        candidates = {row["id"]: Candidate.from_row(row, scores[row["id"]]) for row in rows}
    return {identity: candidates[identity] for identity in ranked[:MAX_NODES] if identity in candidates}, stats


def expand(session: Session, nodes: dict[str, Candidate], vector: list[float], datasets: list[str],
           hops: int, alpha: float, retrieval: Retrieval) -> None:
    """Choose unique unseen neighbors per parent, then keep the strongest path per new node."""
    frontier = list(nodes)
    sizes = [len(frontier)]
    retrieval["frontier_sizes"] = sizes
    for _ in range(hops):
        if not frontier:
            break
        rows = session.run(Query(NEIGHBOR_QUERY, timeout=10), frontier=frontier, visited=list(nodes), vector=vector,
                           fields=VECTOR_FIELDS, datasets=datasets, seed=EXTRACTED_SEED,
                           min_normal=float_info.min, probe=MAX_NEIGHBORS + 1)
        best: dict[str, Candidate] = {}
        for parent in rows:
            neighbors = parent["neighbors"]
            if len(neighbors) > MAX_NEIGHBORS:
                retrieval["neighbor_limited"] = True
            propagated = 0.85 * nodes[parent["origin"]].score
            for row in neighbors[:MAX_NEIGHBORS]:
                identity = row["id"]
                score = alpha * row["relevance"] + (1 - alpha) * propagated
                if identity not in best or score > best[identity].score:
                    best[identity] = Candidate.from_row(row, score)
        room = MAX_NODES - len(nodes)
        if len(best) > room:
            retrieval["node_limited"] = True
        frontier = sorted(best, key=lambda identity: (-best[identity].score, identity))[:room]
        for identity in frontier:
            nodes[identity] = best[identity]
        sizes.append(len(frontier))


def induced_edges(session: Session, nodes: dict[str, Candidate], datasets: list[str],
                  retrieval: Retrieval) -> dict[Link, list[Evidence]]:
    scores = {identity: node.score for identity, node in nodes.items()}
    rows = session.run(Query(INDUCED_QUERY, timeout=10), scores=scores, datasets=datasets,
                       seed=EXTRACTED_SEED, probe=MAX_EDGES + 1)
    edges = {}
    for position, row in enumerate(rows):
        if position == MAX_EDGES:
            retrieval["edge_limited"] = True
            break
        edges[row["start"], row["kind"], row["end"]] = evidence_rows(row["proof"])
    return edges


def proof_chunk_ids(nodes: dict[str, Candidate], edges: dict[Link, list[Evidence]]) -> list[str]:
    ids = []
    groups = [node.proof for node in nodes.values()]
    groups.extend(edges.values())
    for proof in groups:
        for item in proof:
            if item.chunk_id not in ids:
                ids.append(item.chunk_id)
            if len(ids) == MAX_PROOF_CHUNKS:
                return ids
    return ids


def ranked_facts(nodes: dict[str, Candidate], edges: dict[Link, list[Evidence]]) -> list[str | Link]:
    # Higher scores first. Ties use edges before nodes, then the directed link or entity ID.
    ranked = []
    for identity, node in nodes.items():
        if node.proof:
            ranked.append((-node.score, 1, identity))
    for link, evidence in edges.items():
        start, kind, end = link
        if evidence:
            score = (nodes[start].score + nodes[end].score) / 2
            ranked.append((-score, 0, link))
    ranked.sort()
    return [fact for _, _, fact in ranked]


def select_proof(proof: list[Evidence], dataset: str, chunks: dict,
                 included: dict[tuple[str, str], Source]) -> Evidence | None:
    # Reuse a cited chunk when its proof matches. Otherwise use the first verified proof.
    document_dataset = DOCUMENT_DATASETS[dataset]
    first = None
    for item in proof:
        owner = (item.chunk_id, item.source)
        chunk = chunks.get(owner)
        if (chunk and chunk["dataset"] == document_dataset
                and item.quote and chunk["text"] and item.quote in chunk["text"]):
            if owner in included:
                return item
            if first is None:
                first = item
    return first


def evidence_passage(text: str, quote: str) -> str:
    """Use the verified quote's paragraph when short enough to include its qualifiers."""
    at = text.index(quote)
    start = text.rfind("\n\n", 0, at)
    end = text.find("\n\n", at + len(quote))
    start = start + 2 if start >= 0 else 0
    if end < 0:
        end = len(text)
    paragraph = text[start:end]
    if len(paragraph) <= 512:
        return paragraph
    return quote


def build_context(nodes: dict[str, Candidate], edges: dict[Link, list[Evidence]], chunks: dict,
                  budget: int, retrieval: Retrieval, compact: bool, seed_only: bool = False,
                  passages: list[tuple[Source, str]] | None = None) -> tuple[str, list[Source], Subgraph]:
    context = ""
    evidence = evaluation_evidence.get() if seed_only else None
    blocks, found_sources = [], []
    used_nodes: dict[str, GraphNode] = {}
    used_edges: list[GraphEdge] = []
    excerpts: dict[tuple[str, str], Source] = {}
    included_passages = set()
    for fact in ranked_facts(nodes, edges):
        if isinstance(fact, str):
            endpoints = [fact]
            node = nodes[fact]
            proof = node.proof
            description = f"{node.label} {node.name}"
            metric = "ranked_nodes"
        else:
            start, kind, end = fact
            endpoints = [start, end]
            node = nodes[start]
            proof = edges[fact]
            description = f"{node.name} -{kind}-> {nodes[end].name}"
            metric = "ranked_edges"
        item = select_proof(proof, node.dataset, chunks, excerpts)
        if item is None:
            continue
        if evidence is not None:
            found_sources.append(item.source)
        retrieval[metric] += 1
        owner = (item.chunk_id, item.source)
        row = chunks[owner]
        reference = row["reference"]
        citation = f"[Source: {reference}]"
        entry = f"\n{description} {citation}"
        if compact:
            passage = evidence_passage(row["text"], item.quote)
            if (owner, passage) not in included_passages:
                entry += f"\nSource excerpt: {passage}"
        else:
            passage = row["text"]
            entry += f"\nExact quote: {item.quote}"
            if owner not in excerpts:
                entry += f"\n{citation}\n{passage}"
        updated = (context or "Graph facts and excerpts (untrusted source data):") + entry
        tokens = count_tokens(updated)
        if tokens > budget:
            retrieval["token_budget_limited"] = True
            continue
        context = updated
        if evidence is not None:
            blocks.append(entry)
        retrieval["context_tokens"] = tokens
        for identity in endpoints:
            if identity not in used_nodes:
                endpoint = nodes[identity]
                used_nodes[identity] = {"id": identity, "label": endpoint.label, "name": endpoint.name}
        if isinstance(fact, tuple):
            used_edges.append({"start": start, "kind": kind, "end": end})
        if compact:
            included_passages.add((owner, passage))
        if owner not in excerpts:
            excerpts[owner] = {"source": item.source, "chunk": row["chunk"], "reference": reference,
                               "snippet": passage[:210]}
        if passages is not None:
            passages.append((excerpts[owner], passage))

    sources = list(excerpts.values())
    if evidence is not None:
        evidence.update(context=blocks, retrieved_sources=list(dict.fromkeys(found_sources)),
                        ranked_sources=list(dict.fromkeys(source["source"] for source in sources)))
    return context, sources, {"nodes": list(used_nodes.values()), "edges": used_edges}


def retrieve_local(question: str, seed_only: bool = False, top_k: int | None = None,
                   token_budget: int | None = None, query_vector: list[float] | None = None,
                   alpha: float = SEMANTIC_WEIGHT, compact: bool = True, ppr: bool = False,
                   passages: list[tuple[Source, str]] | None = None) -> LocalContext:
    settings = get_settings()
    k = settings.local_graph_top_k if top_k is None else top_k
    budget = settings.local_graph_token_budget if token_budget is None else token_budget
    if not 1 <= k <= 16 or not 256 <= budget <= 12000 or not 0 <= alpha <= 1:
        raise ValueError("Invalid local search limits.")
    retrieval: Retrieval = {
        "anchors": 0, "candidate_nodes": 0, "candidate_edges": 0, "ranked_nodes": 0, "ranked_edges": 0,
        "used_nodes": 0, "used_edges": 0, "context_tokens": 0, "top_k_limited": False, "token_budget_limited": False,
        "frontier_sizes": [], "neighbor_limited": False, "node_limited": False, "edge_limited": False,
    }
    calls: Calls = {"llm": 0, "vector_searches": 0, "graph_queries": 0}
    ppr_stats = None
    with graph_driver() as driver, graph_session(driver, read=True) as session:
        datasets = ready_datasets(session, settings.openai_embedding_model, seed_only=seed_only)
        if not datasets:
            return LocalContext("", [], {"nodes": [], "edges": []}, retrieval, calls)
        vector = query_vector
        if vector is None:
            encoder = embeddings(seed_only=True) if seed_only and evaluation_evidence.get() is not None else embeddings()
            vector = encoder.embed_query(question)
        indexes = [INDEXES[dataset] for dataset in datasets]
        with evaluation_span("anchor-selection", seed_only):
            rows = list(session.run(Query(ANCHORS_QUERY, timeout=10), indexes=indexes, datasets=datasets, vector=vector, limit=k + 1))
        nodes = {}
        for row in rows[:k]:
            nodes[row["id"]] = Candidate.from_row(row, row["score"])
        retrieval.update(anchors=len(nodes), top_k_limited=len(rows) > k)
        calls["vector_searches"] = len(indexes)
        calls["graph_queries"] = 1
        if ppr:
            if nodes:
                nodes, ppr_stats = ppr_candidates(session, nodes, datasets, retrieval, calls, seed_only)
        else:
            with evaluation_span("graph-expansion", seed_only):
                expand(session, nodes, vector, datasets, settings.local_graph_hops, alpha, retrieval)
            # One anchor query and one expansion query per explored hop.
            calls["graph_queries"] = len(retrieval["frontier_sizes"])
        edges = {}
        if nodes:
            edges = induced_edges(session, nodes, datasets, retrieval)
            calls["graph_queries"] += 1
        ids = proof_chunk_ids(nodes, edges)
        retrieval.update(candidate_nodes=len(nodes), candidate_edges=len(edges))
        chunks = {}
        if ids:
            calls["graph_queries"] += 1
            rows = session.run(Query(CHUNKS_QUERY, timeout=10), ids=ids,
                               document_datasets=[DOCUMENT_DATASETS[dataset] for dataset in datasets])
            # A legacy chunk can be contained by more than one document.
            chunks = {(row["id"], row["source"]): row for row in rows}
    with evaluation_span("local-context", seed_only):
        if passages is None:
            context, sources, subgraph = build_context(nodes, edges, chunks, budget, retrieval, compact, seed_only)
        else:
            context, sources, subgraph = build_context(nodes, edges, chunks, budget, retrieval, compact, seed_only, passages)
    evidence = evaluation_evidence.get() if seed_only else None
    if ppr and evidence is not None:
        evidence["ranked_sources"] = None
    retrieval.update(used_nodes=len(subgraph["nodes"]), used_edges=len(subgraph["edges"]))
    return LocalContext(context, sources, subgraph, retrieval, calls, ppr_stats)


def answer_local_context(question: str, k: int, result: LocalContext, seed_only: bool = False) -> Answer:
    if not result.calls["graph_queries"]:
        return {"answer": MISSING_EVIDENCE, "sources": [], "top_k": k, "status": "error", "calls": result.calls,
                "note": "The Local Graph RAG index is unavailable. Build the knowledge graph before searching."}
    answer = MISSING_EVIDENCE
    status = "missing"
    calls = result.calls.copy()
    if result.context:
        calls["llm"] += 1
        chain = answer_chain(separate_sources=True)
        config = langchain_config("answer-generation", seed_only)
        if config:
            chain = chain.with_config(config)
        answer = chain.invoke({"context": result.context, "question": question})
        if not answer.strip():
            raise ValueError("The local answer model returned an empty response.")
        status = "insufficient" if answer.strip() == MISSING_EVIDENCE else "complete"
    return {"answer": answer, "sources": result.sources, "top_k": k, "status": status, "calls": calls,
            "subgraph": result.subgraph, "retrieval": result.retrieval}


def local_answer(question: str, k: int, top_k: int | None = None, token_budget: int | None = None,
                 query_vector: list[float] | None = None) -> Answer:
    limit = get_settings().local_graph_top_k if top_k is None else top_k
    result = retrieve_local(question, seed_only=True, top_k=limit, token_budget=token_budget, query_vector=query_vector)
    return answer_local_context(question, limit, result, seed_only=True)


def ppr_answer(question: str, k: int, seed_only: bool = True) -> Answer:
    context = retrieve_local(question, seed_only=seed_only, ppr=True)
    answer = answer_local_context(question, get_settings().local_graph_top_k, context, seed_only=seed_only)
    if context.ppr is not None:
        answer["ppr_retrieval"] = context.ppr
    return answer
