import asyncio
import json
import unittest
import unicodedata
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, Mock, call, patch

import httpx
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.exceptions import OutputParserException
from langchain_core.runnables import RunnableLambda
from langchain_openai import ChatOpenAI
from pydantic import ValidationError
from qdrant_client import QdrantClient, models

from app import chat, main, rag, evaluation, local_graph
from app.contracts import evaluation_evidence

VENDOR = Document(page_content="ClearID provides verification services for Project Bridge.", metadata={"source": "vendors/clearid.md", "chunk": 0})
PROJECT = Document(page_content="Project Bridge is led by Tamás Fekete.", metadata={"source": "projects/bridge.md", "chunk": 0})
PLAN = {"steps": [{"question": "Which project uses ClearID?", "uses_previous": False}, {"question": "Who leads {previous_answer}?", "uses_previous": True}]}
PROJECT_FACT = {"value": "Project Bridge", "reference": "vendors/clearid.md#0", "quote": VENDOR.page_content}
LEADER_FACT = {"value": "Tamás Fekete", "reference": "projects/bridge.md#0", "quote": PROJECT.page_content}


class VectorStoreTests(unittest.TestCase):
    def test_seed_evidence_matches_the_selected_vector_chunks_and_paired_rerank(self):
        state = {}
        token = evaluation_evidence.set(state)
        self.addCleanup(evaluation_evidence.reset, token)
        vendor = VENDOR.model_copy(update={"metadata": {**VENDOR.metadata, "kind": "seed"}})
        project = PROJECT.model_copy(update={"metadata": {**PROJECT.metadata, "kind": "seed"}})
        with (patch.object(rag, "search_chunks", return_value=[vendor, project]) as retrieve,
              patch.object(rag, "rerank_chunks", return_value=[project, vendor]) as rerank,
              patch.object(rag, "answer_chain") as generate):
            generate.return_value.invoke.return_value = "Qualified answer"
            baseline = rag.answer("Question", 1, seed_only=True, candidate_k=12)
            retrieve.assert_called_once_with("Question", 12, seed_only=True, filename=None)
            self.assertEqual(state["context"], rag.source_blocks([VENDOR]))
            self.assertEqual(state["ranked_sources"], ["vendors/clearid.md"])
            self.assertEqual(generate.return_value.invoke.call_args.args[0]["context"], "".join(state["context"]))
            candidates = [Document.model_validate(row) for row in state["vector_candidates"]]
            reranked = rag.answer("Question", 1, seed_only=True, rerank=True, candidates=candidates)
            retrieve.assert_called_once()
            rerank.assert_called_once_with("Question", candidates, True)
            self.assertEqual(state["context"], rag.source_blocks([PROJECT]))
            self.assertEqual(state["ranked_sources"], ["projects/bridge.md"])
            self.assertNotEqual(baseline["sources"], reranked["sources"])
            rag.answer("Ordinary Chat", 1)
            self.assertEqual(state["ranked_sources"], ["projects/bridge.md"])
            with self.assertRaisesRegex(ValueError, "seed candidates"):
                rag.answer("Question", 1, seed_only=True, rerank=True, candidates=[VENDOR])
        self.assertNotIn("context", reranked)

    def test_embedding_usage_is_measured_on_seed_evaluation_only(self):
        state = {}
        token = evaluation_evidence.set(state)
        self.addCleanup(evaluation_evidence.reset, token)
        with patch.object(rag, "OpenAIEmbeddings") as model:
            encoder = model.return_value
            encoder.model = "text-embedding-3-small"
            client = encoder.client
            client.create.side_effect = [{"usage": {"total_tokens": 9}}, {"usage": None}]
            rag.embeddings().client.create(input="Chat")
            self.assertEqual(state, {})
            measured = rag.embeddings(seed_only=True)
            client.create.side_effect = [{"usage": {"total_tokens": 9}}, {"usage": None}]
            measured.client.create(input=[1, 2, 3])
            self.assertEqual((state["embedding_calls"], state["embedding_tokens"]), (1, 9))
            measured.client.create(input=[4, 5, 6])
            self.assertEqual(client.create.call_args.kwargs["input"], [4, 5, 6])
            self.assertEqual((state["embedding_calls"], state["embedding_tokens"]), (2, None))

    def test_local_fallback_replaces_the_evidence_but_retains_paid_embedding_usage(self):
        state = {"context": ["Local facts"], "retrieved_sources": ["local.md"],
                 "ranked_sources": ["local.md"], "embedding_calls": 1, "embedding_tokens": 9}
        token = evaluation_evidence.set(state)
        self.addCleanup(evaluation_evidence.reset, token)
        local = {"answer": rag.MISSING_EVIDENCE, "sources": [], "top_k": 1, "status": "insufficient",
                 "calls": {"llm": 1, "vector_searches": 1, "graph_queries": 2}}
        with patch.object(rag, "search_chunks", return_value=[VENDOR]), patch.object(rag, "answer_chain") as generate:
            generate.return_value.invoke.return_value = "Qualified vector answer"
            fallback = chat.with_local_fallback("Question", 1, local)
        self.assertEqual(fallback["fallback"], "standard")
        self.assertEqual(fallback["calls"], {"llm": 2, "vector_searches": 2, "graph_queries": 2})
        self.assertEqual(state["context"], rag.source_blocks([VENDOR]))
        self.assertEqual(state["retrieved_sources"], ["vendors/clearid.md"])
        self.assertEqual((state["embedding_calls"], state["embedding_tokens"]), (1, 9))

    def test_cost_aware_route_uses_the_same_schema_and_only_receives_the_question(self):
        with patch.object(chat, "chat_model") as model:
            structured = model.return_value.with_structured_output
            structured.return_value.invoke.return_value = {"parsed": chat.RouteReply(route="standard"),
                                                            "raw": Mock(usage_metadata=None)}
            mode, metrics = chat.route("Question", cost_aware=True)
            structured.assert_called_once_with(chat.RouteReply, strict=True, include_raw=True)
            structured.return_value.invoke.assert_called_once_with(
                [("system", chat.COST_AWARE_ROUTE_PROMPT), ("human", "Question")]
            )
        self.assertEqual(mode, "standard")
        self.assertEqual(metrics["calls"], 1)

    def test_empty_search_counts_only_an_executed_query(self):
        retriever = Mock()
        retriever.invoke.return_value = []
        with patch.object(rag, "client"), patch.object(rag, "make_retriever", side_effect=[None, retriever]), patch.object(rag, "answer_chain") as generate:
            missing_file = rag.answer("Who leads Atlas?", 4, filename="missing.txt")
            empty_search = rag.answer("Who leads Atlas?", 4)
        self.assertEqual(missing_file["calls"], {"llm": 0, "vector_searches": 0, "graph_queries": 0})
        self.assertEqual(empty_search["calls"], {"llm": 0, "vector_searches": 1, "graph_queries": 0})
        self.assertEqual(empty_search["answer"], rag.MISSING_EVIDENCE)
        self.assertEqual(empty_search["sources"], [])
        generate.assert_not_called()

    def test_collection_shape_check_does_not_embed_probe_text(self):
        for options, valid in (
            (models.VectorParams(size=1536, distance=models.Distance.COSINE), True),
            (models.VectorParams(size=2, distance=models.Distance.COSINE), False),
            (models.VectorParams(size=1536, distance=models.Distance.DOT), False),
            ({"named": models.VectorParams(size=1536, distance=models.Distance.COSINE)}, False),
        ):
            with self.subTest(options=options):
                db = QdrantClient(":memory:")
                self.addCleanup(db.close)
                db.create_collection(rag.COLLECTION, vectors_config=options)
                embeddings = Mock(spec=Embeddings)
                with patch.object(rag, "embeddings", return_value=embeddings) as create:
                    if valid:
                        self.assertIs(rag.store(db).embeddings, embeddings)
                    else:
                        with self.assertRaisesRegex(RuntimeError, "1536-dimensional cosine"):
                            rag.store(db)
                        create.assert_not_called()
                embeddings.embed_documents.assert_not_called()
                embeddings.embed_query.assert_not_called()


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.db = Mock()
        self.retriever = Mock(ainvoke=AsyncMock(return_value=[VENDOR]))
        self.stack.enter_context(patch.object(chat, "client", return_value=self.db))
        self.make_retriever = self.stack.enter_context(patch.object(chat, "make_retriever", return_value=self.retriever))
        self.stack.enter_context(patch.object(rag, "client", return_value=self.db))
        self.stack.enter_context(patch.object(rag, "make_retriever", self.make_retriever))
        self.retriever.invoke.return_value = [VENDOR]
        self.closed = False
        async def tokens(inputs):
            try:
                yield "Tamás "
                yield "Fekete [Source: projects/bridge.md#0]"
            finally:
                self.closed = True
        self.chain = Mock(astream=Mock(side_effect=tokens))
        self.answer_chain = self.stack.enter_context(patch.object(chat, "answer_chain", return_value=self.chain))

    def use_plan(self, plan=PLAN, facts=None):
        answers = iter(facts if facts is not None else [PROJECT_FACT, LEADER_FACT])
        model = Mock()
        def structured(schema, **kwargs):
            if schema is chat.QueryPlan:
                return RunnableLambda(lambda inputs: plan)
            return RunnableLambda(lambda inputs: next(answers))
        model.with_structured_output.side_effect = structured
        return self.stack.enter_context(patch.object(chat, "chat_model", return_value=model))

    async def collect(self, mode="standard"):
        events = []
        async for event in chat.stream_answer("Who leads the ClearID project?", 4, mode):
            events.append(event)
        return events

    async def test_standard_stream_has_sources_tokens_done_and_unchanged_retrieval(self):
        with patch.object(chat, "multi_step_documents") as multi:
            events = await self.collect()
        self.assertEqual([event["type"] for event in events], ["sources", "token", "token", "done"])
        self.assertEqual(events[0]["sources"][0]["reference"], "vendors/clearid.md#0")
        self.assertEqual(events[1]["text"] + events[2]["text"], "Tamás Fekete [Source: projects/bridge.md#0]")
        self.make_retriever.assert_called_once_with(self.db, 4, False, filename=None)
        self.retriever.invoke.assert_called_once_with("Who leads the ClearID project?")
        multi.assert_not_called()
        self.assertTrue(self.closed)
        self.db.close.assert_called_once()

    async def test_multi_step_resolves_entity_and_deduplicates_sources(self):
        self.use_plan()
        self.retriever.ainvoke.side_effect = [[VENDOR, VENDOR], [VENDOR, PROJECT]]
        events = await self.collect("multi-step")
        self.assertEqual(self.retriever.ainvoke.await_args_list, [call("Which project uses ClearID?"), call("Who leads Project Bridge?")])
        self.assertEqual([source["reference"] for source in events[0]["sources"]], ["vendors/clearid.md#0", "projects/bridge.md#0"])
        self.assertEqual(events[-1]["type"], "done")
        inputs = self.chain.astream.call_args.args[0]
        self.assertIn(VENDOR.page_content, inputs["context"])
        self.assertIn(PROJECT.page_content, inputs["context"])

    async def test_sdk_structured_plan_error_retries_once_then_uses_only_verified_plan(self):
        invalid_plan = {"steps": [{"question": "Who leads {previous_answer}?", "uses_previous": True}]}
        replies = iter([invalid_plan, PLAN, PROJECT_FACT, LEADER_FACT])
        requests = []

        def complete(request):
            self.assertEqual(request.url.path, "/v1/chat/completions")
            requests.append(json.loads(request.content))
            return httpx.Response(200, json={
                "id": "offline-completion", "object": "chat.completion", "created": 1, "model": "gpt-6-luna",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": json.dumps(next(replies))}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 10, "total_tokens": 15},
            })

        calls = {"llm": 0, "vector_searches": 0, "graph_queries": 0}
        self.retriever.ainvoke.side_effect = [[VENDOR], [PROJECT]]
        async with httpx.AsyncClient(transport=httpx.MockTransport(complete)) as transport:
            model = ChatOpenAI(model="gpt-6-luna", api_key="offline-test-key", base_url="https://offline.invalid/v1",
                               max_retries=0, use_responses_api=False, http_async_client=transport)
            with patch.object(chat, "chat_model", return_value=model):
                documents, complete = await chat.multi_step_documents("ClearID leader?", self.retriever, calls=calls)

        self.assertTrue(complete)
        self.assertEqual(documents, [VENDOR, PROJECT])
        self.assertEqual(calls, {"llm": 4, "vector_searches": 2, "graph_queries": 0})
        self.assertEqual(self.retriever.ainvoke.await_args_list, [call("Which project uses ClearID?"), call("Who leads Project Bridge?")])
        self.assertNotIn("previous plan was invalid", requests[0]["messages"][0]["content"])
        self.assertIn("previous plan was invalid", requests[1]["messages"][0]["content"])
        self.assertTrue(all(request["response_format"]["json_schema"]["strict"] for request in requests))

    async def test_planner_caps_parser_retry_without_repeating_runtime_errors(self):
        for error, attempts in ((OutputParserException("bad model output"), 2), (RuntimeError("service unavailable"), 1)):
            with self.subTest(error=type(error).__name__):
                planner = Mock(side_effect=error)
                model = Mock()
                model.with_structured_output.return_value = RunnableLambda(planner)
                calls = {"llm": 0, "vector_searches": 0, "graph_queries": 0}
                with patch.object(chat, "chat_model", return_value=model), self.assertRaises(type(error)):
                    await chat.multi_step_documents("ClearID leader?", self.retriever, calls=calls)
                self.assertEqual(planner.call_count, attempts)
                self.assertEqual(calls, {"llm": attempts, "vector_searches": 0, "graph_queries": 0})
        self.retriever.ainvoke.assert_not_awaited()

    async def test_failed_extraction_retries_once_then_uses_only_verified_value(self):
        fabricated = {**PROJECT_FACT, "value": "Project Atlas"}
        self.use_plan(facts=[fabricated, PROJECT_FACT, LEADER_FACT])
        self.retriever.ainvoke.side_effect = [[VENDOR], [PROJECT]]
        events = await self.collect("multi-step")
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(self.retriever.ainvoke.await_args_list, [call("Which project uses ClearID?"), call("Who leads Project Bridge?")])
        self.answer_chain.assert_called_once()

    async def test_two_failed_extractions_stop_without_another_search_or_answer(self):
        invalid = {**PROJECT_FACT, "value": "Project Atlas"}
        self.use_plan(facts=[invalid, invalid])
        calls = {"llm": 0, "vector_searches": 0, "graph_queries": 0}
        documents, complete = await chat.multi_step_documents("ClearID leader?", self.retriever, calls=calls)
        self.assertFalse(complete)
        self.assertEqual(documents, [VENDOR])
        self.assertEqual(calls, {"llm": 3, "vector_searches": 1, "graph_queries": 0})
        self.retriever.ainvoke.assert_awaited_once()
        self.answer_chain.assert_not_called()

    async def test_invalid_structured_extraction_can_recover_on_its_single_retry(self):
        self.use_plan(facts=[{"value": "Bridge"}, PROJECT_FACT, LEADER_FACT])
        self.retriever.ainvoke.side_effect = [[VENDOR], [PROJECT]]
        events = await self.collect("multi-step")
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(self.retriever.ainvoke.await_count, 2)

    async def test_absent_structured_extraction_retries_once_and_preserves_unverified_sources(self):
        missing = {"value": None, "reference": None, "quote": None}
        for facts, complete in (([None, PROJECT_FACT, LEADER_FACT], True), ([None, missing], False)):
            with self.subTest(complete=complete):
                self.use_plan(facts=facts)
                self.retriever.ainvoke.side_effect = [[VENDOR], [PROJECT]]
                calls = {"llm": 0, "vector_searches": 0, "graph_queries": 0}
                documents, actual = await chat.multi_step_documents("Who leads the ClearID project?", self.retriever, calls=calls)
                self.assertEqual(actual, complete)
                self.assertEqual(documents, [VENDOR, PROJECT] if complete else [VENDOR])
                self.assertEqual(calls["llm"], 4 if complete else 3)
                self.assertEqual(calls["vector_searches"], 2 if complete else 1)
        self.answer_chain.assert_not_called()

    async def test_extractor_propagates_final_structured_error_after_one_retry(self):
        for first_result in (None, {**PROJECT_FACT, "value": "Invented Project"}):
            with self.subTest(first_result=first_result):
                parsed = Mock(side_effect=[first_result, OutputParserException("bad extraction output")])
                model = Mock()
                model.with_structured_output.side_effect = [RunnableLambda(lambda inputs: PLAN), RunnableLambda(parsed)]
                self.retriever.ainvoke.reset_mock()
                calls = {"llm": 0, "vector_searches": 0, "graph_queries": 0}
                with patch.object(chat, "chat_model", return_value=model), self.assertRaises(OutputParserException):
                    await chat.multi_step_documents("ClearID leader?", self.retriever, calls=calls)
                self.assertEqual(parsed.call_count, 2)
                self.assertEqual(calls, {"llm": 3, "vector_searches": 1, "graph_queries": 0})
                self.retriever.ainvoke.assert_awaited_once_with("Which project uses ClearID?")
        self.answer_chain.assert_not_called()

    async def test_maximum_steps_are_bounded_and_duplicate_chunks_are_not_repeated(self):
        steps = []
        facts = []
        for index in range(chat.MAX_STEPS):
            steps.append({"question": f"ClearID question {index}?", "uses_previous": False})
            facts.append(PROJECT_FACT)
        factory = self.use_plan({"steps": steps}, facts)
        events = await self.collect("multi-step")
        self.assertEqual(self.retriever.ainvoke.await_count, chat.MAX_STEPS)
        self.assertEqual(len(events[0]["sources"]), 1)
        self.assertEqual(factory.call_args_list, [call(max_tokens=1200), call(max_tokens=700)])

    async def test_excess_steps_and_invalid_dependencies_fail_before_search(self):
        invalid = [
            {"steps": [{"question": "ClearID project?", "uses_previous": False}] * (chat.MAX_STEPS + 1)},
            {"steps": [{"question": "Who leads {previous_answer}?", "uses_previous": True}]},
            {"steps": [{"question": "Who leads {unknown}?", "uses_previous": False}]},
        ]
        for plan in invalid:
            with self.subTest(plan=plan):
                self.use_plan(plan)
                with self.assertRaises(ValidationError):
                    await self.collect("multi-step")
        self.retriever.ainvoke.assert_not_awaited()
        self.answer_chain.assert_not_called()

    async def test_missing_or_fabricated_intermediate_evidence_stops_dependent_search(self):
        invalid = [
            {"value": None, "reference": None, "quote": None},
            {**PROJECT_FACT, "value": "Invented Project"},
            {**PROJECT_FACT, "reference": "missing.md#0"},
            {**PROJECT_FACT, "quote": "ClearID leads Project Bridge."},
        ]
        for fact in invalid:
            with self.subTest(fact=fact):
                self.retriever.ainvoke.reset_mock()
                self.use_plan(facts=[fact, fact])
                events = await self.collect("multi-step")
                self.retriever.ainvoke.assert_awaited_once_with("Which project uses ClearID?")
                self.assertEqual(events[1], {"type": "token", "text": chat.MISSING_EVIDENCE})
                self.assertEqual(len(events[0]["sources"]), 1)
        self.answer_chain.assert_not_called()

    async def test_missing_final_evidence_preserves_sources_without_generating_a_claim(self):
        missing = {"value": None, "reference": None, "quote": None}
        self.use_plan(facts=[PROJECT_FACT, missing, missing])
        self.retriever.ainvoke.side_effect = [[VENDOR], [PROJECT]]
        events = await self.collect("multi-step")
        self.assertEqual(len(events[0]["sources"]), 2)
        self.assertEqual(events[1]["text"], chat.MISSING_EVIDENCE)
        self.answer_chain.assert_not_called()

    async def test_empty_retrieval_does_not_generate_an_answer(self):
        self.retriever.invoke.return_value = []
        events = await self.collect()
        self.assertEqual(events[0]["sources"], [])
        self.assertEqual(events[1]["text"], chat.MISSING_EVIDENCE)
        self.assertEqual(events[-1]["type"], "done")
        self.answer_chain.assert_not_called()

    async def test_consumer_close_releases_model_stream_and_database(self):
        stream = chat.stream_answer("ClearID project?", 4, "standard")
        await anext(stream)
        await anext(stream)
        await stream.aclose()
        self.assertTrue(self.closed)
        self.db.close.assert_called_once()

    async def test_cancellation_closes_a_waiting_model_stream(self):
        waiting = asyncio.Event()
        async def tokens(inputs):
            try:
                yield "Partial answer"
                waiting.set()
                await asyncio.Event().wait()
            finally:
                self.closed = True
        self.chain.astream.side_effect = tokens
        stream = chat.stream_answer("ClearID project?", 4, "standard")
        await anext(stream)
        await anext(stream)
        task = asyncio.create_task(anext(stream))
        await asyncio.wait_for(waiting.wait(), timeout=2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(self.closed)
        self.db.close.assert_called_once()


class LocalFallbackTests(unittest.IsolatedAsyncioTestCase):
    def local(self, context):
        return local_graph.LocalContext(context, rag.source_citations([PROJECT]), {"nodes": [], "edges": []},
                                        {}, {"llm": 0, "vector_searches": 8, "graph_queries": 3})

    def test_seed_evaluation_charges_both_paths_and_preserves_only_final_evidence(self):
        missing = rag.MISSING_EVIDENCE
        vector = {"answer": "Vector answer", "sources": rag.source_citations([VENDOR]), "top_k": 4,
                  "status": "complete", "calls": {"llm": 1, "vector_searches": 1, "graph_queries": 0}}
        for context, model_text, falls_back in (("", None, True), ("facts", missing, True), ("facts", "Atlas", False)):
            with (self.subTest(context=context, model_text=model_text),
                  patch.object(local_graph, "answer_chain") as generate,
                  patch.object(chat, "standard_answer", return_value=vector) as standard):
                generate.return_value.invoke.return_value = model_text
                pure = local_graph.answer_local_context("Which vendor?", 4, self.local(context))
                result = chat.with_local_fallback("Which vendor?", 4, pure)
                self.assertEqual(pure["calls"]["llm"], int(bool(context)))
                if falls_back:
                    standard.assert_called_once_with("Which vendor?", 4, seed_only=True)
                    self.assertEqual(result["fallback"], "standard")
                    self.assertEqual(result["sources"], vector["sources"])
                    self.assertNotIn("subgraph", result)
                    self.assertEqual(result["calls"], {"llm": int(bool(context)) + 1, "vector_searches": 9, "graph_queries": 3})
                else:
                    standard.assert_not_called()
                    self.assertIs(result, pure)
                    self.assertEqual(result["answer"], "Atlas")

    def test_evaluation_records_usage_from_graph_generation_and_vector_fallback(self):
        replies = iter([rag.MISSING_EVIDENCE, "ClearID supplies verification services."])
        def complete(request):
            return httpx.Response(200, json={
                "id": "offline", "object": "chat.completion", "created": 1, "model": "gpt-6-luna",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": next(replies)}}],
                "usage": {"prompt_tokens": 15, "completion_tokens": 5, "total_tokens": 20},
            })
        question = {"id": "fixture", "type": "local", "question": "What does ClearID supply?",
                    "expected_answer": "Verification services", "required_sources": ["vendors/clearid.md"]}
        with httpx.Client(transport=httpx.MockTransport(complete)) as transport:
            model = ChatOpenAI(model="gpt-6-luna", api_key="offline-test-key", base_url="https://offline.invalid/v1",
                               max_retries=0, use_responses_api=False, http_client=transport)
            with (patch.object(local_graph, "retrieve_local", return_value=self.local("Project Atlas exists.")),
                  patch.object(rag, "search_chunks", return_value=[VENDOR]) as search,
                  patch.object(rag, "chat_model", return_value=model)):
                row = evaluation.evaluate_question(question, chat.with_local_fallback, "local-graph")
        search.assert_called_once_with(question["question"], 4, seed_only=True, filename=None)
        self.assertEqual(row["fallback"], "standard")
        self.assertEqual(row["token_usage"], {"input_tokens": 30, "output_tokens": 10, "total_tokens": 40})
        self.assertEqual(row["calls"], {"llm": 2, "vector_searches": 9, "graph_queries": 3})
        self.assertEqual(row["source_coverage"], 1)

    async def test_split_abstention_streams_only_final_standard_sources_and_answer(self):
        async def local_tokens(inputs):
            yield "  " + rag.MISSING_EVIDENCE[:8]
            yield rag.MISSING_EVIDENCE[8:] + "\n"
        async def vector_tokens(inputs):
            self.assertIn(VENDOR.page_content, inputs["context"])
            yield "Vector answer"
        decision = ("local-graph", {"seconds": 0.1, "calls": 1})
        with (patch.object(chat, "route", return_value=decision),
              patch.object(chat, "retrieve_local", return_value=self.local("facts")),
              patch.object(chat, "search_chunks", return_value=[VENDOR]) as search,
              patch.object(chat, "answer_chain", side_effect=[Mock(astream=local_tokens), Mock(astream=vector_tokens)])):
            events = [event async for event in chat.stream_answer("Which vendor?", 4, "auto")]
        self.assertEqual(events, [
            {"type": "sources", "top_k": 4, "sources": rag.source_citations([VENDOR]), "routed_mode": "local-graph",
             "routing": decision[1], "fallback": "standard"},
            {"type": "token", "text": "Vector answer"}, {"type": "done"},
        ])
        search.assert_called_once_with("Which vendor?", 4, filename=None)

    async def test_technical_failures_do_not_trigger_fallback(self):
        async def invalid(inputs):
            yield " "
        with patch.object(chat, "search_chunks") as standard:
            with (patch.object(chat, "retrieve_local", side_effect=ConnectionError("offline")),
                  self.assertRaises(ConnectionError)):
                await anext(chat.stream_answer("Which vendor?", 4, "local-graph"))
            with (patch.object(chat, "retrieve_local", return_value=self.local("facts")),
                  patch.object(chat, "answer_chain", return_value=Mock(astream=invalid)),
                  self.assertRaisesRegex(ValueError, "empty response")):
                await anext(chat.stream_answer("Which vendor?", 4, "local-graph"))
            missing_index = self.local("")
            missing_index.calls["graph_queries"] = 0
            with patch.object(chat, "retrieve_local", return_value=missing_index):
                self.assertEqual((await anext(chat.stream_answer("Which vendor?", 4, "local-graph")))["type"], "error")
            standard.assert_not_called()


class StreamApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_disconnect_before_start_does_not_start_rag(self):
        connection = Mock(is_disconnected=AsyncMock(return_value=True))
        with patch.object(main, "stream_answer") as stream:
            response = await main.chat_stream(main.StreamChatRequest(question="ClearID project?"), connection)
            frames = []
            async for frame in response.body_iterator:
                frames.append(frame)
        self.assertEqual(frames, [])
        stream.assert_not_called()

    async def test_disconnect_during_response_closes_the_iterator(self):
        closed = []
        async def events(*args, **kwargs):
            try:
                yield {"type": "sources", "sources": [], "top_k": 4}
                yield {"type": "token", "text": "Partial"}
            finally:
                closed.append(True)
        connection = Mock(is_disconnected=AsyncMock(side_effect=[False, False, True]))
        with patch.object(main, "stream_answer", side_effect=events):
            response = await main.chat_stream(main.StreamChatRequest(question="ClearID project?"), connection)
            frames = []
            async for frame in response.body_iterator:
                frames.append(frame)
        self.assertEqual(len(frames), 1)
        self.assertTrue(closed)

    async def test_sse_preserves_partial_tokens_and_sanitizes_errors(self):
        async def events(*args, **kwargs):
            yield {"type": "sources", "sources": [], "top_k": 4}
            yield {"type": "token", "text": "Tamás\nFekete"}
            raise RuntimeError("private error details")
        connection = Mock(is_disconnected=AsyncMock(return_value=False))
        with patch.object(main, "stream_answer", side_effect=events):
            response = await main.chat_stream(main.StreamChatRequest(question="ClearID project?"), connection)
            messages = []
            async for frame in response.body_iterator:
                messages.append(json.loads(frame.removeprefix("data: ")))
        self.assertEqual([message["type"] for message in messages], ["sources", "token", "error"])
        self.assertEqual(messages[1]["text"], "Tamás\nFekete")
        self.assertNotIn("private error details", str(messages))
        self.assertEqual(response.media_type, "text/event-stream")
        self.assertIn("no-transform", response.headers["cache-control"])

    async def test_http_modes_and_successful_sse_sequence(self):
        async def events(question, k, mode, *, filename=None):
            yield {"type": "sources", "sources": [], "top_k": k}
            yield {"type": "token", "text": "Answer"}
            yield {"type": "done"}
        with TestClient(main.app) as client, patch.object(main, "stream_answer", side_effect=events) as stream:
            for mode, filename in (("standard", "Notes.txt"), ("multi-step", "Notes.txt"), ("local-graph", None)):
                response = client.post("/api/chat/stream", json={"question": "ClearID project?", "mode": mode, "filename": filename})
                self.assertEqual(response.status_code, 200)
                messages = []
                for frame in response.text.strip().split("\n\n"):
                    messages.append(json.loads(frame.removeprefix("data: ")))
                self.assertEqual([message["type"] for message in messages], ["sources", "token", "done"])
                stream.assert_called_with("ClearID project?", 4, mode, filename=filename)
            for mode in ("graph", "agent"):
                self.assertEqual(client.post("/api/chat/stream", json={"question": "ClearID project?", "mode": mode}).status_code, 422)
            scoped_local = client.post("/api/chat/stream", json={
                "question": "ClearID project?", "mode": "local-graph", "filename": "Notes.txt",
            })
            self.assertEqual(scoped_local.status_code, 422)
            self.assertIn("Filename filtering is available in Vector RAG.", scoped_local.text)
            self.assertEqual(stream.call_count, 3)

    async def test_non_streaming_chat_and_evaluation_remain_standard_and_seed_scoped(self):
        answer = {"answer": "Answer", "sources": [], "top_k": 4}
        questions_path = Path(__file__).resolve().parents[2] / "evaluation" / "questions.json"
        with TestClient(main.app) as client, patch.object(evaluation, "answer", return_value=answer) as respond, patch.object(main, "answer", respond), patch.object(main, "stream_answer") as stream, patch.object(main, "Path", return_value=questions_path), patch.object(evaluation, "corpus_status", return_value={"seed_ready": True}):
            response = client.post("/api/chat", json={"question": "ClearID project?", "mode": "multi-step", "filename": "Notes.txt"})
            self.assertEqual(response.json(), answer)
            respond.assert_called_once_with("ClearID project?", 4, filename="Notes.txt")
            respond.reset_mock()
            evaluated = client.post("/api/evaluate", json={"mode": "multi-step", "top_k": 12, "judge": False}).json()
            self.assertEqual(evaluated["summary"]["successful"], 18)
            self.assertEqual(respond.call_count, 18)
            for invocation in respond.call_args_list:
                self.assertEqual(invocation.args[1], 4)
                self.assertEqual(invocation.kwargs, {"seed_only": True})
            stream.assert_not_called()


class StreamRetrievalTests(unittest.IsolatedAsyncioTestCase):
    async def test_both_modes_retrieve_uploads_while_evaluation_retrieval_excludes_them(self):
        db = QdrantClient(":memory:")
        self.addCleanup(db.close)
        embeddings = Mock(spec=Embeddings)
        def embed(texts):
            vectors = []
            for text in texts:
                vectors.append([1.0] + [0.0] * 1535)
            return vectors
        embeddings.embed_documents.side_effect = embed
        embeddings.embed_query.return_value = [1.0] + [0.0] * 1535
        upload = Document(page_content=VENDOR.page_content, metadata={"source": "uploads/notes.txt", "chunk": 0, "kind": "upload"})
        other_version = Document(page_content="ClearID vendor notes.", metadata={
            "source": "uploads/other-id/Notes.txt", "filename": "Notes.txt", "chunk": 0, "kind": "upload"})
        distractor = Document(page_content=VENDOR.page_content, metadata={
            "source": "uploads/distinct-id/field-notes.txt", "filename": "field-notes.txt", "chunk": 0, "kind": "upload"})
        same_name_seed = Document(page_content=PROJECT.page_content, metadata={"source": "fixtures/Notes.txt", "chunk": 0, "kind": "seed"})
        seed = Document(page_content=PROJECT.page_content, metadata={"source": "projects/bridge.md", "chunk": 0, "kind": "seed"})
        model = Mock()
        def structured(schema, **kwargs):
            if schema is chat.QueryPlan:
                return RunnableLambda(lambda inputs: {"steps": [{"question": "Which project uses ClearID?", "uses_previous": False}]})
            return RunnableLambda(lambda inputs: {**PROJECT_FACT, "reference": "uploads/notes.txt#0"})
        model.with_structured_output.side_effect = structured
        with ExitStack() as stack:
            stack.enter_context(patch.object(db, "close"))
            stack.enter_context(patch.object(chat, "client", return_value=db))
            stack.enter_context(patch.object(rag, "client", return_value=db))
            stack.enter_context(patch.object(rag, "OpenAIEmbeddings", return_value=embeddings))
            stack.enter_context(patch.object(rag, "ChatOpenAI", return_value=RunnableLambda(lambda inputs: "Answer")))
            factory = stack.enter_context(patch.object(chat, "chat_model", return_value=model))
            db.create_collection(rag.COLLECTION, vectors_config=models.VectorParams(size=1536, distance=models.Distance.COSINE))
            rag.store(db).add_documents([upload, seed])
            for mode in ("standard", "multi-step"):
                first = None
                async for event in chat.stream_answer("ClearID project?", 4, mode):
                    if first is None:
                        first = event
                self.assertIn("uploads/notes.txt", [source["source"] for source in first["sources"]])
            baseline = rag.answer("ClearID project?", 4, seed_only=True)
            self.assertEqual([source["source"] for source in baseline["sources"]], ["projects/bridge.md"])
            graph_gap = {"status": "missing", "calls": {"llm": 0, "graph_queries": 2, "vector_searches": 8}}
            fallback = chat.with_local_fallback("ClearID project?", 4, graph_gap)
            self.assertEqual(fallback["sources"], baseline["sources"])
            self.assertEqual(fallback["calls"], {"llm": 1, "graph_queries": 2, "vector_searches": 9})
            result = await chat.multi_step_answer("ClearID project?", 4)
            self.assertEqual([source["source"] for source in result["sources"]], ["projects/bridge.md"])
            self.assertEqual(result["status"], "insufficient")
            self.assertEqual(result["calls"], {"llm": 3, "vector_searches": 1, "graph_queries": 0})

            rag.store(db).add_documents([other_version, distractor, same_name_seed])
            expected = {"uploads/notes.txt", "uploads/other-id/Notes.txt"}
            for mode in ("standard", "multi-step"):
                events = [event async for event in chat.stream_answer("ClearID project?", 4, mode, filename="NOTES.TXT")]
                self.assertEqual({source["source"] for source in events[0]["sources"]}, expected)
                self.assertEqual(events[1]["text"], "Answer")
            result = rag.answer("ClearID project?", 4, filename="NOTES.TXT")
            self.assertEqual({source["source"] for source in result["sources"]}, expected)

            factory.reset_mock()
            embeddings.embed_query.reset_mock()
            for mode in ("standard", "multi-step"):
                events = [event async for event in chat.stream_answer("ClearID project?", 4, mode, filename="missing.txt")]
                self.assertEqual(events, [
                    {"type": "sources", "sources": [], "top_k": 4},
                    {"type": "token", "text": chat.MISSING_EVIDENCE},
                    {"type": "done"},
                ])
            result = rag.answer("ClearID project?", 4, filename="missing.txt")
            self.assertEqual(result["calls"], {"llm": 0, "vector_searches": 0, "graph_queries": 0})
            factory.assert_not_called()
            embeddings.embed_query.assert_not_called()
            scoped_baseline = rag.answer("ClearID project?", 4, seed_only=True, filename="NOTES.TXT")
            self.assertEqual({source["source"] for source in scoped_baseline["sources"]}, {"projects/bridge.md", "fixtures/Notes.txt"})


class EvidenceTests(unittest.TestCase):
    def check(self, value, quote, text, reference="fixture.md#0"):
        fact = chat.GroundedFact(value=value, quote=quote, reference=reference)
        document = Document(page_content=text, metadata={"source": "fixture.md", "chunk": 0})
        return chat.supported_value(fact, [document])

    def test_case_canonical_unicode_whitespace_and_simple_formatting_are_harmless(self):
        name = unicodedata.normalize("NFD", "Nóra Varga")
        self.assertEqual(self.check(name, "NÓRA\u00a0VARGA leads Project Atlas.", "**Nóra Varga** leads Project Atlas."), name)
        for quote, text in [
            ("Nóra Varga leads Project Atlas.", "<strong>Nóra Varga</strong> leads `Project Atlas`."),
            ("Nóra Varga leads Project Atlas.", "__Nóra Varga__ leads _Project Atlas_."),
            ("The launch is 2026-11-15.", "The launch is 2026\u201111\u201115."),
        ]:
            value = "2026-11-15" if "launch" in quote else "Nóra Varga"
            with self.subTest(text=text):
                self.assertEqual(self.check(value, quote, text), value)

    def test_distinct_people_accents_tokens_and_numeric_values_never_match_loosely(self):
        cases = [
            ("Nóra Varga", "Nóra Váradi leads Project Atlas.", "Nóra Váradi leads Project Atlas."),
            ("Nora Varga", "Nóra Varga leads Project Atlas.", "Nóra Varga leads Project Atlas."),
            ("Nóra Varga", "Nóra Vargai leads Project Atlas.", "Nóra Vargai leads Project Atlas."),
            ("Nóra Varga", "Nóra Varga-Szabó leads Project Atlas.", "Nóra Varga-Szabó leads Project Atlas."),
            ("30", "The validity is 130 days.", "The validity is 130 days."),
            ("30", "The value is 30.5.", "The value is 30.5."),
            ("30", "The value is -30.", "The value is -30."),
            ("2026", "The launch is 2026-11-15.", "The launch is 2026-11-15."),
            ("30", "The value is 30%.", "The value is 30%."),
            ("x2", "The formula is x².", "The formula is x²."),
            ("Nóra Varga", "Nóra Varga leads Project Atlas.", "Nóra Varga advises Project Atlas."),
        ]
        for value, quote, text in cases:
            with self.subTest(value=value, quote=quote):
                self.assertIsNone(self.check(value, quote, text))
        self.assertIsNone(self.check("Nóra Varga", "Nóra Varga leads.", "Nóra Varga leads.", reference="other.md#0"))
        self.assertIsNone(self.check("{previous_answer}", "{previous_answer}", "{previous_answer}"))


if __name__ == "__main__":
    unittest.main()
