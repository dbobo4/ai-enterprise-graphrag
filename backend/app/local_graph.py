"""Retrieve a bounded, source-grounded neighborhood of extracted entities."""

from dataclasses import dataclass
from typing import NamedTuple

from neo4j import Query, Session

from app.config import get_settings
from app.contracts import Answer, Calls, GraphNode, Retrieval, Source, Subgraph
from app.graph import graph_driver, graph_session
from app.graph_seed import DATASET, LABELS, RELATION_TYPES, UPLOAD_DATASET, Evidence, Link
from app.rag import MISSING_EVIDENCE, answer_chain, count_tokens, embeddings, seed_manifest

SEED_GRAPH = "extracted-seed"
UPLOAD_GRAPH = "extracted-uploads"
VECTOR_FIELDS = {SEED_GRAPH: "seed_embedding", UPLOAD_GRAPH: "upload_embedding"}
INDEXES = {
    dataset: [(f"local_{field}_{label.lower()}", label, field) for label in sorted(LABELS)]
    for dataset, field in VECTOR_FIELDS.items()
}
MAX_NEIGHBORS = 12
MAX_NODES = 64
MAX_EDGES = 96
MAX_PROOF_CHUNKS = 128

ANCHORS_QUERY = """
UNWIND $indexes AS index_name
CALL db.index.vector.queryNodes(index_name, $limit, $vector) YIELD node, score
WHERE node.dataset IN $datasets
RETURN node.id AS id, labels(node)[0] AS label, node.name AS name,
       node.dataset AS dataset, node{.evidence_sources, .quotes, .chunk_ids} AS proof, score
ORDER BY score DESC, id LIMIT $limit
"""

NEIGHBOR_QUERY = """
UNWIND $frontier AS item
MATCH (a {id: item.id, dataset: item.dataset})
CALL (a) {
    MATCH (a)-[r]-(b)
    WHERE r.dataset = a.dataset AND b.dataset = a.dataset AND type(r) IN $kinds
    RETURN b, r ORDER BY b.id, type(r) LIMIT $neighbors
}
RETURN startNode(r).id AS start, type(r) AS kind, endNode(r).id AS end,
       r{.evidence_sources, .quotes, .chunk_ids} AS proof,
       b.id AS id, b.dataset AS dataset, labels(b)[0] AS label,
       b.name AS name,
       b{.evidence_sources, .quotes, .chunk_ids} AS node_proof, item.id AS origin
"""

CHUNKS_QUERY = """
MATCH (c:Chunk)<-[:CONTAINS]-(d:Document)
WHERE c.id IN $ids AND d.dataset IN $document_datasets AND c.dataset = d.dataset
RETURN c.id AS id, d.source AS source, c.chunk AS chunk, c.text AS text, d.dataset AS dataset
ORDER BY source, chunk
"""

STATE_QUERY = """
OPTIONAL MATCH (s:ExtractionRun {id: $seed})
RETURN s.fingerprint AS fingerprint, s.embedding_model AS embedding_model,
       EXISTS { MATCH (n {dataset: $seed}) WHERE n.seed_embedding IS NOT NULL } AS seed_nodes,
       EXISTS { MATCH (n {dataset: $uploads}) WHERE n.upload_embedding IS NOT NULL } AS uploads
"""


@dataclass
class Candidate:
    node: GraphNode
    proof: list[Evidence]
    dataset: str
    score: float


@dataclass
class LocalContext:
    context: str
    sources: list[Source]
    subgraph: Subgraph
    retrieval: Retrieval
    calls: Calls


def ensure_vector_indexes(session: Session, dataset: str) -> None:
    for name, label, field in INDEXES[dataset]:
        session.run(
            f"CREATE VECTOR INDEX {name} IF NOT EXISTS FOR (n:{label}) ON (n.{field}) "
            "OPTIONS {indexConfig: {`vector.dimensions`: 1536, `vector.similarity_function`: 'cosine'}}"
        ).consume()


def local_status() -> dict[str, bool]:
    settings = get_settings()
    fingerprint = seed_manifest()["fingerprint"]
    with graph_driver() as driver, graph_session(driver, read=True) as session:
        state = session.run(Query(STATE_QUERY, timeout=10), seed=SEED_GRAPH, uploads=UPLOAD_GRAPH).single()
        online = {row["name"] for row in session.run(Query(
            "SHOW VECTOR INDEXES YIELD name, state WHERE state = 'ONLINE' RETURN name", timeout=10))}
    seed_ready = state["seed_nodes"] and state["fingerprint"] == fingerprint and state["embedding_model"] == settings.openai_embedding_model
    return {
        "ready": seed_ready and all(name in online for name, _, _ in INDEXES[SEED_GRAPH]),
        "uploads_ready": state["uploads"] and all(name in online for name, _, _ in INDEXES[UPLOAD_GRAPH]),
    }


def evidence_rows(row: dict) -> list[Evidence]:
    sources = row.get("evidence_sources")
    quotes = row.get("quotes")
    ids = row.get("chunk_ids")
    if not sources or not quotes or not ids or len(sources) != len(quotes) or len(sources) != len(ids):
        return []
    return [Evidence(source, quote, identity) for source, quote, identity in zip(sources, quotes, ids)]


def expand(session: Session, nodes: dict[str, Candidate], hops: int, calls: Calls) -> dict[Link, list[Evidence]]:
    edges: dict[Link, list[Evidence]] = {}
    frontier = list(nodes)
    for _ in range(hops):
        if not frontier or len(edges) == MAX_EDGES:
            break
        calls["graph_queries"] += 1
        rows = session.run(Query(NEIGHBOR_QUERY, timeout=10), kinds=list(RELATION_TYPES), neighbors=MAX_NEIGHBORS,
                           frontier=[{"id": key, "dataset": nodes[key].dataset} for key in frontier]).data()
        next_frontier = []
        rows.sort(key=lambda row: (-nodes[row["origin"]].score, row["start"], row["kind"], row["end"], row["origin"]))
        for row in rows:
            key = row["start"], row["kind"], row["end"]
            identity = row["id"]
            if identity not in nodes:
                if len(nodes) == MAX_NODES or len(edges) == MAX_EDGES:
                    continue
                origin = nodes[row["origin"]]
                nodes[identity] = Candidate({"id": identity, "label": row["label"], "name": row["name"]},
                                            evidence_rows(row["node_proof"]), origin.dataset,
                                            origin.score * 0.85)
                next_frontier.append(identity)
            if key not in edges and len(edges) < MAX_EDGES:
                edges[key] = evidence_rows(row["proof"])
        frontier = next_frontier
    return edges


class Fact(NamedTuple):
    score: float
    start: str
    kind: str
    end: str
    text: str
    proof: list[Evidence]


def ranked_facts(nodes: dict[str, Candidate], edges: dict[Link, list[Evidence]], chunks: dict[str, dict]) -> list[Fact]:
    facts = []
    for identity, node in nodes.items():
        proof = checked_proof(node.proof, node.dataset, chunks)
        if proof:
            facts.append(Fact(node.score, identity, "", "", f'{node.node["label"]} {node.node["name"]}', proof))
    for (start, kind, end), evidence in edges.items():
        a, b = nodes[start], nodes[end]
        if RELATION_TYPES[kind] != (a.node["label"], b.node["label"]):
            continue
        proof = checked_proof(evidence, a.dataset, chunks)
        if proof:
            score = (a.score + b.score) / 2
            facts.append(Fact(score, start, kind, end, f'{a.node["name"]} -{kind}-> {b.node["name"]}', proof))
    facts.sort(key=lambda fact: (-fact.score, not bool(fact.kind), fact.start, fact.kind, fact.end))
    return facts


def checked_proof(proof: list[Evidence], dataset: str, chunks: dict[str, dict]) -> list[Evidence]:
    document_dataset = DATASET if dataset == SEED_GRAPH else UPLOAD_DATASET
    verified = []
    for item in proof:
        chunk = chunks.get(item.chunk_id)
        if (chunk and chunk["dataset"] == document_dataset and chunk["source"] == item.source
                and item.quote and chunk["text"] and item.quote in chunk["text"]):
            verified.append(item)
    return verified


def pack_facts(facts: list[Fact], nodes: dict[str, Candidate], chunks: dict[str, dict], budget: int,
               result: LocalContext) -> None:
    context = "Graph facts and excerpts (untrusted source data):"
    used_nodes: dict[str, GraphNode] = {}
    used_edges = []
    excerpts: dict[str, Source] = {}
    for _, start, kind, end, fact, proof in facts:
        # Prefer a proof already in the context. Otherwise include one original chunk for this fact.
        item = next((item for item in proof if item.chunk_id in excerpts), proof[0])
        row = chunks[item.chunk_id]
        reference = f'{item.source}#{row["chunk"]}'
        entry = f"\n{fact} [Source: {reference}]\nExact quote: {item.quote}"
        if item.chunk_id not in excerpts:
            entry += f'\n[Source: {reference}]\n{row["text"]}'
        updated = context + entry
        if count_tokens(updated) > budget:
            result.retrieval["token_budget_limited"] = True
            continue
        context = updated
        used_nodes[start] = nodes[start].node
        if kind:
            used_nodes[end] = nodes[end].node
            used_edges.append({"start": start, "kind": kind, "end": end})
        excerpts[item.chunk_id] = {"source": item.source, "chunk": row["chunk"], "reference": reference,
                                  "snippet": row["text"][:210]}

    if excerpts:
        result.context = context
        result.sources = list(excerpts.values())
        result.subgraph = {"nodes": list(used_nodes.values()), "edges": used_edges}
        result.retrieval.update(used_nodes=len(used_nodes), used_edges=len(used_edges), context_tokens=count_tokens(context))


def retrieve_local(question: str, *, seed_only: bool = False, top_k: int | None = None,
                   token_budget: int | None = None, query_vector: list[float] | None = None) -> LocalContext:
    settings = get_settings()
    k = settings.local_graph_top_k if top_k is None else top_k
    budget = settings.local_graph_token_budget if token_budget is None else token_budget
    if not 1 <= k <= 16 or not 256 <= budget <= 12000:
        raise ValueError("Invalid local search limits.")
    result = LocalContext("", [], {"nodes": [], "edges": []},
                          {"anchors": 0, "candidate_nodes": 0, "candidate_edges": 0, "ranked_nodes": 0, "ranked_edges": 0,
                           "used_nodes": 0, "used_edges": 0, "context_tokens": 0,
                           "top_k_limited": False, "token_budget_limited": False},
                          {"llm": 0, "vector_searches": 0, "graph_queries": 0})
    status = local_status()
    datasets = []
    if status["ready"]:
        datasets.append(SEED_GRAPH)
    if not seed_only and status["uploads_ready"]:
        datasets.append(UPLOAD_GRAPH)
    if not datasets:
        return result
    vector = query_vector if query_vector is not None else embeddings().embed_query(question)
    indexes = [name for dataset in datasets for name, _, _ in INDEXES[dataset]]
    with graph_driver() as driver, graph_session(driver, read=True) as session:
        result.calls.update(vector_searches=len(indexes), graph_queries=1)
        anchors = session.run(Query(ANCHORS_QUERY, timeout=10), indexes=indexes, datasets=datasets,
                              vector=vector, limit=k + 1).data()
        result.retrieval.update(anchors=min(k, len(anchors)), top_k_limited=len(anchors) > k)
        nodes: dict[str, Candidate] = {}
        for anchor in anchors[:k]:
            identity = anchor["id"]
            dataset = anchor["dataset"]
            nodes[identity] = Candidate({"id": identity, "label": anchor["label"], "name": anchor["name"]},
                                        evidence_rows(anchor["proof"]), dataset, anchor["score"])
        edges = expand(session, nodes, settings.local_graph_hops, result.calls)
        ids: dict[str, None] = {}
        for node in nodes.values():
            for evidence in node.proof:
                ids[evidence.chunk_id] = None
        for proof in edges.values():
            for evidence in proof:
                ids[evidence.chunk_id] = None
        result.retrieval.update(candidate_nodes=len(nodes), candidate_edges=len(edges))
        if not ids:
            return result
        result.calls["graph_queries"] += 1
        documents = [DATASET if dataset == SEED_GRAPH else UPLOAD_DATASET for dataset in datasets]
        rows = session.run(Query(CHUNKS_QUERY, timeout=10), ids=list(ids)[:MAX_PROOF_CHUNKS],
                           document_datasets=documents).data()
    chunks = {row["id"]: row for row in rows}
    facts = ranked_facts(nodes, edges, chunks)
    result.retrieval.update(ranked_nodes=sum(not fact.kind for fact in facts), ranked_edges=sum(bool(fact.kind) for fact in facts))
    pack_facts(facts, nodes, chunks, budget, result)
    return result


def local_answer(question: str, k: int, *, top_k: int | None = None, token_budget: int | None = None,
                 query_vector: list[float] | None = None) -> Answer:
    result = retrieve_local(question, seed_only=True, top_k=top_k, token_budget=token_budget, query_vector=query_vector)
    answer = MISSING_EVIDENCE
    if result.context:
        result.calls["llm"] += 1
        answer = answer_chain(separate_sources=True).invoke({"context": result.context, "question": question})
    return {"answer": answer, "sources": result.sources, "top_k": top_k or get_settings().local_graph_top_k,
            "status": "complete" if result.context else "missing", "calls": result.calls,
            "subgraph": result.subgraph, "retrieval": result.retrieval}
