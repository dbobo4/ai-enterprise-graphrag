import json
import os
import unittest
from math import log2
from pathlib import Path
from unittest.mock import Mock, call, patch

from fastapi.testclient import TestClient

from app import evaluation, main
from app.config import get_settings
from app.evaluation import run_evaluation

QUESTIONS_PATH = Path(__file__).resolve().parents[2] / "evaluation" / "questions.json"
QUESTIONS = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
SOURCE = {"source": "projects/atlas.md", "chunk": 0, "reference": "projects/atlas.md#0", "snippet": "Atlas project"}
ANSWER = {"answer": "Generated answer", "sources": [SOURCE], "top_k": 4}


class EvaluationTests(unittest.TestCase):
    def test_failure_logs_keep_exception_causes_locations_and_safe_reason_without_secrets(self):
        def failing_answer(*args):
            try:
                raise RuntimeError("Event loop is closed")
            except RuntimeError as cause:
                raise ConnectionError("sk-private-key private prompt") from cause
        with self.assertLogs("app.evaluation", level="ERROR") as logs:
            result = run_evaluation(QUESTIONS[1:2], failing_answer, system="multi-step")
        logged = " ".join(logs.output)
        for detail in ("multi-step Q02", "ConnectionError", "RuntimeError", "event_loop_closed", "test_evaluation.py", "failing_answer"):
            self.assertIn(detail, logged)
        self.assertNotIn("sk-private-key", logged + str(result))
        self.assertNotIn("private prompt", logged + str(result))
        self.assertIsNotNone(result["results"][0]["error"])
        self.assertIsNone(result["results"][0]["answer"])

    def test_coverage_counts_unique_expected_documents(self):
        question = dict(QUESTIONS[5])
        question["required_sources"] = ["projects/atlas.md", "people/roles.md"]
        response = {"answer": "Generated answer", "sources": [SOURCE, SOURCE, {"source": "unrelated.md"}]}
        result = run_evaluation([question], Mock(return_value=response))["results"][0]
        self.assertEqual(result["source_coverage"], 0.5)
        self.assertEqual(result["sources"], response["sources"])

    def test_no_matching_sources_gives_zero_coverage(self):
        for sources in ([], [{"source": "unrelated.md"}]):
            with self.subTest(sources=sources):
                response = {"answer": "Generated answer", "sources": sources}
                result = run_evaluation([QUESTIONS[0]], Mock(return_value=response))
                self.assertEqual(result["results"][0]["source_coverage"], 0.0)

    def test_summary_and_categories_use_successful_questions(self):
        questions = [dict(QUESTIONS[0]), dict(QUESTIONS[1]), dict(QUESTIONS[5]), dict(QUESTIONS[8])]
        questions[0]["required_sources"] = ["projects/atlas.md"]
        questions[1]["required_sources"] = ["policies/access.md"]
        questions[2]["required_sources"] = ["projects/atlas.md", "people/roles.md"]
        complete = {"answer": "Generated answer", "sources": [SOURCE, {"source": "people/roles.md"}]}
        answer = Mock(side_effect=[ANSWER, ANSWER, complete, RuntimeError("Unavailable")])
        with patch("app.evaluation.perf_counter", side_effect=[0, 1, 10, 13, 20, 25, 30, 37]):
            result = run_evaluation(questions, answer)
        summary = result["summary"]
        self.assertEqual((summary["successful"], summary["total"]), (3, 4))
        self.assertAlmostEqual(summary["average_source_coverage"], 2 / 3)
        self.assertEqual(summary["average_response_time_seconds"], 3)
        local = result["categories"]["local"]
        self.assertEqual((local["successful"], local["total"]), (2, 2))
        self.assertEqual(local["average_source_coverage"], 0.5)
        self.assertEqual(local["average_response_time_seconds"], 2)
        multi_hop = result["categories"]["multi-hop"]
        self.assertEqual((multi_hop["successful"], multi_hop["total"]), (1, 1))
        self.assertEqual(multi_hop["average_source_coverage"], 1)
        self.assertEqual(multi_hop["average_response_time_seconds"], 5)
        global_summary = result["categories"]["global"]
        self.assertEqual((global_summary["successful"], global_summary["total"]), (0, 1))
        self.assertIsNone(global_summary["average_source_coverage"])
        self.assertIsNone(global_summary["average_response_time_seconds"])
        self.assertEqual(result["results"][3]["response_time_seconds"], 7)

    def test_question_failure_preserves_results_and_is_not_retried(self):
        answer = Mock(side_effect=[ANSWER, RuntimeError("private error details"), ANSWER])
        result = run_evaluation(QUESTIONS[:3], answer)
        self.assertEqual(len(result["results"]), 3)
        self.assertEqual(result["results"][0]["answer"], ANSWER["answer"])
        self.assertIsNotNone(result["results"][1]["error"])
        self.assertIsNone(result["results"][1]["answer"])
        self.assertIsNone(result["results"][1]["source_coverage"])
        self.assertEqual(result["results"][2]["answer"], ANSWER["answer"])
        self.assertEqual(result["summary"]["successful"], 2)
        self.assertNotIn("private error details", str(result))
        expected_calls = []
        for question in QUESTIONS[:3]:
            expected_calls.append(call(question["question"], 4))
        self.assertEqual(answer.call_args_list, expected_calls)

    def test_empty_and_failed_runs_have_no_averages(self):
        for questions in ([], QUESTIONS[:2]):
            with self.subTest(count=len(questions)):
                answer = Mock(side_effect=RuntimeError("Unavailable"))
                result = run_evaluation(questions, answer)
                self.assertEqual(result["summary"]["total"], len(questions))
                self.assertEqual(result["summary"]["successful"], 0)
                self.assertIsNone(result["summary"]["average_source_coverage"])
                self.assertIsNone(result["summary"]["average_response_time_seconds"])

    def test_auto_rubric_uses_question_wording_and_keeps_an_unavailable_selected_route(self):
        reply = {**ANSWER, "status": "error", "routed_mode": "global-graph", "note": "Rebuild the community reports.",
                 "routing": {"calls": 1, "seconds": 0.1}}
        answer = Mock(return_value=reply)
        result = run_evaluation(QUESTIONS[8:9], answer, system="auto")
        row, = result["results"]
        self.assertEqual(row["acceptable_modes"], ["global-graph", "local-graph", "drift"])
        self.assertEqual(evaluation.acceptable_modes(QUESTIONS[8], allow_drift=False), ["global-graph", "local-graph"])
        self.assertEqual(row["routed_mode"], "global-graph")
        self.assertEqual(row["error"], "Rebuild the community reports.")
        self.assertEqual(result["summary"]["successful"], 0)
        answer.assert_called_once_with(QUESTIONS[8]["question"], 4)
        changed = {**QUESTIONS[8], "question": "Which office stays open late?"}
        self.assertNotIn("acceptable_modes", run_evaluation([changed], answer, system="auto")["results"][0])


class GoldenMetricsTests(unittest.TestCase):
    def test_hash_identifies_the_actual_ordered_golden_set(self):
        self.assertEqual(len(QUESTIONS), 18)
        self.assertEqual({name: sum(row["type"] == name for row in QUESTIONS) for name in ("local", "multi-hop", "global")},
                         {"local": 6, "multi-hop": 6, "global": 6})
        identity = evaluation.golden_set(QUESTIONS)
        self.assertEqual(len(identity["sha256"]), 64)
        self.assertEqual(identity, evaluation.golden_set([dict(reversed(list(row.items()))) for row in QUESTIONS]))
        revised = [{**QUESTIONS[0], "expected_answer": "changed"}, *QUESTIONS[1:]]
        self.assertNotEqual(identity, evaluation.golden_set(revised))
        self.assertTrue(all(evaluation.acceptable_modes(row) for row in QUESTIONS))

    def test_document_metrics_remove_duplicates_before_cutoff_and_distinguish_unknown_rank(self):
        ranks = ["unused", "unused", "first", "first", "irrelevant", "second", "third"]
        metrics = evaluation.document_metrics(ranks, ranks, ["first", "second", "third", "fourth"])
        self.assertEqual(metrics["source_recall"]["score"], 3 / 4)
        self.assertEqual(metrics["mrr"]["score"], 1 / 2)
        self.assertAlmostEqual(metrics["ndcg"]["score"], (1 / log2(3) + 1 / log2(5)) / sum(
            1 / log2(rank) for rank in [2, 3, 4, 5]
        ))
        self.assertIsNone(evaluation.document_metrics(ranks, None, ["first"])["mrr"]["score"])
        self.assertEqual(evaluation.document_metrics([], [], ["first"])["mrr"]["score"], 0)

    def test_only_citations_actually_written_and_in_the_returned_sources_are_marked(self):
        source_two = {**SOURCE, "reference": "x.md#1"}
        unmentioned = {**SOURCE, "reference": "y.md#2"}
        answer = "[source: x.md#1] belongs with [Source: projects/atlas.md#0]. [Source: x.md#1] [Source: invented.md#0]"
        self.assertEqual(evaluation.cited_references(answer, [SOURCE, source_two, unmentioned]),
                         ["x.md#1", "projects/atlas.md#0"])

    def test_cost_uses_reported_provider_cache_tokens_split_from_normal_input(self):
        usage = {"gpt-6-luna-openai": {"input_tokens": 1000, "output_tokens": 100,
                                      "input_token_details": {"cache_read": 250, "cache_creation": 100}}}
        self.assertAlmostEqual(evaluation.estimate_cost(usage, 1, "text-embedding-3-small", 1, 150),
                               (650 * .10 + 250 * .01 + 100 * .125 + 100 * .50 + 150 * .02) / 1_000_000)
        # A cache write premium can outweigh the read discount on the same tokens.
        writes = {"gpt-6-luna": {"input_tokens": 112714, "output_tokens": 7065,
                                "input_token_details": {"cache_read": 14894, "cache_creation": 74588}}}
        self.assertAlmostEqual(evaluation.estimate_cost(writes, 67), 0.01532814)
        self.assertIsNone(evaluation.estimate_cost({}, 1))
        self.assertIsNone(evaluation.estimate_cost(usage, 1, "text-embedding-3-small", 1))
        self.assertIsNone(evaluation.estimate_cost({"other": usage["gpt-6-luna-openai"]}, 1))

    def test_fallback_scores_actual_context_without_exporting_it_in_the_api_result(self):
        evidence = {}
        private_context = ["Actual full vector passage used by the fallback."]
        question = {**QUESTIONS[0], "required_sources": ["used.md"]}

        def responder(text, top_k):
            self.assertEqual(text, question["question"])
            self.assertEqual(top_k, 4)
            collector = evaluation.evaluation_evidence.get()
            collector.update(context=private_context, retrieved_sources=["used.md"], ranked_sources=["used.md"])
            return {**ANSWER, "fallback": "standard"}

        score = Mock()
        with patch.object(evaluation, "judge_question", score):
            result = evaluation.evaluate_question(question, responder, "local-graph", judge=True, evidence=evidence)
        self.assertIsNone(evaluation.evaluation_evidence.get())
        self.assertNotIn(private_context[0], str(result))
        self.assertEqual(result["source_coverage"], 1)
        self.assertEqual(result["retrieved_sources"], ["used.md"])
        self.assertEqual(result["metrics"]["mrr"]["score"], 1)
        self.assertEqual(result["fallback"], "standard")
        self.assertEqual(score.call_args.args[2]["context"], private_context)

    def test_actual_deepeval_cases_distinguish_reduce_from_original_global_evidence(self):
        reduce_context = ["Claim based on the selected Map answer."]
        original_context = ["Exact document quote."]
        result = {"answer": "Generated", "error": None, "metrics": {}}
        truth = Mock(score=.75, reason="Different claims")
        ge = Mock(score=.5, reason="missing")
        with (patch.dict(os.environ, {"DEEPEVAL_TELEMETRY_OPT_OUT": "1", "DEEPEVAL_AUTO_TRACE": "0",
                                      "CONFIDENT_TRACING_ENABLED": "NO"}),
              patch("deepeval.metrics.FaithfulnessMetric", return_value=truth),
              patch("deepeval.metrics.ContextualPrecisionMetric", return_value=truth),
              patch("deepeval.metrics.ContextualRecallMetric", return_value=truth),
              patch("deepeval.metrics.ContextualRelevancyMetric", return_value=truth),
              patch("deepeval.metrics.AnswerRelevancyMetric", return_value=truth),
              patch("deepeval.metrics.GEval", return_value=ge), patch.object(evaluation, "chat_model")):
            evaluation.judge_question(QUESTIONS[8], result, {"context": reduce_context, "original_context": original_context})
        self.assertEqual(truth.measure.call_args_list[0].args[0].retrieval_context, reduce_context)
        self.assertEqual(truth.measure.call_args_list[-1].args[0].retrieval_context, original_context)
        case = ge.measure.call_args.args[0]
        self.assertEqual(case.retrieval_context, original_context)
        self.assertEqual(case.expected_output, QUESTIONS[8]["expected_answer"])
        self.assertEqual(result["metrics"]["answer_correctness"], {"score": .5, "reason": "missing"})
        self.assertEqual(result["metrics"]["source_faithfulness"]["score"], .75)

    def test_missing_metric_is_absent_from_average_without_becoming_zero(self):
        answer = {"error": None, "source_coverage": 0, "response_time_seconds": 1, "calls": None}
        rows = [{**answer, "metrics": {"mrr": {"score": 0}}}, {**answer, "metrics": {"mrr": {"score": None, "error": "failed"}}}]
        summary = evaluation.summarize(rows)
        self.assertEqual(summary["metrics"]["mrr"], {"mean": 0, "measured": 1})
        self.assertEqual(summary["metrics"]["ndcg"], {"mean": None, "measured": 0})

    def test_partial_provider_usage_is_not_a_complete_cost(self):
        from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
        from langchain_core.messages import AIMessage

        model = FakeMessagesListChatModel(responses=[
            AIMessage(content="A", response_metadata={"model_name": "gpt-6-luna"},
                      usage_metadata={"input_tokens": 10, "output_tokens": 1, "total_tokens": 11}),
            AIMessage(content="B"),
        ])

        def responder(*_):
            model.invoke("first")
            model.invoke("second")
            return {**ANSWER, "calls": {"llm": 2, "vector_searches": 1, "graph_queries": 0}}

        result = evaluation.evaluate_question(QUESTIONS[0], responder, "standard", evidence={})
        self.assertNotIn("token_usage", result)
        self.assertIsNone(result["cost_usd"])


class EvaluationApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.enterContext(patch.object(evaluation, "corpus_status", return_value={"seed_ready": True}))
        self.enterContext(patch.object(evaluation, "seed_manifest",
                                       return_value={"documents": 34, "chunks": 158, "top_k": 4, "fingerprint": "offline"}))
        self.enterContext(patch.object(evaluation, "current_extraction_snapshot", return_value="graph-offline"))

    def test_post_returns_all_eighteen_results_and_metrics(self):
        with patch.object(main, "Path", return_value=QUESTIONS_PATH), patch.object(evaluation, "answer", return_value=ANSWER) as answer:
            response = self.client.post("/api/evaluate")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(len(result["results"]), 18)
        self.assertEqual(answer.call_count, 18)
        self.assertEqual((result["summary"]["successful"], result["summary"]["total"]), (18, 18))
        for category in ("local", "multi-hop", "global"):
            summary = result["categories"][category]
            self.assertEqual((summary["successful"], summary["total"]), (6, 6))
        for question, item, invocation in zip(QUESTIONS, result["results"], answer.call_args_list):
            for field in ("id", "type", "question", "expected_answer", "required_sources"):
                self.assertEqual(item[field], question[field])
            self.assertEqual(item["answer"], ANSWER["answer"])
            self.assertEqual(item["sources"], ANSWER["sources"])
            self.assertIsNone(item["error"])
            self.assertGreaterEqual(item["source_coverage"], 0)
            self.assertLessEqual(item["source_coverage"], 1)
            self.assertGreaterEqual(item["response_time_seconds"], 0)
            self.assertEqual(invocation, call(question["question"], 4, seed_only=True))

    def test_api_keeps_successes_when_one_question_fails(self):
        answers = [ANSWER, RuntimeError("private error details")] + [ANSWER] * 16
        with patch.object(main, "Path", return_value=QUESTIONS_PATH), patch.object(evaluation, "answer", side_effect=answers) as answer:
            response = self.client.post("/api/evaluate")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(len(result["results"]), 18)
        self.assertEqual(result["summary"]["successful"], 17)
        self.assertEqual(result["categories"]["local"]["successful"], 5)
        self.assertIsNotNone(result["results"][1]["error"])
        self.assertEqual(result["results"][-1]["answer"], ANSWER["answer"])
        self.assertEqual(answer.call_count, 18)
        self.assertNotIn("private error details", response.text)

    def test_stream_counts_successes_and_failed_questions_before_terminal_result(self):
        def run(questions, system, judge, completed, cancelled):
            self.assertFalse(cancelled())
            self.assertEqual((len(questions), system, judge), (2, "standard", True))
            completed({"error": None, "metrics": {}})
            completed({"error": None, "metrics": {"faithfulness": {"score": None, "error": "Provider error"}}})
            return {"system": system, "summary": {"total": 2}}

        with (TestClient(main.app) as client, patch.object(main, "questions", return_value=QUESTIONS[:2]),
              patch.object(main, "evaluate_corpus", side_effect=run)):
            response = client.post("/api/evaluate/stream", json={"system": "standard"})
        events = [json.loads(line.removeprefix("data: ")) for line in response.text.splitlines() if line.startswith("data: ")]
        self.assertEqual(events, [{"type": "start", "total": 2}, {"type": "progress", "failed": False},
                                  {"type": "progress", "failed": True},
                                  {"type": "done", "evaluation": {"system": "standard", "summary": {"total": 2}}}])
        self.assertFalse(main.evaluation_lock.locked())

    def test_stream_does_not_start_a_second_run(self):
        with main.evaluation_lock, TestClient(main.app) as client, patch.object(main, "questions", return_value=QUESTIONS):
            with patch.object(main, "evaluate_corpus") as run:
                response = client.post("/api/evaluate/stream", json={"system": "standard"})
                run.assert_not_called()
        self.assertIn("Another Evaluation is running.", response.text)
        self.assertNotIn('"type": "done"', response.text)

    def test_loading_questions_and_get_requests_do_not_run_evaluation(self):
        with patch.object(main, "Path", return_value=QUESTIONS_PATH), patch.object(evaluation, "answer") as answer:
            self.assertEqual(self.client.get("/api/questions").json(), QUESTIONS)
            self.assertEqual(self.client.get("/api/evaluation/golden-set").json(), evaluation.golden_set(QUESTIONS))
            self.assertEqual(self.client.get("/api/health").status_code, 200)
            self.assertEqual(self.client.get("/api/evaluate").status_code, 405)
            answer.assert_not_called()

    def test_enhanced_api_sends_only_result_metrics_and_tries_golden_scope(self):
        def respond(text, k, seed_only, candidate_k):
            self.assertTrue(seed_only)
            self.assertEqual((text, k, candidate_k), (QUESTIONS[0]["question"], 4, 12))
            evaluation.evaluation_evidence.get().update(
                context=["private retrieved evidence"], retrieved_sources=[SOURCE["source"]], ranked_sources=[SOURCE["source"]]
            )
            return ANSWER

        with (patch.object(main, "load_questions", return_value=QUESTIONS[:1]),
              patch.object(evaluation, "answer", side_effect=respond),
              patch.object(evaluation, "judge_question") as judge,
              patch.dict(os.environ, {"LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": ""})):
            response = self.client.post("/api/evaluate", json={"system": "standard"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("private retrieved evidence", response.text)
        result = response.json()
        self.assertEqual(result["observability"], "disabled")
        self.assertEqual(result["golden_set"], evaluation.golden_set(QUESTIONS[:1]))
        self.assertIn("mrr", result["results"][0]["metrics"])
        self.assertIn("answer_correctness", result["summary"]["metrics"])
        judge.assert_called_once()

    def test_legacy_evaluation_modes_are_rejected_without_retrieval(self):
        with patch.object(main, "evaluate_corpus") as run:
            for system in ("graph", "vector"):
                response = self.client.post("/api/evaluate", json={"system": system})
                self.assertEqual(response.status_code, 422)
            self.assertEqual(self.client.get("/api/graph").status_code, 404)
            run.assert_not_called()

    def test_unavailable_question_file_returns_503_without_rag_calls(self):
        with patch.object(main, "load_questions", side_effect=FileNotFoundError), patch.object(evaluation, "answer") as answer:
            response = self.client.post("/api/evaluate")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "Test questions are unavailable."})
        answer.assert_not_called()

    def test_request_evaluates_loaded_questions_in_the_selected_mode(self):
        response_data = {**ANSWER, "fallback": "standard", "calls": {"llm": 2, "vector_searches": 9, "graph_queries": 3}}
        with (patch.object(main, "load_questions", return_value=QUESTIONS[:1]),
              patch.object(evaluation, "local_status", return_value={"ready": True}),
              patch.object(evaluation, "with_local_fallback", return_value=response_data) as answer):
            response = self.client.post("/api/evaluate", json={"system": "local-graph", "judge": False})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["id"], QUESTIONS[0]["id"])
        self.assertEqual(response.json()["system"], "local-graph")
        self.assertEqual(response.json()["results"][0]["fallback"], "standard")
        self.assertEqual(response.json()["summary"]["calls"], response_data["calls"])
        self.assertNotIn("subgraph", response.json()["results"][0])
        answer.assert_called_once_with(QUESTIONS[0]["question"], 4)

    def test_global_evaluation_requires_seed_reports_and_rejects_a_moving_graph(self):
        with (patch.object(main, "load_questions", return_value=QUESTIONS[:1]),
              patch.object(evaluation, "read_community_reports",
                           side_effect=[evaluation.CommunityIndexUnavailable("Refresh community reports."), [{"id": "one"}]]) as reports,
              patch.object(evaluation, "current_extraction_snapshot", side_effect=["first", "second"]),
              patch.object(evaluation, "global_answer", return_value=ANSWER) as answer):
            self.assertEqual(self.client.post("/api/evaluate", json={"system": "global-graph", "judge": False}).status_code, 409)
            answer.assert_not_called()
            response = self.client.post("/api/evaluate", json={"system": "global-graph", "judge": False})
        self.assertEqual(response.status_code, 409)
        self.assertIn("knowledge graph changed", response.json()["detail"])
        self.assertEqual(reports.call_args_list, [call(None, seed_only=True), call(None, seed_only=True)])
        answer.assert_called_once_with(QUESTIONS[0]["question"], 4)

    def test_startup_validates_configuration_without_connecting(self):
        self.addCleanup(get_settings.cache_clear)
        for key, model, expected in (("", "text-embedding-3-small", "OPENAI_API_KEY"),
                                      ("offline-test-key", "invalid-private-value", "OPENAI_EMBEDDING_MODEL")):
            with self.subTest(expected=expected), patch.dict(os.environ, {"OPENAI_API_KEY": key, "OPENAI_EMBEDDING_MODEL": model}):
                get_settings.cache_clear()
                with self.assertRaisesRegex(RuntimeError, expected) as error:
                    with TestClient(main.app):
                        self.fail("Invalid configuration started the API")
                self.assertNotIn("invalid-private-value", str(error.exception))
        with patch.dict(os.environ, {"OPENAI_API_KEY": "offline-test-key", "OPENAI_EMBEDDING_MODEL": "text-embedding-3-small"}):
            get_settings.cache_clear()
            with TestClient(main.app) as api:
                self.assertEqual(api.get("/api/health").status_code, 200)


class LangfuseTests(unittest.TestCase):
    def setUp(self):
        from app import observability

        self.tracing = observability
        self.questions = QUESTIONS[:2]
        self.identity = {"corpus": {"fingerprint": observability.HELIOWORKS_FINGERPRINT},
                         "golden_set": {"version": "fixture"}}
        self.cloud_keys = {"LANGFUSE_PUBLIC_KEY": "fixture-public", "LANGFUSE_SECRET_KEY": "fixture-secret",
                           "LANGFUSE_BASE_URL": "https://jp.cloud.langfuse.com", "LANGFUSE_TRACING_ENABLED": "true"}

    def result(self, question):
        return {**question, **ANSWER, "status": "complete", "error": None, "source_coverage": 1.0,
                "response_time_seconds": 0.1, "calls": None, "metrics": {"source_recall": {"score": 1.0}}}

    def test_missing_keys_keep_evaluation_local(self):
        task = Mock(side_effect=self.result)
        with patch.dict(os.environ, {"LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": ""}), patch.object(
            self.tracing, "_cloud_experiment"
        ) as export:
            rows, status = self.tracing.run_experiment(self.identity, self.questions, task, "standard", workers=2)
        self.assertEqual(status, "disabled")
        self.assertEqual([row["id"] for row in rows], [q["id"] for q in self.questions])
        self.assertEqual(task.call_count, 2)
        export.assert_not_called()
        self.assertEqual(self.tracing.langchain_config("Chat", seed_only=False), {})

    def test_changed_corpus_and_noncanonical_question_never_reach_cloud(self):
        from app import rag

        with patch.dict(os.environ, self.cloud_keys), patch.object(rag, "seed_manifest", return_value=self.identity["corpus"]), patch.object(
            self.tracing, "_cloud_experiment"
        ) as export:
            custom = [dict(self.questions[0], question="An arbitrary private Chat question")]
            _, status = self.tracing.run_experiment(self.identity, custom, self.result, "standard")
            self.assertEqual(status, "seed-scope-required")
            _, status = self.tracing.run_experiment({"corpus": {"fingerprint": "another-corpus"}}, self.questions,
                                                    self.result, "standard")
            self.assertEqual(status, "seed-scope-required")
        export.assert_not_called()

    def test_cloud_failure_keeps_completed_local_result_and_never_reruns_it(self):
        task = Mock(side_effect=self.result)

        def disconnected(identity, questions, evaluate, mode, replay, completed, *_):
            completed[questions[0]["id"]] = evaluate(questions[0])
            raise ConnectionError("Do not echo this transport detail")

        with patch.dict(os.environ, self.cloud_keys), patch.object(
            self.tracing, "_official_dataset", return_value={SOURCE["source"]}
        ), patch.object(self.tracing, "_cloud_experiment", side_effect=disconnected), self.assertLogs("app.observability"):
            rows, status = self.tracing.run_experiment(self.identity, self.questions, task, "standard")
        self.assertEqual(status, "failed")
        self.assertEqual(len(rows), 2)
        self.assertEqual(task.call_args_list, [call(q) for q in self.questions])

    def test_sdk_experiment_keeps_phase_spans_with_their_questions_and_marks_replay(self):
        from anyio import from_thread
        from langchain_core.language_models.fake_chat_models import FakeListChatModel
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

        try:
            from langfuse import Langfuse
        except ImportError:
            self.skipTest("Langfuse SDK is unavailable in this environment")
        from types import SimpleNamespace

        exporter = InMemorySpanExporter()
        client = Langfuse(public_key=self.cloud_keys["LANGFUSE_PUBLIC_KEY"],
                          secret_key=self.cloud_keys["LANGFUSE_SECRET_KEY"], tracing_enabled=True,
                          tracer_provider=TracerProvider(), span_exporter=exporter)
        synthetic_projects = SimpleNamespace(data=[SimpleNamespace(id="fixture")])
        calls = []

        def evaluate(question):
            if self.tracing.langchain_config("Answer generation", seed_only=True):
                with self.tracing.evaluation_span("Vector retrieval", seed_only=True):
                    config = self.tracing.langchain_config("Answer generation", seed_only=True)
                    result = FakeListChatModel(responses=["a", "b"]).batch(["one", "two"], config=config)
                    self.assertEqual(len(result), 2)
                self.assertEqual(self.tracing.langchain_config("Normal Chat", seed_only=False), {})
                with self.tracing.evaluation_span("User upload", seed_only=False) as span:
                    self.assertIsNone(span)
                # The worker must also support the existing async Evaluation bridge.
                async def test_thread():
                    return self.tracing.langchain_config("Phase", seed_only=True)

                self.assertTrue(from_thread.run(test_thread))
            calls.append(question["id"])
            return self.result(question)

        try:
            with patch.dict(os.environ, self.cloud_keys), patch("langfuse.Langfuse", return_value=client), patch.object(
                client.api.projects, "get", return_value=synthetic_projects
            ), patch.object(client, "create_score") as score, patch.object(
                self.tracing, "_official_dataset", return_value={SOURCE["source"]}
            ):
                rows, live_status = self.tracing.run_experiment(self.identity, self.questions, evaluate, "standard")
                live = exporter.get_finished_spans()
                exporter.clear()
                _, replay_status = self.tracing.run_experiment(self.identity, self.questions, evaluate, "standard", replay=True)
                replay = exporter.get_finished_spans()
                exporter.clear()
                private = dict(self.result(self.questions[0]), answer="private upload text",
                               sources=[dict(SOURCE, source="uploads/private.md")])
                rows, rejected_status = self.tracing.run_experiment(
                    self.identity, self.questions[:1], lambda _: private, "standard", replay=True
                )
                rejected = exporter.get_finished_spans()
        finally:
            client.shutdown()

        self.assertEqual(live_status, "pending-confirmation")
        self.assertEqual(replay_status, "pending-confirmation")
        self.assertEqual(rejected_status, "failed")
        self.assertEqual(rows, [private])
        self.assertTrue(all("private upload text" not in repr(span.attributes) for span in rejected))
        self.assertEqual(calls, [q["id"] for q in self.questions] * 2)
        roots = {span.context.trace_id for span in live if span.name == "experiment-item-run"}
        self.assertEqual(len(roots), 2)
        for trace_id in roots:
            names = [span.name for span in live if span.context.trace_id == trace_id]
            self.assertIn("Vector retrieval", names)
            self.assertEqual(names.count("Answer generation"), 2)
        self.assertFalse(any(span.name in ("Vector retrieval", "Answer generation", "User upload") for span in replay))
        replay_roots = [span for span in replay if span.name == "experiment-item-run"]
        self.assertEqual(len(replay_roots), 2)
        for span in replay_roots:
            self.assertEqual(json.loads(span.attributes["langfuse.observation.metadata.measurement"]), "replayed")
        self.assertTrue(any(event.kwargs["name"] == "source_recall" for event in score.call_args_list))
        self.assertEqual(self.tracing.langchain_config("Outside Evaluation", seed_only=True), {})


if __name__ == "__main__":
    unittest.main()
