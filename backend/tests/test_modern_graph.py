import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import networkx as nx

from app import drift, hybrid
from app.contracts import evaluation_evidence
from app.global_graph import CitedAnswer, MapAnswer
from app.local_graph import personalized_scores


class PersonalizedPageRankTests(unittest.TestCase):
    def test_chain_matches_stationary_equations(self):
        chain = nx.path_graph(["A", "B", "C"])
        scores = personalized_scores(chain, {"A": 0.9})
        middle = 0.85 / 1.85
        self.assertAlmostEqual(scores["B"], middle, places=8)
        self.assertAlmostEqual(scores["C"], 0.85 * middle / 2, places=8)
        self.assertAlmostEqual(scores["A"], 0.15 + 0.85 * middle / 2, places=8)
        self.assertAlmostEqual(sum(scores.values()), 1)

    def test_branch_preferences_dangling_and_disconnected_scope(self):
        graph = nx.Graph([("center", "left"), ("center", "right"), ("center", "branch")])
        graph.add_node("isolated")
        base = personalized_scores(graph, {"left": 2, "isolated": 1})
        self.assertEqual(base, personalized_scores(graph, {"left": 2, "isolated": 1}))
        self.assertGreater(base["left"], base["right"])
        self.assertGreater(personalized_scores(graph, {"right": 1})["right"], base["right"])
        self.assertTrue(all(score >= 0 for score in base.values()))
        self.assertAlmostEqual(sum(base.values()), 1)
        self.assertEqual(personalized_scores(graph, {"isolated": 1}), dict.fromkeys(graph, 0) | {"isolated": 1})
        self.assertEqual(personalized_scores(graph, {"unknown": 1, "left": 0}), {})


class DriftTests(unittest.TestCase):
    def test_grounded_first_round_can_trigger_second_and_context_is_exact(self):
        def find(question, seed_only, passages):
            name, passage = resolved[question]
            source = {"source": name, "chunk": 0, "reference": name + "#0", "snippet": passage}
            passages.extend([(source, passage), (source, passage)])
            evidence["retrieved_sources"] = [name, "observed-but-omitted.md"]
            return type("Local", (), {"calls": {"llm": 0, "vector_searches": 1, "graph_queries": 3}})()

        resolved = {"Who verifies?": ("a.md", "The operations lead verifies."),
                    "What is checked?": ("b.md", "The checksum is verified.")}
        evidence = {}
        token = evaluation_evidence.set(evidence)
        try:
            with (patch.object(drift.graph_store, "read_community_reports", return_value=[]),
                  patch.object(drift.global_graph, "select_reports", return_value=[{"title": "Archive", "summary": "Overview", "sources": []}]),
                  patch.object(drift, "retrieve_local", side_effect=find) as retrieve,
                  patch.object(drift, "search_chunks") as vector,
                  patch.object(drift, "count_tokens", side_effect=len),
                  patch.object(drift, "chat_model") as model):
                invoke = model.return_value.with_structured_output.return_value.invoke
                invoke.side_effect = [
                    drift.Primer(outline="Archive acceptance", questions=["Who verifies?", "who verifies"]),
                    drift.Refinement(quote="operations lead", reference="a.md#0", questions=["What is checked?", "WHO verifies?"]),
                    drift.Refinement(quote="checksum", reference="b.md#0", questions=["How?"]),
                    CitedAnswer(answer="Operations checks the checksum.", sources=["a.md#0", "b.md#0"]),
                ]
                result = drift.drift_answer("How is the archive verified?", 4)
        finally:
            evaluation_evidence.reset(token)
        vector.assert_not_called()
        self.assertTrue(result["drift_retrieval"]["exploration"])
        self.assertEqual([call.args[0] for call in retrieve.call_args_list], list(resolved))
        self.assertEqual(result["drift_retrieval"]["stop_reason"], "round limit")
        self.assertEqual(result["calls"], {"llm": 5, "graph_queries": 7, "vector_searches": 2})
        self.assertEqual(len(evidence["context"]), 2)
        self.assertIn("observed-but-omitted.md", evidence["retrieved_sources"])
        self.assertIsNone(evidence["ranked_sources"])
        self.assertNotIn("Archive acceptance", "".join(evidence["context"]))

    def test_passage_budget_and_invalid_citations(self):
        source = {"source": "a.md", "chunk": 0, "reference": "a.md#0", "snippet": "proof"}
        with patch.object(drift, "count_tokens", side_effect=len):
            blocks, sources = drift.original_context([(source, "a" * 100), (source, "proof"), (source, "proof"),
                                                      (source, "second")], 70)
            self.assertEqual(len(blocks), 2)
            self.assertEqual(sources, {"a.md#0": source})
            with patch.object(drift, "chat_model") as model:
                model.return_value.with_structured_output.return_value.invoke.return_value = CitedAnswer(
                    answer="An answer", sources=["unknown#0"])
                calls = {"llm": 0, "graph_queries": 0, "vector_searches": 0}
                answer = drift.answer_from_passages("Question", 4, [(source, "proof")], calls, False, "drift")
        self.assertEqual(answer["answer"], drift.MISSING_EVIDENCE)
        self.assertEqual(answer["sources"], [])
        self.assertEqual(calls["llm"], 1)

    def test_empty_graph_uses_only_one_vector_search_and_unverified_result_cannot_expand(self):
        from langchain_core.documents import Document

        document = Document(page_content="The operations lead verifies.", metadata={"source": "a.md", "chunk": 1})
        with (patch.object(drift.graph_store, "read_community_reports", return_value=[]),
              patch.object(drift.global_graph, "select_reports", return_value=[]),
              patch.object(drift, "retrieve_local") as retrieve,
              patch.object(drift, "search_chunks", return_value=[document]) as vector,
              patch.object(drift, "count_tokens", side_effect=len),
              patch.object(drift, "chat_model") as model):
            retrieve.return_value.calls = {"llm": 0, "vector_searches": 1, "graph_queries": 1}
            model.return_value.with_structured_output.return_value.invoke.return_value = drift.Refinement(
                quote="wrong evidence", reference="a.md#1", questions=["An unsupported detour?"])
            passages, calls, stats = drift.retrieve_drift("Who verifies?", seed_only=True)
        vector.assert_called_once_with("Who verifies?", 3, seed_only=True)
        retrieve.assert_called_once()
        self.assertEqual(calls, {"llm": 2, "vector_searches": 2, "graph_queries": 2})
        self.assertEqual(stats["steps"][0]["quote"], "")
        self.assertTrue(stats["steps"][0]["vector_fallback"])
        self.assertEqual(passages[0][1], document.page_content)

    def test_exploration_off_uses_one_retrieval_and_the_same_grounded_answer(self):
        from langchain_core.documents import Document

        question = "Who verifies?"
        document = Document(page_content="The operations lead verifies.", metadata={"source": "a.md", "chunk": 1})
        source = drift.source_citations([document])[0]
        for empty_local in (False, True):
            with self.subTest(empty_local=empty_local):
                def find(text, seed_only, passages):
                    if not empty_local:
                        passages.append((source, document.page_content))
                    return SimpleNamespace(calls={"llm": 0, "vector_searches": 1, "graph_queries": 3})

                evidence = {}
                token = evaluation_evidence.set(evidence)
                try:
                    with (patch.object(drift.graph_store, "read_community_reports") as reports,
                          patch.object(drift, "retrieve_local", side_effect=find) as retrieve,
                          patch.object(drift, "search_chunks", return_value=[document]) as vector,
                          patch.object(drift, "count_tokens", side_effect=len),
                          patch.object(drift, "chat_model") as model):
                        invoke = model.return_value.with_structured_output.return_value.invoke
                        invoke.return_value = CitedAnswer(answer="The operations lead.", sources=[source["reference"]])
                        answer = drift.drift_answer(question, 4, exploration=False)
                    reports.assert_not_called()
                    retrieve.assert_called_once()
                    self.assertEqual(retrieve.call_args.args[0], question)
                    if empty_local:
                        vector.assert_called_once_with(question, 3, seed_only=True)
                    else:
                        vector.assert_not_called()
                    model.assert_called_once_with(max_tokens=drift.global_graph.REDUCE_OUTPUT_TOKENS)
                    self.assertEqual(invoke.call_args.args[0], [("system", drift.ANSWER_PROMPT),
                                     ("human", f"Question: {question}\n{''.join(evidence['context'])}")])
                finally:
                    evaluation_evidence.reset(token)
                self.assertEqual(evidence["retrieved_sources"], ["a.md"])
                self.assertEqual(answer["sources"], [source])
                self.assertEqual(answer["calls"], {"llm": 1, "vector_searches": 1 + empty_local, "graph_queries": 3})
                stats = answer["drift_retrieval"]
                self.assertFalse(stats["exploration"])
                self.assertEqual([stats[key] for key in ("selection_calls", "primer_calls", "refinement_calls")], [0, 0, 0])
                self.assertEqual(stats["final_calls"], 1)
                self.assertEqual(stats["steps"][0]["vector_fallback"], empty_local)


class HybridTests(unittest.TestCase):
    def test_uses_both_branches_and_deduplicates_before_single_answer(self):
        source = {"source": "a.md", "chunk": 1, "reference": "a.md#1", "snippet": "Shared original fact"}
        alias = {**source, "chunk": 0, "reference": "a.md#0"}
        other = {"source": "b.md", "chunk": 0, "reference": "b.md#0", "snippet": "Another original fact"}
        report = {"id": "report", "title": "Scope", "summary": "Overview", "sources": [alias, other]}
        mapped = {"report": MapAnswer(answer="Overview", sources=[alias["reference"], other["reference"]], score=90)}
        passages = ["[a.md#0] Shared original fact", "[b.md#0] Another original fact"]

        def find(_, seed_only, passages):
            self.assertTrue(seed_only)
            passages.append((source, source["snippet"]))
            return SimpleNamespace(calls={"llm": 0, "graph_queries": 3, "vector_searches": 1})

        evidence = {}
        token = evaluation_evidence.set(evidence)
        try:
            with TemporaryDirectory() as path:
                root = Path(path)
                (root / "community-reports.sqlite3").touch()
                with (patch.object(hybrid, "get_settings", return_value=SimpleNamespace(extraction_cache_dir=root)),
                      patch.object(hybrid, "retrieve_local", side_effect=find),
                      patch.object(hybrid.graph_store, "read_community_reports", return_value=[report]),
                      patch.object(hybrid.global_graph, "select_reports", return_value=[report]),
                      patch.object(hybrid.global_graph, "map_reports", return_value=mapped),
                      patch.object(hybrid.global_graph, "count_tokens", side_effect=len),
                      patch.object(hybrid, "original_report_evidence", return_value=passages),
                      patch.object(drift, "count_tokens", side_effect=len),
                      patch.object(drift, "chat_model") as model):
                    invoke = model.return_value.with_structured_output.return_value.invoke
                    invoke.return_value = CitedAnswer(answer="Grounded answer", sources=["a.md#1", "b.md#0"])
                    answer = hybrid.hybrid_answer("Question", 4)
                    invoke.assert_called_once()
        finally:
            evaluation_evidence.reset(token)
        self.assertEqual(answer["hybrid_modes"], ["local-graph", "global-graph"])
        self.assertEqual(answer["calls"], {"llm": 3, "graph_queries": 9, "vector_searches": 1})
        self.assertEqual(evidence["retrieved_sources"], ["a.md", "b.md"])
        self.assertIsNone(evidence["ranked_sources"])
        self.assertEqual(len(evidence["context"]), 2)
        self.assertNotIn("Overview", "".join(evidence["context"]))
