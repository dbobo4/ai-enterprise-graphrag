"""Run the seed-only Part 3 measurements and write a standalone report fragment."""

import argparse
import json
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from statistics import median

import anyio
import tiktoken

from app import rag

SAMPLE = (
    "company.md#0", "company.md#4", "people/roles.md#4", "projects/atlas-archive.md#0",
    "vendors/clearid.md#0", "vendors/clearid-audit.md#2", "incidents/atlas.md#0",
    "policies/data.md#0", "meetings/atlas-operations.md#1", "emails/finance-training.md#0",
)
MODES = {
    "standard": "Vector Standard", "multi-step": "Vector Multi-step",
    "graph": "Reviewed Graph RAG", "local-graph": "Local Graph RAG",
}


def distribution(values):
    return {"min": min(values), "median": median(values), "max": max(values), "total": sum(values)}


def corpus():
    documents, ids = rag.seed_chunks()
    encode = tiktoken.get_encoding("o200k_base").encode_ordinary
    rows = {}
    for document, identity in zip(documents, ids, strict=True):
        metadata = document.metadata
        ref = f'{metadata["source"]}#{metadata["chunk"]}'
        rows[ref] = (document, identity, len(encode(document.page_content)))
    return rows


def corpus_summary(rows):
    return {
        "documents": len({document.metadata["source"] for document, _, _ in rows.values()}),
        "chunks": len(rows), "tokenizer": "o200k_base",
        "tokens": distribution([tokens for _, _, tokens in rows.values()]),
        "sample": [{"reference": ref, "chunk_id": rows[ref][1], "tokens": rows[ref][2]} for ref in SAMPLE],
    }


def graph_metrics(nodes, edges):
    """Use the same business-only multigraph definition before and after resolution."""
    from app.extraction import normalized_name

    neighbours = {identity: set() for identity in nodes}
    degree = Counter()
    node_evidence, edge_evidence = set(), set()
    edge_count = 0
    for node in nodes.values():
        node_evidence.update((node.label, normalized_name(node.attributes["name"]), proof) for proof in node.evidence)
    for (start, kind, end), proofs in edges.items():
        if start not in nodes or end not in nodes:
            continue
        edge_count += 1
        degree.update((start, end))
        neighbours[start].add(end)
        neighbours[end].add(start)
        a, b = nodes[start], nodes[end]
        triple = (a.label, normalized_name(a.attributes["name"]), kind, b.label, normalized_name(b.attributes["name"]))
        edge_evidence.update((triple, proof) for proof in proofs)
    unseen = set(nodes)
    largest = 0
    while unseen:
        pending = [unseen.pop()]
        size = 0
        while pending:
            identity = pending.pop()
            size += 1
            adjacent = neighbours[identity] & unseen
            unseen.difference_update(adjacent)
            pending.extend(adjacent)
        largest = max(largest, size)
    top = min(nodes, key=lambda identity: (-degree[identity], identity), default=None)
    top_neighbours = []
    if top is not None:
        for start, kind, end in edges:
            if top in (start, end) and start in nodes and end in nodes:
                top_neighbours.append([nodes[start].attributes["name"], kind, nodes[end].attributes["name"]])
    return {
        "nodes": len(nodes), "edges": edge_count, "largest_component": largest,
        "distinct_entity_proofs": len(node_evidence), "distinct_relationship_proofs": len(edge_evidence),
        "isolated": sum(not adjacent for adjacent in neighbours.values()),
        "single_chunk": sum(len({proof.chunk_id for proof in node.evidence}) == 1 for node in nodes.values()),
        "highest_degree": None if top is None else [nodes[top].label, nodes[top].attributes["name"], degree[top]],
        "highest_degree_facts": top_neighbours,
    }


def fact_keys(extraction):
    from app.extraction import normalized_name

    entities = [(entity.label, normalized_name(entity.name)) for entity in extraction.entities]
    relationships = {(entities[relation.start], relation.kind, entities[relation.end]) for relation in extraction.relationships}
    return set(entities), relationships


def extraction_summary(runs):
    labels, kinds, raw_labels, raw_kinds, issues = Counter(), Counter(), Counter(), Counter(), Counter()
    rows, usage = [], Counter()
    for run in runs:
        entities, relations = fact_keys(run.accepted)
        labels.update(label for label, _ in entities)
        kinds.update(kind for _, kind, _ in relations)
        raw_labels.update(entity.label for entity in run.raw.entities)
        raw_kinds.update(relation.kind for relation in run.raw.relationships)
        issues.update(issue.partition(": ")[2].partition(" '")[0] for issue in run.issues)
        rows.append({
            "reference": f"{run.source}#{run.chunk}", "chunk_id": run.chunk_id, "tokens": run.tokens,
            "entities": len(entities), "triplets": len(relations), "relation_types": len({kind for _, kind, _ in relations}),
            "entities_per_1000": 1000 * len(entities) / run.tokens,
            "triplets_per_1000": 1000 * len(relations) / run.tokens,
        })
        usage.update(run.usage)
    return {
        "chunks": len(runs), "model": runs[0].model, "mode": runs[0].mode,
        "accepted_entities": labels, "accepted_relations": kinds, "raw_entity_types": raw_labels,
        "raw_relation_types": raw_kinds, "issues": issues, "token_usage": usage,
        "cached_chunks": sum(run.cached for run in runs), "recorded_work_seconds": sum(run.seconds for run in runs),
        "malformed_outputs": sum(run.error is not None for run in runs),
        "measured_calls": len(runs), "new_calls": sum(not run.cached for run in runs),
        "distributions": {key: distribution([row[key] for row in rows]) for key in (
            "tokens", "entities", "triplets", "relation_types", "entities_per_1000", "triplets_per_1000",
        )},
        "rows": rows,
    }


def matched_deltas(base, other):
    deltas = []
    for first, candidate in zip(base, other, strict=True):
        if first.chunk_id != candidate.chunk_id:
            raise ValueError("Compare the same chunk at each position.")
        base_entities, base_facts = fact_keys(first.accepted)
        entities, facts = fact_keys(candidate.accepted)
        deltas.append({
            "reference": f"{first.source}#{first.chunk}", "chunk_id": first.chunk_id,
            "new_entities": sorted(entities - base_entities),
            "new_triplets": sorted(facts - base_facts),
            "baseline_only_triplets": sorted(base_facts - facts),
            "overlapping_triplets": len(base_facts & facts),
        })
    return deltas


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    pending.replace(path)


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def extraction_measurements(args):
    from app.extraction import extract_chunk

    rows = corpus()
    primary = partial(extract_chunk, model=args.primary_model)
    variants = {}
    schema = {}

    def extract(ref, call: Callable):
        document, identity, _ = rows[ref]
        return call(document, identity)

    def save():
        save_json(args.output / "extraction.json", {
            "corpus": corpus_summary(rows),
            "primary": {ref: run.model_dump(mode="json") for ref, run in schema.items()},
            "variants": {name: [run.model_dump(mode="json") for run in runs] for name, runs in variants.items()},
        })

    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for ref, run in zip(SAMPLE, pool.map(partial(extract, call=primary), SAMPLE), strict=True):
                schema[ref] = run
                print(f"{ref}  {len(run.accepted.entities)} entities, {len(run.accepted.relationships)} relations, "
                      f"{len(run.issues)} validation issues", flush=True)
            if args.sample_only:
                return
            remaining = [ref for ref in rows if ref not in schema]
            for offset in range(0, len(remaining), args.workers):
                batch = remaining[offset:offset + args.workers]
                for ref, run in zip(batch, pool.map(partial(extract, call=primary), batch), strict=True):
                    schema[ref] = run
                if offset % (5 * args.workers) == 0 or len(schema) == len(rows):
                    save()
                    print(f"{len(schema)}/{len(rows)} seed chunks", flush=True)
            variants["schema"] = [schema[ref] for ref in SAMPLE]
            for name in ("free", "gleaning", "alternate"):
                variants[name] = []
                calls = []
                for ref in SAMPLE:
                    if name == "gleaning":
                        call = partial(primary, mode="gleaning", previous=schema[ref].accepted)
                    elif name == "free":
                        call = partial(primary, mode="free")
                    else:
                        call = partial(extract_chunk, model=args.comparison_model)
                    calls.append(call)
                for offset in range(0, len(SAMPLE), args.workers):
                    batch = slice(offset, offset + args.workers)
                    for run in pool.map(extract, SAMPLE[batch], calls[batch]):
                        variants[name].append(run)
                save()
                print(f"{name}: {len(SAMPLE)} matched chunks", flush=True)
    finally:
        save()
    extraction_metrics(args.output)


def extraction_metrics(output):
    from app.extraction import ExtractionRun, build_graph

    artifact = load_json(output / "extraction.json")
    if not artifact or not artifact["primary"]:
        return {}
    schema = [ExtractionRun.model_validate(run) for run in artifact["primary"].values()]
    variants = {}
    for name, runs in artifact["variants"].items():
        if runs:
            variants[name] = [ExtractionRun.model_validate(run) for run in runs]
    before_nodes, before_edges, _ = build_graph(schema, deduplicate=False)
    after_nodes, after_edges, conflicts = build_graph(schema, deduplicate=True)
    metrics = {name: extraction_summary(runs) for name, runs in variants.items()}
    metrics["corpus"] = extraction_summary(schema)
    resolved = []
    for node in after_nodes.values():
        refs = sorted({f"{proof.source}:{proof.chunk_id}" for proof in node.evidence})
        if len(refs) > 1:
            resolved.append({"label": node.label, "name": node.attributes["name"], "sources": refs})
    resolved.sort(key=lambda item: (-len(item["sources"]), item["name"]))
    metrics["deduplication"] = {
        "before": graph_metrics(before_nodes, before_edges), "after": graph_metrics(after_nodes, after_edges),
        "multiple_descriptions": len(conflicts), "examples": resolved[:5],
    }
    metrics["deltas"] = {}
    for name in ("free", "gleaning", "alternate"):
        if len(variants.get(name, [])) == len(variants.get("schema", [])) == len(SAMPLE):
            metrics["deltas"][name] = matched_deltas(variants["schema"], variants[name])
    metrics["corpus_shape"] = artifact["corpus"]
    save_json(output / "extraction-metrics.json", metrics)
    return metrics


def context_change(base, candidate):
    before = {source["reference"] for source in base["sources"]}
    after = {source["reference"] for source in candidate["sources"]}
    return {
        "id": base["id"], "new_sources": sorted(after - before), "lost_sources": sorted(before - after),
        "answer_text_changed": base["answer"] != candidate["answer"], "before": base.get("retrieval"),
        "after": candidate.get("retrieval"), "base_coverage": base["source_coverage"],
        "variant_coverage": candidate["source_coverage"],
    }


def display_metrics(lines, metrics):
    lines.extend(["", "### Automatic extraction and provenance", ""])
    overall = metrics["corpus"]
    lines.append(f'{overall["model"]} processed {overall["chunks"]} of {metrics["corpus_shape"]["chunks"]} chunks. '
                 f'{overall["malformed_outputs"]} responses failed structured parsing. '
                 f'The local validator rejected {sum(overall["issues"].values())} records. '
                 f'Counts and densities describe unique accepted entity names and directed facts within a chunk.')
    lines.extend(["", "| Per chunk | Min | Median | Max |", "|---|---:|---:|---:|"])
    for key, values in overall["distributions"].items():
        lines.append(f'| {key.replace("_", " ")} | {values["min"]:.2f} | {values["median"]:.2f} | {values["max"]:.2f} |')
    for key in ("accepted_entities", "accepted_relations", "raw_entity_types", "raw_relation_types", "issues"):
        values = overall[key]
        display = ", ".join(f"{name} ({count})" for name, count in sorted(values.items())) or "none"
        lines.append(f'- {key.replace("_", " ").capitalize()} — {display}.')
    for label, descending in (("Most", True), ("Least", False)):
        examples = sorted(overall["rows"], key=lambda row: row["triplets_per_1000"], reverse=descending)[:3]
        for row in examples:
            lines.append(f'- {label} dense — {row["reference"]} ({row["chunk_id"]}), {row["entities"]} entities and '
                         f'{row["triplets"]} triplets in {row["tokens"]} tokens.')
    lines.extend(["", "### Deduplication", "",
                  "| State | Nodes | Business links | Largest weak component | Isolated nodes | Single-chunk nodes | Entity proofs | Link proofs |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"])
    keys = ("nodes", "edges", "largest_component", "isolated", "single_chunk", "distinct_entity_proofs", "distinct_relationship_proofs")
    for stage in ("before", "after"):
        graph = metrics["deduplication"][stage]
        values = " | ".join(str(graph[key]) for key in keys)
        lines.append(f"| {stage.capitalize()} | {values} |")
    before, after = metrics["deduplication"]["before"], metrics["deduplication"]["after"]
    lines.append(f'\nResolution removed {before["nodes"] - after["nodes"]} node duplicates and '
                 f'{before["edges"] - after["edges"]} link duplicates.')
    lines.append(f'{metrics["deduplication"]["multiple_descriptions"]} canonical nodes retained multiple distinct descriptions.')
    for entry in metrics["deduplication"]["examples"]:
        lines.append(f'- {entry["name"]} ({entry["label"]}) retained evidence from {len(entry["sources"])} chunks.')
    if after["highest_degree"] is not None:
        label, name, degree = after["highest_degree"]
        links = "; ".join(" → ".join(fact) for fact in after["highest_degree_facts"])
        lines.append(f'{name} ({label}) has the highest degree, {degree}. Incident business links — {links}.')
    lines.extend(["", "### Matched extraction experiments", "",
                  "| Condition | Model | Entity mentions | Triplets | Rejected records | Input tokens | Output tokens | Recorded API seconds |",
                  "|---|---|---:|---:|---:|---:|---:|---:|"])
    for name in ("schema", "free", "gleaning", "alternate"):
        if name not in metrics:
            lines.append(f'| {name} | Not run | — | — | — | — | — | — |')
            continue
        run = metrics[name]
        usage = run["token_usage"]
        lines.append(f'| {name} | {run["model"]} | {sum(run["accepted_entities"].values())} | '
                     f'{sum(run["accepted_relations"].values())} | {sum(run["issues"].values())} | '
                     f'{usage.get("input_tokens", "unavailable")} | {usage.get("output_tokens", "unavailable")} | '
                     f'{run["recorded_work_seconds"]:.2f} |')
    for name, changes in metrics["deltas"].items():
        added = sum(len(row["new_triplets"]) for row in changes)
        lines.append(f'- {name} returned {added} directed facts distinct from the initial schema pass after exact fact normalization.')


def display_evaluation(lines, runs, variations):
    lines.extend(["", "### Fresh seed-only comparison", "",
                  "| Mode | Category | Finished | Source coverage | Average latency | Model calls | Vector searches | Neo4j queries |",
                  "|---|---|---:|---:|---:|---:|---:|---:|"])
    for mode, run in runs.items():
        for category, summary in {"overall": run["summary"], **run["categories"]}.items():
            coverage = summary["average_source_coverage"]
            seconds = summary["average_response_time_seconds"]
            calls = summary["calls"] or {}
            latency = "—" if seconds is None else f"{seconds:.2f} s"
            fraction = "—" if coverage is None else f"{coverage:.1%}"
            lines.append(f'| {MODES[mode]} | {category} | {summary["successful"]}/{summary["total"]} | '
                         f'{fraction} | {latency} | {calls.get("llm", "—")} | {calls.get("vector_searches", "—")} | '
                         f'{calls.get("graph_queries", "—")} |')
    lines.append("\nCoverage measures retrieved reference documents. Review answer correctness and support against the full source excerpts.")
    for mode, run in runs.items():
        measured = Counter()
        for item in run["results"]:
            measured.update(item.get("token_usage") or {})
        lines.extend(["", f'#### {MODES[mode]}', ""])
        if measured:
            lines.append("Reported usage — " + ", ".join(f"{key.replace('_', ' ')} {count:,}" for key, count in measured.items()) + ".")
        for item in run["results"]:
            answer = item["answer"] or item["error"] or "(empty answer)"
            sources = ", ".join(source["reference"] for source in item["sources"]) or "none"
            lines.append(f'- **{item["id"]}** — {" ".join(answer.split())} Sources — {sources}.')
            if item["type"] == "multi-hop" and item.get("subgraph"):
                names = {node["id"]: node["name"] for node in item["subgraph"]["nodes"]}
                edges = []
                for edge in item["subgraph"]["edges"]:
                    edges.append(f'{names[edge["start"]]} → {edge["kind"]} → {names[edge["end"]]}')
                if edges:
                    lines.append(f'  - Graph facts in context — {"; ".join(edges)}.')
    lines.extend(["", "### Context budget experiments", ""])
    for factor, result in variations.items():
        if factor == "baseline":
            continue
        lines.append(f'- {factor} changed from {result["baseline"]} to {result["settings"][factor]}.')
        for change in result["changes"]:
            before, after = change["before"], change["after"]
            if before is None or after is None:
                lines.append(f'  - {change["id"]} — Diagnostics unavailable.')
                continue
            lines.append(f'  - {change["id"]} — {before["anchors"]} → {after["anchors"]} anchors, '
                         f'{before["used_edges"]} → {after["used_edges"]} used links, '
                         f'{before["context_tokens"]} → {after["context_tokens"]} context tokens. '
                         f'Added sources — {", ".join(change["new_sources"]) or "none"}. '
                         f'Dropped sources — {", ".join(change["lost_sources"]) or "none"}. '
                         f'Answer text {"changed" if change["answer_text_changed"] else "was identical"}.')


def write_report(output):
    metrics = extraction_metrics(output)
    runs = load_json(output / "evaluation.json")
    variations = load_json(output / "context-controlled.json") or load_json(output / "context-variants.json")
    lines = ["## Fresh Part 3 run", ""]
    if metrics:
        display_metrics(lines, metrics)
    if runs:
        display_evaluation(lines, runs, variations)
    if not metrics and not runs:
        raise ValueError("Run the extraction or evaluation measurements first.")
    lines.append("")
    (output / "part3-run.md").write_text("\n".join(lines), encoding="utf-8")


async def evaluation_measurements(args):
    from app.evaluation import evaluate_corpus, load_questions

    questions = load_questions(args.questions)
    runs = {}
    fingerprint = rag.seed_manifest()["fingerprint"]
    for mode in MODES:
        print(f"Evaluating {MODES[mode]}", flush=True)
        run = await evaluate_corpus(questions, mode)
        if run["corpus"]["fingerprint"] != fingerprint:
            raise ValueError("The corpus changed across modes. Compare one fixed corpus.")
        runs[mode] = run
        save_json(args.output / "evaluation.json", runs)


async def context_measurements(args):
    from app.config import get_settings
    from app.evaluation import load_questions, run_evaluation
    from app.local_graph import local_answer, local_status

    settings = get_settings()
    top_k = args.top_k if args.top_k is not None else min(16, settings.local_graph_top_k * 2)
    budget = args.token_budget if args.token_budget is not None else min(12000, settings.local_graph_token_budget * 2)
    if not 1 <= top_k <= 16 or not 256 <= budget <= 12000:
        raise ValueError("The sensitivity runs need supported top_k and token budget values.")
    if top_k == settings.local_graph_top_k or budget == settings.local_graph_token_budget:
        raise ValueError("Supply a different top_k and token budget for the sensitivity runs.")
    if not (await anyio.to_thread.run_sync(local_status))["ready"]:
        raise ValueError("Synchronize the extracted seed graph before the context comparison.")
    questions = load_questions(args.questions)
    texts = [question["question"] for question in questions]
    vectors = await anyio.to_thread.run_sync(rag.embeddings().embed_documents, texts)
    query_vectors = dict(zip(texts, vectors, strict=True))

    def answer(question, k, **limits):
        return local_answer(question, k, query_vector=query_vectors[question], **limits)

    conditions = {
        "baseline": {"top_k": settings.local_graph_top_k, "token_budget": settings.local_graph_token_budget},
        "top_k": {"top_k": top_k},
        "token_budget": {"token_budget": budget},
    }
    variants = {}
    for name, limits in conditions.items():
        print(f"Fixed-vector context condition: {name}", flush=True)
        run = await anyio.to_thread.run_sync(partial(run_evaluation, questions, partial(answer, **limits), system="local-graph"))
        result = {"settings": limits, "run": run, "changes": []}
        if name != "baseline":
            base = variants["baseline"]["run"]["results"]
            result["baseline"] = conditions["baseline"][name]
            result["changes"] = [
                context_change(first, candidate)
                for first, candidate in zip(base, run["results"], strict=True)
            ]
        variants[name] = result
        save_json(args.output / "context-controlled.json", variants)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("corpus", "extract", "evaluate", "context", "report"))
    parser.add_argument("--seed-dir", type=Path, default=rag.SEED_DIR)
    parser.add_argument("--questions", type=Path, default=Path("/app/evaluation/questions.json"))
    parser.add_argument("--output", type=Path, default=Path("/app/evaluation/results"))
    parser.add_argument("--primary-model", default=None)
    parser.add_argument("--comparison-model", default="gpt-4.1-mini")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--sample-only", action="store_true")
    parser.add_argument("--top-k", type=int)
    parser.add_argument("--token-budget", type=int)
    args = parser.parse_args()
    if not 1 <= args.workers <= 8:
        parser.error("--workers must be between 1 and 8.")
    rag.SEED_DIR = args.seed_dir
    if args.command == "corpus":
        print(json.dumps(corpus_summary(corpus()), indent=2))
    elif args.command == "extract":
        extraction_measurements(args)
    elif args.command == "evaluate":
        anyio.run(evaluation_measurements, args)
    elif args.command == "context":
        anyio.run(context_measurements, args)
    else:
        write_report(args.output)


if __name__ == "__main__":
    try:
        cli()
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        raise SystemExit(f"Benchmark interrupted ({type(exc).__name__}, provider status {status}). See any JSON files already written.") from None
