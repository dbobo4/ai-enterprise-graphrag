import asyncio
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.documents import Document

from app import benchmark, global_graph
from app.benchmark import ExtractionRun, MODES, context_change, display_evaluation, graph_metrics, matched_deltas
from app.evaluation import summarize
from app.extraction import Entity, Extraction, Relationship, build_graph


def extraction(chunk, project, supplier):
    return ExtractionRun(
        source=f"{chunk}.md", chunk=0, chunk_id=chunk, tokens=20, model="offline", mode="schema",
        raw=Extraction(entities=[], relationships=[]), issues=[], usage={}, seconds=0,
        accepted=Extraction(entities=[
            Entity(label="Vendor", name=supplier, description=supplier, quote=supplier),
            Entity(label="Project", name=project, description=project, quote=project),
            Entity(label="Person", name="Ági", description="An individual", quote="Ági"),
        ], relationships=[Relationship(start=0, end=1, kind="SUPPLIES", quote=f"{supplier} supplies {project}")]),
    )


class BenchmarkMeasurementsTests(unittest.TestCase):
    def test_golden_checkpoint_scores_the_saved_context_without_searching_twice(self):
        question = {"id": "Q01", "type": "local", "question": "Who leads Atlas?",
                    "expected_answer": "Anna", "required_sources": ["atlas.md"]}
        with TemporaryDirectory() as output:
            args = SimpleNamespace(questions=Path(output) / "questions.json", output=Path(output), workers=1,
                                   modes=["standard"], limit=None, search_only=True, export_experiment=False)
            benchmark.save_json(args.questions, [question])
            import app.evaluation as evaluation

            def search(question, respond, mode, evidence):
                evidence["context"] = ["Anna leads Atlas."]
                return {"error": None, "answer": "Anna"}

            def judge(question, result, evidence):
                self.assertEqual(evidence["context"], ["Anna leads Atlas."])
                result["metrics"] = {"answer_correctness": {"score": 1.0}}

            with (patch.object(evaluation, "prepare_evaluation", return_value=(None, {"fingerprint": "stable"})),
                  patch.object(evaluation, "ensure_same_indexes"),
                  patch.object(benchmark, "evaluate_question", side_effect=search) as retrieval,
                  patch.object(benchmark, "summarize_evaluation", side_effect=lambda rows: rows),
                  patch.object(evaluation, "judge_question", side_effect=judge) as judge_call,
                  patch("builtins.print")):
                benchmark.golden_measurements(args)
                self.assertFalse(benchmark.load_json(args.output / "golden-standard.json")["complete"])
                args.search_only = False
                benchmark.golden_measurements(args)
                benchmark.golden_measurements(args)
                retrieval.assert_called_once()
                judge_call.assert_called_once()
            self.assertTrue(benchmark.load_json(args.output / "golden-standard.json")["complete"])

    def test_multistep_cli_reuses_and_closes_its_own_http_pool_on_each_loop(self):
        from app import chat, evaluation, rag

        question = {"id": "Q01", "type": "multi-hop", "question": "Who leads Atlas?",
                    "expected_answer": "Anna", "required_sources": ["atlas.md"]}
        scopes = []

        async def search(question, k, **kwargs):
            client = rag.openai_async_http.get()
            self.assertIsNotNone(client)
            self.assertFalse(client.is_closed)
            scopes.append((asyncio.get_running_loop(), client))
            return [], False

        def evaluate(question, respond, mode, evidence):
            return {**respond(question["question"], 4), "error": None}

        with TemporaryDirectory() as output:
            args = SimpleNamespace(questions=Path(output) / "questions.json", output=Path(output), workers=2,
                                   modes=["multi-step"], limit=None, search_only=True, export_experiment=False)
            benchmark.save_json(args.questions, [question, {**question, "id": "Q02"}])
            with (patch.object(chat, "multi_step_search", side_effect=search),
                  patch.object(evaluation, "prepare_evaluation", return_value=(None, {"fingerprint": "stable"})),
                  patch.object(evaluation, "ensure_same_indexes"),
                  patch.object(benchmark, "evaluate_question", side_effect=evaluate),
                  patch.object(benchmark, "summarize_evaluation", side_effect=lambda rows: rows),
                  patch("builtins.print")):
                benchmark.golden_measurements(args)
                args.output = Path(output) / "second"
                benchmark.golden_measurements(args)

        first_loop, first_client = scopes[0]
        second_loop, second_client = scopes[2]
        self.assertEqual(len(scopes), 4)
        self.assertEqual(scopes[1], (first_loop, first_client))
        self.assertEqual(scopes[3], (second_loop, second_client))
        self.assertIsNot(first_loop, second_loop)
        self.assertIsNot(first_client, second_client)
        self.assertTrue(first_client.is_closed and second_client.is_closed)
        self.assertTrue(first_loop.is_closed() and second_loop.is_closed())

    def test_scoring_replays_identical_answers_and_rechecks_saved_context(self):
        from app import local_graph
        question = {"id": "Q", "type": "local", "question": "Who leads Atlas?",
                    "expected_answer": "Anna", "required_sources": ["atlas.md"]}
        source = {"source": "atlas.md", "chunk": 0, "reference": "atlas.md#0", "snippet": "Anna leads Atlas."}
        local = local_graph.LocalContext("Anna leads Atlas.", [source], {"nodes": [], "edges": []}, {},
                                         {"llm": 0, "vector_searches": 1, "graph_queries": 2})
        with TemporaryDirectory() as output:
            args = SimpleNamespace(questions=Path(output) / "questions.json", output=Path(output), workers=1)
            benchmark.save_json(args.questions, [question])
            with (patch.object(benchmark.graph_store, "current_extraction_snapshot", return_value="snapshot"),
                  patch.object(benchmark, "local_status", return_value={"ready": True}),
                  patch.object(benchmark.rag, "corpus_status", return_value={"seed_ready": True}),
                  patch.object(benchmark.rag, "seed_manifest", return_value={"fingerprint": "corpus"}),
                  patch.object(benchmark.rag, "embeddings") as encoder,
                  patch.object(local_graph, "retrieve_local", return_value=local),
                  patch.object(local_graph, "answer_chain") as generator, patch("builtins.print")):
                encoder.return_value.embed_documents.return_value = [[1.0]]
                generator.return_value.invoke.return_value = "Anna."
                benchmark.feedback_local_measurements(args)
                benchmark.feedback_local_measurements(args)
                generator.return_value.invoke.assert_called_once()
                encoder.return_value.embed_documents.assert_called_once()
                local.context = "A different source passage."
                with self.assertRaisesRegex(ValueError, "retrieval changed"):
                    benchmark.feedback_local_measurements(args)
                generator.return_value.invoke.assert_called_once()

                # Only the fallback provider reported usage. The paid Local call also counts.
                args.output = Path(output) / "missing-usage"
                generator.return_value.invoke.return_value = benchmark.rag.MISSING_EVIDENCE
                evaluate = benchmark.evaluate_question
                usage = {"input_tokens": 10, "output_tokens": 2, "total_tokens": 12}

                def evaluate_with_fallback_usage(*args):
                    row = evaluate(*args)
                    if row.get("fallback"):
                        row["token_usage"] = usage
                    return row

                vector_answer = {"answer": "Anna.", "top_k": 4, "sources": [source], "status": "complete",
                                 "calls": {"llm": 1, "graph_queries": 0, "vector_searches": 1}}
                with patch("app.chat.standard_answer", return_value=vector_answer), patch.object(
                    benchmark, "evaluate_question", side_effect=evaluate_with_fallback_usage
                ):
                    benchmark.feedback_local_measurements(args)
                fallback = benchmark.load_json(args.output / "feedback3-answers-snapshot.json")["results"]["Q"]["fallback"]
                self.assertEqual(fallback["extra_token_usage"], usage)
                self.assertEqual(fallback["result"]["calls"]["llm"], 2)
                self.assertNotIn("token_usage", fallback["result"])

    def test_indexing_estimate_pairs_vector_windows_with_the_published_graph_archive(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "project.md").write_text("Vendor supplies the project. " * 60, encoding="utf-8")
            args = SimpleNamespace(archive=None, output=path)
            with (patch.object(benchmark.rag, "SEED_DIR", path),
                  patch.object(benchmark, "get_settings", return_value=SimpleNamespace(graph_chunk_size=2600))):
                vector = benchmark.rag.seed_chunks()
                graph = benchmark.rag.seed_chunks(size=2600)
                self.assertGreater(len(vector), len(graph))

                def record(doc):
                    run = extraction(doc.id, "Project", "Vendor").model_copy(update={
                        "source": "project.md", "chunk": doc.metadata["chunk"], "usage": {"input_tokens": 20, "output_tokens": 5},
                    })
                    return run.model_dump()

                benchmark.save_json(path / "extraction.json", {"primary": {doc.id: record(doc) for doc in vector}})
                benchmark.save_json(path / "feedback3-chunks-2600.json", {"complete": True,
                    "settings": {"size": 2600, "fingerprint": benchmark.rag.chunk_fingerprint(graph)},
                    "rows": {doc.id: {"run": record(doc)} for doc in graph}})
                runs = benchmark.archived_extractions(args)
                nodes, _ = build_graph(runs)
                estimate = benchmark.ten_document_estimate(runs, nodes, 2)
                self.assertEqual(estimate["chunk_count"], 10 * len(vector))
                self.assertEqual(estimate["extraction_calls"], 10 * len(graph))
                self.assertEqual(estimate["extraction_reported_input_tokens"], 200 * len(graph))
                args.archive = path / "extraction.json"
                self.assertEqual(len(benchmark.archived_extractions(args)), len(vector))
                with self.assertRaisesRegex(ValueError, "published knowledge graph"):
                    benchmark.archived_extractions(args, snapshot="different")

    def test_dedup_uses_the_same_business_graph_and_preserves_proof_identities(self):
        runs = [
            extraction("one", "Project Atlas", "ClearID"),
            extraction("two", "Project Atlas", "ClearID"),
            extraction("three", "Project Atlas Archive", "ClearID Audit"),
        ]
        before_nodes, before_edges = build_graph(runs, deduplicate=False)
        after_nodes, after_edges = build_graph(runs)
        before, after = graph_metrics(before_nodes, before_edges), graph_metrics(after_nodes, after_edges)
        self.assertEqual((before["nodes"], before["edges"]), (9, 3))
        self.assertEqual((after["nodes"], after["edges"]), (5, 2))
        self.assertEqual((before["largest_component"], after["largest_component"]), (2, 2))
        self.assertEqual((before["isolated"], after["isolated"]), (3, 1))
        self.assertEqual(after["single_chunk"], 2)
        self.assertEqual(before["distinct_entity_proofs"], after["distinct_entity_proofs"])
        self.assertEqual(before["distinct_relationship_proofs"], after["distinct_relationship_proofs"])

    def test_matched_experiments_reuse_primary_artifact_and_old_reports_match(self):
        rows = {}
        for name in ("one", "two", "other"):
            rows[f"{name}.md#0"] = Document(id=name, page_content="ClearID supplies Project Atlas.",
                                            metadata={"source": f"{name}.md", "chunk": 0})
        sample = ("one.md#0", "two.md#0")
        settings = {"primary_model": "primary", "comparison_model": "comparison", "workers": 2, "sample_only": False}

        def extract(document, *, model, mode, previous):
            run = extraction(document.id, "Project Atlas", "ClearID")
            if mode == "gleaning":
                self.assertEqual(previous, run.accepted)
            else:
                self.assertIsNone(previous)
            return run.model_copy(update={"model": model, "mode": mode})

        with TemporaryDirectory() as directory:
            output = Path(directory)
            with (patch.object(benchmark, "SAMPLE", sample), patch.object(benchmark, "corpus", return_value=rows),
                  patch.object(benchmark, "measure_chunk", side_effect=extract) as model, patch("builtins.print")):
                with patch.object(benchmark, "load_json", side_effect=AssertionError("Fresh runs already have validated records")):
                    benchmark.extraction_measurements(SimpleNamespace(output=output, **settings))
                metrics_path = output / "extraction-metrics.json"
                fresh_metrics = benchmark.load_json(metrics_path)
                path = output / "extraction.json"
                artifact = benchmark.load_json(path)
                self.assertEqual(tuple(artifact["primary"]), (*sample, "other.md#0"))
                self.assertEqual(tuple(artifact["variants"]), ("free", "gleaning", "alternate"))
                self.assertEqual(model.call_count, 9)
                with self.assertRaises(FileExistsError):
                    benchmark.extraction_measurements(SimpleNamespace(output=output, **{**settings, "sample_only": True}))
                self.assertEqual(benchmark.load_json(path), artifact)
                self.assertEqual(model.call_count, 9)
                metrics = benchmark.extraction_metrics(output)
                self.assertEqual(benchmark.load_json(metrics_path), fresh_metrics)
                self.assertEqual(metrics["schema"]["chunks"], 2)
                self.assertEqual(metrics["alternate"]["model"], "comparison")
                self.assertEqual(set(metrics["deltas"]), {"free", "gleaning", "alternate"})

                artifact["variants"]["schema"] = [artifact["primary"][ref] for ref in sample]
                benchmark.save_json(path, artifact)
                self.assertEqual(benchmark.extraction_metrics(output), metrics)

    def test_paired_comparisons_require_the_same_chunk_id(self):
        base = extraction("one", "Project Atlas", "ClearID")
        alternate = extraction("one", "Project Atlas Archive", "ClearID")
        result = matched_deltas([base], [alternate])[0]
        self.assertEqual(result["new_triplets"], [(("Vendor", "clearid"), "SUPPLIES", ("Project", "project atlas archive"))])
        with self.assertRaisesRegex(ValueError, "same chunk"):
            matched_deltas([base], [extraction("two", "Project Atlas", "ClearID")])

    def test_context_change_compares_exact_source_refs(self):
        base = {"id": "Q01", "answer": "Unknown", "sources": [{"reference": "one#0"}], "source_coverage": 0}
        variant = dict(base, answer="Atlas", sources=[{"reference": "one#1"}], source_coverage=1)
        self.assertEqual(context_change(base, variant), {
            "id": "Q01", "new_sources": ["one#1"], "lost_sources": ["one#0"], "answer_text_changed": True,
            "before": None, "after": None, "base_coverage": 0, "variant_coverage": 1,
        })

    def test_context_comparison_embeds_questions_once_and_changes_one_limit_at_a_time(self):
        questions = Path(__file__).resolve().parents[2] / "evaluation/questions.json"
        texts = [item["question"] for item in benchmark.historical_questions(questions)]
        self.assertEqual(len(texts), 12)
        vectors = [[float(i)] for i in range(len(texts))]
        with TemporaryDirectory() as directory:
            args = SimpleNamespace(questions=questions, output=Path(directory), top_k=2, token_budget=512)
            settings = SimpleNamespace(local_graph_top_k=4, local_graph_token_budget=1024)
            with (patch.object(benchmark, "get_settings", return_value=settings),
                  patch.object(benchmark, "local_status", return_value={"ready": True}),
                  patch.object(benchmark.rag, "embeddings") as embeddings,
                  patch.object(benchmark, "local_answer", return_value={"answer": "Offline", "sources": []}) as answer,
                  patch("builtins.print")):
                embeddings.return_value.embed_documents.return_value = vectors
                benchmark.context_measurements(args)
            embeddings.return_value.embed_documents.assert_called_once_with(texts)
            self.assertEqual(answer.call_count, 3 * len(texts))
            saved = benchmark.load_json(args.output / "context-controlled.json")
            self.assertEqual(tuple(saved), ("baseline", "top_k", "token_budget"))
            limits = [{"top_k": 4, "token_budget": 1024}, {"top_k": 2}, {"token_budget": 512}]
            for index, invocation in enumerate(answer.call_args_list):
                condition, question = divmod(index, len(texts))
                self.assertEqual(invocation.args, (texts[question], 4))
                self.assertEqual(invocation.kwargs, {"query_vector": vectors[question], **limits[condition]})

    def test_report_keeps_old_graph_measurements_separate_from_active_modes(self):
        self.assertEqual(tuple(MODES), ("standard", "multi-step", "local-graph"))
        run = {"results": [], "summary": summarize([]), "categories": {}}
        local = {**run, "results": [{
            "id": "Q05", "type": "multi-hop", "answer": "ClearID supplies Project Bridge.", "sources": [],
            "subgraph": {"nodes": [{"id": "vendor", "name": "ClearID"}, {"id": "project", "name": "Project Bridge"}],
                         "edges": [{"start": "vendor", "kind": "SUPPLIES", "end": "project"}]},
        }]}
        lines = []
        display_evaluation(lines, {"local-graph": local, "graph": run}, {})
        self.assertIn("#### Reviewed Graph RAG (historical)", lines)
        self.assertIn("#### Local Graph RAG", lines)
        self.assertTrue(any("ClearID → SUPPLIES → Project Bridge" in line for line in lines))

    def test_global_controls_reuse_map_and_reduce_only_if_their_inputs_match(self):
        source = {"source": "one.md", "chunk": 0, "reference": "one.md#0", "snippet": "ClearID supplies Atlas."}
        reports = [
            {"id": "one", "title": "Supplier", "summary": source["snippet"], "sources": [source]},
            {"id": "two", "title": "Equipment", "summary": "Other topics.", "sources": [source]},
        ]
        question = {"question": "Who supplies Atlas?", "id": "Q", "type": "local",
                    "expected_answer": "ClearID", "required_sources": ["one.md"]}
        rows, reference, variant, zero = {}, {}, {}, {}

        def map_report(text, batch):
            report = batch[0]
            positive = report["id"] == "one"
            return {report["id"]: global_graph.MapAnswer(answer="ClearID" if positive else "",
                                                        sources=["one.md#0"] if positive else [],
                                                        score=80 if positive else 0)}

        def reduce(text, context, sources, diagnostics, k):
            return {"answer": "ClearID", "sources": [source], "status": "complete", "global_retrieval": diagnostics}

        with (ThreadPoolExecutor(max_workers=2) as pool,
              patch.object(global_graph, "map_reports", side_effect=map_report) as mapper,
              patch.object(global_graph, "select_reports", return_value=reports[:1]) as selector,
              patch.object(global_graph, "reduce_answers", side_effect=reduce) as reducer):
            benchmark.part4_global_trial(question, reports, rows, reference, lambda: None, pool, 2)
            benchmark.part4_global_trial(question, reports, rows, variant, lambda: None, pool, 2,
                                         selector=True, replay=(reports, reference))
            benchmark.part4_global_trial(question, reports, rows, zero, lambda: None, pool, 2,
                                         include_zero=True, replay=(reports, reference))

        self.assertEqual(mapper.call_count, 2)
        self.assertEqual(selector.call_count, 1)
        self.assertEqual(reducer.call_count, 2)
        self.assertTrue(variant["replayed_reduce"])
        self.assertFalse(zero["replayed_reduce"])
        self.assertEqual(variant["map"]["calls"], 1)
        self.assertEqual(zero["result"]["global_retrieval"]["used_answers"], 2)
