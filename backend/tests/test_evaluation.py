import json
import os
import unittest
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
        self.assertEqual(row["acceptable_modes"], ["global-graph"])
        self.assertEqual(row["routed_mode"], "global-graph")
        self.assertEqual(row["error"], "Rebuild the community reports.")
        self.assertEqual(result["summary"]["successful"], 0)
        answer.assert_called_once_with(QUESTIONS[8]["question"], 4)
        changed = {**QUESTIONS[8], "question": "Which office stays open late?"}
        self.assertNotIn("acceptable_modes", run_evaluation([changed], answer, system="auto")["results"][0])


class EvaluationApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.enterContext(patch.object(evaluation, "corpus_status", return_value={"seed_ready": True}))
        self.enterContext(patch.object(evaluation, "seed_manifest",
                                       return_value={"documents": 34, "chunks": 158, "top_k": 4, "fingerprint": "offline"}))
        self.enterContext(patch.object(evaluation, "current_extraction_snapshot", return_value="graph-offline"))

    def test_post_returns_all_twelve_results_and_metrics(self):
        with patch.object(main, "Path", return_value=QUESTIONS_PATH), patch.object(evaluation, "answer", return_value=ANSWER) as answer:
            response = self.client.post("/api/evaluate")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(len(result["results"]), 12)
        self.assertEqual(answer.call_count, 12)
        self.assertEqual((result["summary"]["successful"], result["summary"]["total"]), (12, 12))
        for category in ("local", "multi-hop", "global"):
            summary = result["categories"][category]
            self.assertEqual((summary["successful"], summary["total"]), (4, 4))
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
        answers = [ANSWER, RuntimeError("private error details")] + [ANSWER] * 10
        with patch.object(main, "Path", return_value=QUESTIONS_PATH), patch.object(evaluation, "answer", side_effect=answers) as answer:
            response = self.client.post("/api/evaluate")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(len(result["results"]), 12)
        self.assertEqual(result["summary"]["successful"], 11)
        self.assertEqual(result["categories"]["local"]["successful"], 3)
        self.assertIsNotNone(result["results"][1]["error"])
        self.assertEqual(result["results"][-1]["answer"], ANSWER["answer"])
        self.assertEqual(answer.call_count, 12)
        self.assertNotIn("private error details", response.text)

    def test_loading_questions_and_get_requests_do_not_run_evaluation(self):
        with patch.object(main, "Path", return_value=QUESTIONS_PATH), patch.object(evaluation, "answer") as answer:
            self.assertEqual(self.client.get("/api/questions").json(), QUESTIONS)
            self.assertEqual(self.client.get("/api/health").status_code, 200)
            self.assertEqual(self.client.get("/api/evaluate").status_code, 405)
            answer.assert_not_called()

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
            response = self.client.post("/api/evaluate", json={"system": "local-graph"})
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
            self.assertEqual(self.client.post("/api/evaluate", json={"system": "global-graph"}).status_code, 409)
            answer.assert_not_called()
            response = self.client.post("/api/evaluate", json={"system": "global-graph"})
        self.assertEqual(response.status_code, 409)
        self.assertIn("knowledge graph changed", response.json()["detail"])
        self.assertEqual(reports.call_args_list, [call(seed_only=True), call(seed_only=True)])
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


if __name__ == "__main__":
    unittest.main()
