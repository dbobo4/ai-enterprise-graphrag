import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from fastapi.testclient import TestClient
from langchain_core.callbacks import get_usage_metadata_callback
from langchain_openai import ChatOpenAI
from pydantic import ValidationError

from app import chat, global_graph, graph_store, main
from app.contracts import evaluation_evidence
from app.rag import MISSING_EVIDENCE, VectorIndexUnavailable


def source(name):
    return {"source": name, "chunk": 0, "reference": f"{name}#0", "snippet": "Original text."}


FINANCE = source("finance.md")
RISK = source("risk.md")
REPORTS = [
    {"id": "a", "title": "Finance", "summary": "Finance tracks budgets.", "sources": [FINANCE]},
    {"id": "b", "title": "Risk", "summary": "Risk tracks exceptions.", "sources": [RISK]},
    {"id": "c", "title": "Other", "summary": "Lunch menus.", "sources": [FINANCE]},
]
QUESTION = "Which topics recur across the company?"


class GlobalSearchTests(unittest.TestCase):
    def test_seed_evidence_is_the_exact_reduce_input_and_uses_only_admitted_map_citations(self):
        state = {}
        token = evaluation_evidence.set(state)
        self.addCleanup(evaluation_evidence.reset, token)
        partial = {
            "a": global_graph.MapAnswer(answer="Budget tracking", score=80, sources=[FINANCE["reference"]]),
            "b": global_graph.MapAnswer(answer="Exception tracking", score=40, sources=[RISK["reference"]]),
            "c": global_graph.MapAnswer(answer="Unverified", score=99, sources=[RISK["reference"]]),
        }
        with patch.object(global_graph, "count_tokens", side_effect=len):
            global_graph.select_answers(REPORTS, partial)
            self.assertEqual(state, {})
            context, sources, _ = global_graph.select_answers(REPORTS, partial, token_budget=75, seed_only=True)
        self.assertEqual(context, "".join(state["context"]))
        self.assertEqual(list(sources), [FINANCE["reference"]])
        self.assertEqual(state["admitted_report_refs"], {"a": [FINANCE["reference"]]})
        self.assertEqual(state["retrieved_sources"], ["finance.md", "risk.md"])
        self.assertIsNone(state["ranked_sources"])

    def test_map_schema_limits_and_usage(self):
        for score in (-1, 101, True, "42"):
            with self.subTest(score=score), self.assertRaises(ValidationError):
                global_graph.MapAnswer(answer="", score=score, sources=[])
        with patch.object(global_graph, "chat_model") as create:
            model = create.return_value.with_structured_output
            model.return_value.batch.return_value = [
                global_graph.MapAnswer(answer="Budget tracking", score=50, sources=[FINANCE["reference"]]),
                global_graph.MapAnswer(answer="Exception tracking", score=50, sources=[RISK["reference"]]),
            ]
            partial = global_graph.map_reports(QUESTION, REPORTS[:2])
        model.assert_called_once_with(global_graph.MapAnswer, strict=True)
        self.assertEqual(list(partial), ["a", "b"])
        self.assertEqual(len(model.return_value.batch.call_args.args[0]), 2)
        batch = model.return_value.batch.call_args
        self.assertEqual(batch.kwargs["config"], {"max_concurrency": 6})
        self.assertIn(FINANCE["reference"], batch.args[0][0][1][1])
        self.assertNotIn(RISK["reference"], batch.args[0][0][1][1])

    def test_batched_provider_requests_keep_per_report_schema_order_and_accumulate_usage(self):
        def complete(request):
            payload = json.loads(request.content)
            self.assertTrue(payload["response_format"]["json_schema"]["strict"])
            content = payload["messages"][1]["content"]
            reference, text = (FINANCE["reference"], "Finance") if "Report: Finance" in content else (RISK["reference"], "Risk")
            return httpx.Response(200, json={
                "id": "offline", "object": "chat.completion", "created": 1, "model": "gpt-6-luna",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps({"score": 50, "answer": text, "sources": [reference]}),
                }}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
            })

        with httpx.Client(transport=httpx.MockTransport(complete)) as http:
            model = ChatOpenAI(model="gpt-6-luna", api_key="offline-test-key", base_url="https://offline.invalid/v1",
                               max_retries=0, use_responses_api=False, http_client=http)
            with patch.object(global_graph, "chat_model", return_value=model), get_usage_metadata_callback() as usage:
                mapped = global_graph.map_reports(QUESTION, REPORTS[:2])
        self.assertEqual([(key, answer.answer) for key, answer in mapped.items()], [("a", "Finance"), ("b", "Risk")])
        self.assertEqual(sum(model["total_tokens"] for model in usage.usage_metadata.values()), 30)

    def test_ranking_budget_and_zero_control_on_same_map_outputs(self):
        partial = {
            "b": global_graph.MapAnswer(answer="Risk", score=50, sources=[RISK["reference"]]),
            "c": global_graph.MapAnswer(answer="", score=0, sources=[]),
            "a": global_graph.MapAnswer(answer="Finance", score=50, sources=[FINANCE["reference"]]),
        }
        with patch.object(global_graph, "count_tokens", side_effect=len):
            baseline, refs, metrics = global_graph.select_answers(REPORTS, partial)
            control, _, control_metrics = global_graph.select_answers(REPORTS, partial, include_zero=True)
            limited, _, limited_metrics = global_graph.select_answers(REPORTS, partial, include_zero=True,
                                                                      token_budget=len(baseline))
        self.assertLess(baseline.index("Finance"), baseline.index("Risk"))
        self.assertEqual(refs, {FINANCE["reference"]: FINANCE, RISK["reference"]: RISK})
        self.assertNotIn("Usefulness: 0", baseline)
        self.assertIn("Usefulness: 0", control)
        self.assertEqual(limited, baseline)
        self.assertEqual((metrics["used_answers"], control_metrics["used_answers"], limited_metrics["used_answers"]), (2, 3, 2))

    def test_reduce_returns_only_final_used_sources_and_refuses_invented_citations(self):
        partial = {
            "a": global_graph.MapAnswer(answer="Budget", score=90, sources=[FINANCE["reference"]]),
            "b": global_graph.MapAnswer(answer="Risk", score=50, sources=[RISK["reference"]]),
            "c": global_graph.MapAnswer(answer="Unsupported Map text", score=100, sources=[RISK["reference"]]),
        }
        with patch.object(global_graph, "chat_model") as create, patch.object(global_graph, "count_tokens", side_effect=len):
            model = create.return_value.with_structured_output
            model.return_value.invoke.side_effect = [
                global_graph.CitedAnswer(answer="Budget tracking", sources=[FINANCE["reference"], FINANCE["reference"]]),
                global_graph.CitedAnswer(answer="Invented", sources=["unavailable.md#2"]),
                global_graph.CitedAnswer(answer="Budget tracking [ SOURCE : unavailable.md#2]", sources=[FINANCE["reference"]]),
            ]
            selected = global_graph.select_answers(REPORTS, partial)
            accepted = global_graph.reduce_answers(QUESTION, *selected)
            rejected = global_graph.reduce_answers(QUESTION, *selected)
            inline = global_graph.reduce_answers(QUESTION, *selected)
        self.assertEqual(accepted["answer"], f'Budget tracking\n\n[Source: {FINANCE["reference"]}]')
        self.assertEqual(accepted["sources"], [FINANCE])
        self.assertEqual(accepted["global_retrieval"]["positive_answers"], 2)
        self.assertEqual(accepted["global_retrieval"]["used_answers"], 2)
        self.assertNotIn("Unsupported Map text", model.return_value.invoke.call_args.args[0][1][1])
        self.assertEqual(rejected["answer"], MISSING_EVIDENCE)
        self.assertEqual(rejected["sources"], [])
        self.assertEqual(inline["status"], "insufficient")
        self.assertEqual(model.return_value.invoke.call_count, 3)
        self.assertEqual(accepted["calls"]["llm"], 1)

    def test_no_usable_map_content_does_not_invoke_reduce(self):
        partial = {"a": global_graph.MapAnswer(answer="Uncited", score=100, sources=[])}
        with patch.object(global_graph, "chat_model") as create:
            selected = global_graph.select_answers(REPORTS, partial)
            result = global_graph.reduce_answers(QUESTION, *selected)
        create.assert_not_called()
        self.assertEqual(result["status"], "insufficient")
        self.assertEqual(result["sources"], [])
        self.assertEqual(result["calls"]["llm"], 0)

    def test_hierarchical_selection_keeps_terminal_and_parent_only_sources(self):
        def report(identity, parent, *references):
            return {"id": identity, "parent": parent, "title": identity, "summary": identity,
                    "sources": [{"reference": reference} for reference in references]}

        reports = [
            report("a", None, "a1", "bridge"), report("b", None, "b1"), report("c", None, "c1"),
            report("a1", "a", "a1"), report("b1", "b", "b1"), report("c1", "c", "c1"),
        ]
        batches = []

        def select(question, candidates, seed_only):
            self.assertEqual(question, "Benefits and finance?")
            self.assertTrue(seed_only)
            batches.append([item["id"] for item in candidates])
            return [item for item in candidates if not item["id"].startswith("c")]

        with patch.object(global_graph, "select_reports", side_effect=select):
            selected, calls, considered = global_graph.hierarchical_reports("Benefits and finance?", reports, True)
        self.assertEqual(batches, [["a", "b", "c"], ["a1", "b1"]])
        self.assertEqual([item["id"] for item in selected], ["a", "a1", "b1"])
        self.assertEqual((calls, considered), (2, 5))

    def test_dynamic_selection_uses_existing_ids_and_stable_report_order(self):
        with patch.object(global_graph, "chat_model") as create:
            model = create.return_value.with_structured_output
            model.return_value.invoke.side_effect = [
                global_graph.ReportSelection(ids=["R2", "R1", "R2"]), global_graph.ReportSelection(ids=["missing"]),
            ]
            self.assertEqual(global_graph.select_reports(QUESTION, REPORTS), REPORTS[:2])
            self.assertIn("R2 | Risk\nRisk tracks exceptions.", model.return_value.invoke.call_args.args[0][1][1])
            with self.assertRaisesRegex(ValueError, "unknown report ID"):
                global_graph.select_reports(QUESTION, REPORTS)
        self.assertEqual(model.return_value.invoke.call_count, 2)


class RoutingTests(unittest.TestCase):
    def test_structured_provider_route_uses_only_question_and_reports_exact_usage(self):
        def complete(request):
            payload = json.loads(request.content)
            self.assertEqual(payload["messages"][1], {"content": QUESTION, "role": "user"})
            schema = payload["response_format"]["json_schema"]
            self.assertTrue(schema["strict"])
            self.assertEqual(schema["schema"]["properties"]["route"]["enum"], ["standard", "local", "global", "drift"])
            return httpx.Response(200, json={
                "id": "offline", "object": "chat.completion", "created": 1, "model": "gpt-6-luna",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": '{"route":"global"}',
                }}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
            })

        with httpx.Client(transport=httpx.MockTransport(complete)) as http:
            model = ChatOpenAI(model="gpt-6-luna", api_key="offline-test-key", base_url="https://offline.invalid/v1",
                               max_retries=0, use_responses_api=False, http_client=http)
            with patch.object(chat, "chat_model", return_value=model):
                mode, metrics = chat.route(QUESTION)
        self.assertEqual(mode, "global-graph")
        self.assertGreater(metrics["seconds"], 0)
        self.assertEqual(metrics["usage"], {"input_tokens": 12, "output_tokens": 3, "total_tokens": 15})

    def test_auto_dispatches_same_seed_engines_for_all_four_modes(self):
        for mode in ("standard", "local-graph", "global-graph", "drift"):
            original = {"answer": "Answer", "sources": [FINANCE], "status": "complete", "top_k": 4,
                        "calls": {"llm": 3, "graph_queries": 1, "vector_searches": 1}}
            with (self.subTest(mode=mode), patch.object(chat, "route", return_value=(mode, {"seconds": 0.2, "calls": 1})),
                  patch.object(chat, "standard_answer", return_value=original) as standard,
                  patch.object(chat, "with_local_fallback", return_value=original) as local,
                  patch.object(global_graph, "global_answer", return_value=original) as global_,
                  patch.object(chat.drift, "drift_answer", return_value=original) as drift):
                result = chat.auto_answer(QUESTION, 4)
                selected = {"standard": standard, "local-graph": local, "global-graph": global_, "drift": drift}[mode]
                args = {"seed_only": True} if mode in ("standard", "global-graph") else {}
                selected.assert_called_once_with(QUESTION, 4, **args)
                self.assertEqual(sum(mock.call_count for mock in (standard, local, global_, drift)), 1)
            self.assertEqual(result["calls"]["llm"], 4)
            self.assertEqual(original["calls"]["llm"], 3)
            self.assertEqual(result["routed_mode"], mode)
            self.assertEqual(result["routing"]["calls"], 1)

    def test_unavailable_standard_keeps_route_and_sanitizes_cause(self):
        with (patch.object(chat, "route", return_value=("standard", {"seconds": 0.2, "calls": 1})),
              patch.object(chat, "standard_answer", side_effect=VectorIndexUnavailable("internal details"))):
            answer = chat.auto_answer(QUESTION, 4)
        self.assertEqual(answer["routed_mode"], "standard")
        self.assertEqual(answer["status"], "error")
        self.assertNotIn("internal details", answer["note"])
        self.assertEqual(answer["calls"]["llm"], 1)

    def test_failed_search_keeps_completed_routing_in_evaluation(self):
        with (patch.object(chat, "route", return_value=("global-graph", {"seconds": 0.2, "calls": 1})),
              patch.object(global_graph, "global_answer", side_effect=RuntimeError("private")),
              self.assertLogs("app.chat", level="WARNING")):
            answer = chat.auto_answer(QUESTION, 4)
        self.assertEqual(answer["routed_mode"], "global-graph")
        self.assertEqual(answer["status"], "error")
        self.assertEqual(answer["calls"]["llm"], answer["routing"]["calls"])
        self.assertIn("routing only", answer["note"])
        self.assertNotIn("private", answer["note"])


class GlobalStreamingTests(unittest.IsolatedAsyncioTestCase):
    async def test_global_and_auto_stream_same_answer_and_actual_citations(self):
        diagnostics = {"reports_available": 3, "reports_selected": 3, "positive_answers": 2,
                       "used_answers": 2, "context_tokens": 42}
        result = {"answer": "Grounded final answer", "sources": [FINANCE], "global_retrieval": diagnostics}
        with (patch.object(chat, "route", return_value=("global-graph", {"seconds": 0.1, "calls": 1})) as router,
              patch.object(global_graph, "global_answer", return_value=result) as search):
            for mode in ("global-graph", "auto"):
                events = [event async for event in chat.stream_answer(QUESTION, 4, mode)]
                self.assertEqual([event["type"] for event in events], ["sources", "token", "done"])
                self.assertEqual(events[0]["sources"], [FINANCE])
                self.assertEqual(events[0]["global_retrieval"], diagnostics)
                self.assertEqual(events[0].get("routed_mode"), "global-graph" if mode == "auto" else None)
                self.assertEqual(events[1]["text"], result["answer"])
        router.assert_called_once_with(QUESTION)
        self.assertEqual(search.call_count, 2)
        self.assertEqual(search.call_args.kwargs, {"seed_only": False})

    async def test_invalid_router_and_unavailable_selected_index_do_not_fall_back(self):
        invalid = Mock()
        invalid.with_structured_output.return_value.invoke.return_value = {
            "parsed": {"route": "unsupported"}, "raw": SimpleNamespace(usage_metadata=None),
        }
        with (patch.object(chat, "chat_model", return_value=invalid),
              patch.object(chat, "search_chunks") as fallback):
            events = [event async for event in chat.stream_answer(QUESTION, 4, "auto")]
            self.assertEqual([event["type"] for event in events], ["error"])
            fallback.assert_not_called()
        with (patch.object(chat, "route", return_value=("global-graph", {"seconds": 0.1, "calls": 1})),
              patch.object(global_graph, "global_answer", side_effect=graph_store.CommunityIndexUnavailable("private")),
              patch.object(chat, "search_chunks") as fallback):
            events = [event async for event in chat.stream_answer(QUESTION, 4, "auto")]
            self.assertEqual([event["type"] for event in events], ["sources", "error"])
            self.assertEqual(events[0]["routed_mode"], "global-graph")
            self.assertNotIn("private", events[1]["message"])
            fallback.assert_not_called()


class GlobalApiTests(unittest.TestCase):
    def test_global_and_auto_api_accept_modes_and_return_verified_sources(self):
        mapping = global_graph.MapAnswer(answer="Budget tracking", score=90, sources=[FINANCE["reference"]])
        reduced = global_graph.CitedAnswer(answer="Finance tracks budgets.", sources=[FINANCE["reference"]])
        router = {"parsed": {"route": "global"}, "raw": SimpleNamespace(usage_metadata=None)}
        with (TestClient(main.app) as client,
              patch.object(graph_store, "read_community_reports", return_value=REPORTS[:1]) as read,
              patch.object(chat, "chat_model") as route_model, patch.object(global_graph, "chat_model") as model,
              patch.object(global_graph, "count_tokens", side_effect=len)):
            route_model.return_value.with_structured_output.return_value.invoke.return_value = router
            model.return_value.with_structured_output.return_value.batch.side_effect = [[mapping], [mapping]]
            selected = global_graph.ReportSelection(ids=["R1"])
            model.return_value.with_structured_output.return_value.invoke.side_effect = [selected, reduced, selected, reduced]
            for mode in ("global-graph", "auto"):
                response = client.post("/api/chat/stream", json={"question": QUESTION, "mode": mode})
                self.assertEqual(response.status_code, 200)
                events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
                self.assertEqual([event["type"] for event in events], ["sources", "token", "done"])
                self.assertEqual(events[0]["sources"], [FINANCE])
                self.assertEqual(events[0]["global_retrieval"]["selection"], "dynamic")
                self.assertEqual(events[0]["global_retrieval"]["selection_calls"], 1)
                if mode == "auto":
                    self.assertEqual(events[0]["routed_mode"], "global-graph")
                self.assertIn(FINANCE["reference"], events[1]["text"])
            self.assertEqual(read.call_count, 2)
            self.assertEqual(client.post("/api/chat/stream",
                                         json={"question": QUESTION, "mode": "global-graph", "filename": "notes.md"}).status_code, 422)
