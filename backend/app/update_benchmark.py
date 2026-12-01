"""Time a single seed-like document update on disposable database instances."""

import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from urllib.parse import urlparse

from langchain_openai import OpenAIEmbeddings
from qdrant_client import QdrantClient, models

from app import communities, extraction, graph_store, rag
from app.config import get_settings
from app.contracts import evaluation_evidence
from app.evaluation import PRICING, EvaluationUsage, estimate_cost, evaluate_question, evaluation_usage
from app.local_graph import local_answer, ppr_answer
from app.drift import drift_answer

DOCUMENT_NAME = "part6-atlas-archive-receipt.md"
DOCUMENT = (
    "# Project Atlas Archive receipt exceptions\n\n"
    "DataLoom Zrt. supplies archive storage for Project Atlas Archive. Operations logs receipt exceptions "
    "in the Cedar Register. Operations must quarantine unreadable archive packages within 36 hours of receipt. "
    "A receipt alone never proves that a package can be opened."
)
QUESTION = {
    "id": "UPDATE", "type": "local", "required_sources": [DOCUMENT_NAME],
    "question": "Under the Cedar Register procedure for Project Atlas Archive, how soon after receipt must Operations quarantine an unreadable package?",
    "expected_answer": "Operations must quarantine it within 36 hours of receipt.",
}


def run_update(args):
    from app.benchmark import archived_extractions, measure_chunk, save_json

    original = get_settings()
    neo4j, qdrant = args.isolated_neo4j, args.isolated_qdrant
    if (not neo4j or not qdrant or urlparse(neo4j).hostname == urlparse(original.neo4j_uri).hostname
            or urlparse(qdrant).hostname == urlparse(original.qdrant_url).hostname):
        raise ValueError("Provide two separate disposable database hosts.")
    if DOCUMENT_NAME in {path.name for path in rag.SEED_DIR.rglob("*.md")}:
        raise ValueError("The update document already exists in the source corpus.")
    if (args.output / "modern-update.json").exists():
        raise ValueError("The update checkpoint already exists.")

    source_dir = rag.SEED_DIR
    original_docs = rag.seed_graph_chunks()
    revision, nodes, edges, _ = graph_store.read_community_graph()
    archive = archived_extractions(args, snapshot=revision)
    with graph_store.graph_driver() as driver, graph_store.graph_session(driver, read=True) as session:
        graph_store.load_existing_embeddings(session, nodes, None)
    if any(node.embedding is None for node in nodes.values()):
        raise ValueError("The source graph is missing compatible embeddings.")
    seed_ids = set(rag.chunk_ids(rag.seed_chunks()))
    with closing(rag.client()) as source, closing(QdrantClient(url=qdrant)) as target:
        if target.collection_exists(rag.COLLECTION):
            raise ValueError("The disposable Qdrant collection must be empty.")
        points, cursor = source.scroll(rag.COLLECTION, scroll_filter=rag.SEED_FILTER, limit=500,
                                       with_payload=True, with_vectors=True)
        if cursor is not None or {str(point.id) for point in points} != seed_ids:
            raise ValueError("The Qdrant source does not match the seed manifest.")
        rag.ensure_collection(target)
        target.upsert(rag.COLLECTION, [models.PointStruct(id=p.id, vector=p.vector, payload=p.payload) for p in points])
    with TemporaryDirectory(prefix="part6-update-") as directory:
        path = Path(directory)
        shutil.copytree(source_dir, path / "seed")
        cache = path / "cache"
        cache.mkdir()
        for name in ("extractions.sqlite3", "community-reports.sqlite3"):
            source = original.extraction_cache_dir / name
            if source.is_file():
                with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                    with closing(sqlite3.connect(cache / name)) as target:
                        db.backup(target)
        with patch.dict(os.environ, {"NEO4J_URI": neo4j, "NEO4J_PASSWORD": "part6-isolated-demo",
                                     "QDRANT_URL": qdrant, "EXTRACTION_CACHE_DIR": str(cache)}):
            get_settings.cache_clear()
            try:
                _measure_update(args.output / "modern-update.json", path / "seed", revision,
                                original_docs, nodes, edges, archive, measure_chunk, save_json)
            finally:
                get_settings.cache_clear()


def _measure_update(output, seed_dir, revision, original_docs, nodes, edges, archive, measure_chunk, save_json):
    with graph_store.graph_driver() as driver, graph_store.graph_session(driver) as session:
        if session.run("MATCH (n) RETURN count(n) AS count").single()["count"]:
            raise ValueError("The disposable Neo4j instance must be empty.")
        graph_store.ensure_constraints(session, extraction=True)
        indexes = graph_store.ensure_vector_indexes(session, graph_store.EXTRACTED_SEED)
        session.execute_write(graph_store.write_extracted, nodes, edges, fingerprint=rag.chunk_fingerprint(original_docs),
                              snapshot=revision, document_id=None, documents=graph_store.document_rows(original_docs))
        for index in indexes:
            session.run("CALL db.awaitIndex($index, 60)", index=index).consume()

    mode = get_settings().extraction_mode
    phases = {}
    data = {"document": DOCUMENT, "question": QUESTION, "base_snapshot": revision, "phases": phases}
    old_records = {run.chunk_id: run.accepted for run in archive}
    encoder = rag.embeddings
    embedded_documents = []
    embed = OpenAIEmbeddings.embed_documents

    def capture(instance, texts, *args, **kwargs):
        embedded_documents.append(len(texts))
        return embed(instance, texts, *args, **kwargs)

    settings = get_settings()
    started = perf_counter()
    (seed_dir / DOCUMENT_NAME).write_text(DOCUMENT, encoding="utf-8")
    with patch.object(rag, "SEED_DIR", seed_dir):
        vector_docs = rag.seed_chunks()
        graph_docs = rag.seed_graph_chunks()
        phases["load_and_split"] = {"seconds": perf_counter() - started,
                                    "new_vector_chunks": sum(doc.metadata["source"] == DOCUMENT_NAME for doc in vector_docs),
                                    "new_graph_chunks": sum(doc.metadata["source"] == DOCUMENT_NAME for doc in graph_docs)}
        embedding_usage = {}
        token = evaluation_evidence.set(embedding_usage)
        try:
            with (patch.object(rag, "embeddings", side_effect=lambda seed_only=False: encoder(seed_only=True)),
                  patch.object(OpenAIEmbeddings, "embed_documents", autospec=True, side_effect=capture)):
                start = perf_counter()
                added, removed = rag.sync_points(vector_docs)
                phases["vector_update"] = {"seconds": perf_counter() - start, "new": added, "removed": removed, **embedding_usage}
                embedding_usage.clear()
                embedded_documents.clear()
                start = perf_counter()
                tracker = EvaluationUsage()
                scope = evaluation_usage.set(tracker)
                try:
                    runs = [measure_chunk(doc, mode=mode) for doc in graph_docs if doc.id not in old_records]
                finally:
                    evaluation_usage.reset(scope)
                calls = sum(not run.cached for run in runs)
                phases["extraction"] = {"seconds": perf_counter() - start, "archive_reuse": len(old_records),
                                        "model_calls": calls,
                                        "cache_hits": sum(run.cached for run in runs),
                                        "usage": tracker.usage,
                                        "cost_usd": estimate_cost(tracker.usage, calls) if tracker.measured_calls == calls else None}
                if not runs or any(run.error for run in runs):
                    raise ValueError("The new document extraction failed.")
                accepted = old_records | {run.chunk_id: run.accepted for run in runs}
                start = perf_counter()
                update = extraction.publish([accepted[doc.id] for doc in graph_docs], graph_docs, mode=mode)
                phases["graph_update"] = {"seconds": perf_counter() - start, **update, **embedding_usage,
                                           "embeddings_written": sum(embedded_documents),
                                           "embeddings_reused": update["entities"] - sum(embedded_documents)}
        finally:
            evaluation_evidence.reset(token)

        data["local_ready_seconds"] = perf_counter() - started
        data["queries"] = {"local": evaluate_question(QUESTION, local_answer, "pure-local", evidence={})}
        start = perf_counter()
        snapshot, new_nodes, new_edges, sources = graph_store.read_community_graph()
        layout, _ = communities.detect_communities(new_nodes, new_edges)
        phases["leiden"] = {"seconds": perf_counter() - start, "communities": len(layout)}
        data.update(new_entities=len(new_nodes.keys() - nodes.keys()), new_edges=len(new_edges.keys() - edges.keys()),
                    updated_entities=sum(new_nodes[key].description != nodes[key].description
                                         for key in new_nodes.keys() & nodes.keys()),
                    updated_edges=sum(new_edges[key] != edges[key] for key in new_edges.keys() & edges.keys()))
        usage = []
        request = communities.request_report
        def measured_report(*args, **kwargs):
            tracker = EvaluationUsage()
            scope = evaluation_usage.set(tracker)
            try:
                report, calls = request(*args, **kwargs)
            finally:
                evaluation_usage.reset(scope)
            usage.append(estimate_cost(tracker.usage, calls) if tracker.measured_calls == calls else None)
            return report, calls
        start = perf_counter()
        with patch.object(communities, "request_report", side_effect=measured_report):
            reports, metrics = communities.summarize_communities(layout, new_nodes, new_edges, sources,
                                                                   include_original=settings.community_report_passages)
        graph_store.publish_community_index(snapshot, communities.community_config_key(), layout, reports,
                                            proven_sources=sources)
        phases["community_reports"] = {"seconds": perf_counter() - start, **metrics,
                                        "cost_usd": sum(usage) if None not in usage else None}
        rate = PRICING["embedding_tariffs"][settings.openai_embedding_model] / 1_000_000
        for key in ("vector_update", "graph_update"):
            tokens = phases[key].get("embedding_tokens")
            phases[key]["cost_usd"] = tokens * rate if tokens is not None else None
        costs = [phases[key]["cost_usd"] for key in ("vector_update", "graph_update", "extraction", "community_reports")]
        data["total_cost_usd"] = sum(costs) if None not in costs else None
        data["modern_ready_seconds"] = data["local_ready_seconds"] + phases["leiden"]["seconds"] + phases["community_reports"]["seconds"]
        data["queries"]["drift"] = evaluate_question(QUESTION, drift_answer, "drift", evidence={})
        data["queries"]["ppr"] = evaluate_question(QUESTION, ppr_answer, "ppr", evidence={})
        save_json(output, data)
