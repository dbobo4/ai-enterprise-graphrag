"""Combine original evidence from the two highest-scoring Part 6 searches."""

from itertools import zip_longest

from app import global_graph, graph_store, rag
from app.communities import original_report_evidence
from app.config import get_settings
from app.contracts import Answer, Source, evaluation_evidence
from app.drift import answer_from_passages
from app.local_graph import retrieve_local
from app.observability import evaluation_span

HYBRID_MODES = ("local-graph", "global-graph")


def hybrid_answer(question: str, k: int) -> Answer:
    evidence = evaluation_evidence.get()
    local_passages: list[tuple[Source, str]] = []
    with evaluation_span("hybrid-local-retrieval", True):
        local = retrieve_local(question, seed_only=True, passages=local_passages)
        calls = local.calls.copy()
        # This branch can fall back before generation only.
        if not local_passages:
            docs = rag.search_chunks(question, k, seed_only=True)
            if docs is not None:
                calls["vector_searches"] += 1
                for doc, source in zip(docs, rag.source_citations(docs), strict=True):
                    local_passages.append((source, doc.page_content))
    found = set(evidence.get("retrieved_sources", [])) if evidence is not None else set()
    global_passages: list[tuple[Source, str]] = []
    with evaluation_span("hybrid-global-retrieval", True):
        reports = global_graph.select_reports(question, graph_store.read_community_reports(seed_only=True), True)
        maps = global_graph.map_reports(question, reports, True)
        calls["llm"] += 1 + len(reports)
        calls["graph_queries"] += 1
        mapped = {}
        token = evaluation_evidence.set(mapped)
        try:
            _, sources, _ = global_graph.select_answers(reports, maps, seed_only=True)
        finally:
            evaluation_evidence.reset(token)
        admitted = mapped["admitted_report_refs"]
        if admitted and (get_settings().extraction_cache_dir / "community-reports.sqlite3").is_file():
            # One layout query and four graph/proof reads in the existing provenance verifier.
            calls["graph_queries"] += 5
            for entry in original_report_evidence(admitted) or []:
                key, _, passage = entry.removeprefix("Original passage ").partition("]")
                if key.startswith("[") and key[1:] in sources:
                    global_passages.append((sources[key[1:]], passage.lstrip("\n ")))

    combined, seen = [], set()
    for batch in zip_longest(local_passages, global_passages):
        for item in batch:
            if item is None:
                continue
            source, passage = item
            found.add(source["source"])
            key = (source["source"], passage)
            if key not in seen:
                seen.add(key)
                combined.append(item)
    if evidence is not None:
        evidence.update(retrieved_sources=sorted(found), ranked_sources=None)
    answer = answer_from_passages(question, k, combined, calls, True, "hybrid")
    answer["hybrid_modes"] = list(HYBRID_MODES)
    return answer
