import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import communities
from app.config import Settings
from app.graph_store import EntityNode, Evidence


class CommunityTests(unittest.TestCase):
    def test_original_global_evidence_requires_a_matching_report_input_and_citation(self):
        reference = "source.md#0"
        used = Evidence("source.md", "A leads Atlas.", "id")
        unselected = Evidence("source.md", "B leads Beacon.", "id")
        proof = {"id": {"source": used.source, "reference": reference, "chunk": 0, "snippet": used.quote}}
        item = communities.Community("a", 0, None, ("a",), isolated=True)
        nodes = {"a": EntityNode("Person", "A", ["A person"], [used]),
                 "b": EntityNode("Person", "B", ["A person"], [unselected])}
        report = communities.CommunityReport(title="Title", summary="Summary", sources=[reference])
        layout = [{"id": item.id, "level": item.level, "parent": item.parent, "members": ["a"],
                   "isolated": True, "title": report.title, "summary": report.summary, "chunks": ["id"]}]
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(communities, "get_settings", return_value=Settings(extraction_cache_dir=Path(temp))),
              patch.object(communities.graph_store, "read_seed_report_layout", return_value=("snapshot", layout)),
              patch.object(communities.graph_store, "read_community_graph", return_value=("snapshot", nodes, {}, proof)),
              patch.object(communities, "request_report", return_value=(report, 1))):
            context, refs, _, _ = communities.report_context(item, nodes, {}, proof, [], {}, communities.REPORT_BUDGET)
            communities.cached_report(context, refs, communities.REPORT_BUDGET)
            self.assertEqual(communities.original_report_evidence({"a": [reference]}), [f"[{reference}] {used.quote}"])
            self.assertIsNone(communities.original_report_evidence({"a": ["other.md#0"]}))
            layout[0]["summary"] = "Unproven persisted output"
            self.assertIsNone(communities.original_report_evidence({"a": [reference]}))

    def test_original_passage_admits_unextracted_facts_once_and_keeps_budget(self):
        reference = "access.md#0"
        quote = "Temporary Access Policy applies to staff."
        text = quote + " Access lasts 30 days. Request renewal 5 days before expiry."
        proof = Evidence("access.md", quote, "id")
        nodes = {"a": EntityNode("Policy", "Temporary access", ["Access terms"], [proof]),
                 "b": EntityNode("Limit", "Term", ["Term records"], [proof])}
        sources = {"id": {"source": proof.source, "reference": reference, "chunk": 0, "snippet": quote, "text": text}}
        item = communities.Community("community", 0, None, ("a", "b"))
        before, _, _, _ = communities.report_context(item, nodes, {}, sources, [], {}, 2400, False)
        after, refs, _, _ = communities.report_context(item, nodes, {}, sources, [], {}, 2400)
        self.assertNotIn("30 days", before)
        self.assertEqual(after.count("30 days"), 1)
        self.assertIn("5 days before expiry", after)
        self.assertEqual(refs, {reference})
        self.assertLessEqual(communities.rag.count_tokens(after), 2400)
        self.assertNotEqual(communities.report_cache_key(after, 2400), communities.report_cache_key(after, 2400, False))

    def test_partition_is_deterministic_covers_components_and_uses_weighted_relations(self):
        nodes = {name: EntityNode("Person", name) for name in "abcdefghijk"}
        edges = {}
        for clique in ("abcd", "efgh"):
            for index, start in enumerate(clique):
                for end in clique[index + 1:]:
                    edges[start, "CONNECTS", end] = []
        edges["d", "CONNECTS", "e"] = []
        edges["a", "CONNECTS", "b"] = [Evidence("source.md", "Two quotes", "a")] * 2
        edges["b", "CONNECTS", "a"] = []
        edges["a", "ANOTHER", "b"] = []
        edges["i", "CONNECTS", "j"] = []

        for algorithm in ("leiden", "louvain"):
            with self.subTest(algorithm=algorithm):
                detected, stats = communities.detect_communities(nodes, edges, algorithm=algorithm)
                shuffled = communities.detect_communities(
                    dict(reversed(list(nodes.items()))), dict(reversed(list(edges.items()))), algorithm=algorithm
                )[0]
                self.assertEqual(detected, shuffled)
                top_level = communities.select_communities(detected)
                self.assertEqual({item.members for item in top_level},
                                 {tuple("abcd"), tuple("efgh"), tuple("ij"), ("k",)})
                self.assertEqual([item.members for item in detected if item.isolated], [("k",)])
                self.assertEqual((stats["nodes"], stats["edges"], stats["isolates"], stats["components"]),
                                 (11, 16, 1, 3))
                # Inside weights are 8, 6, 1 and 0, connected to one boundary edge.
                expected = sum(internal / 16 - (degree / 32) ** 2 for internal, degree in ((8, 17), (6, 13), (1, 2)))
                self.assertAlmostEqual(stats["levels"][0]["modularity"], expected)

    def test_hierarchy_keeps_terminal_branches_without_duplicating_members(self):
        nodes = {str(i): EntityNode("Person", str(i)) for i in range(19)}
        edges = {(str(i), "CONNECTS", str((i + 1) % 16)): [] for i in range(16)}
        edges["16", "CONNECTS", "17"] = []
        detected, stats = communities.detect_communities(nodes, edges, max_cluster_size=3)
        by_id = {item.id: item for item in detected}
        self.assertGreater(stats["depth"], 0)
        self.assertIn(("16", "17"), [item.members for item in communities.select_communities(detected, stats["depth"])])
        for item in detected:
            if item.parent:
                parent = by_id[item.parent]
                self.assertEqual(parent.level + 1, item.level)
                self.assertLess(set(item.members), set(parent.members))
        for level in range(stats["depth"] + 2):
            cut = communities.select_communities(detected, level)
            self.assertEqual(sorted(member for item in cut for member in item.members), sorted(nodes))

    def test_rollup_keeps_child_citations_and_boundary_relations(self):
        source = Evidence("document.md", "A connects B.", "id")
        proof = {source.chunk_id: {"source": source.source, "reference": "document.md#0", "chunk": 0, "snippet": source.quote}}
        nodes = {"a": EntityNode("Person", "A", ["long " * 30], [source]),
                 "b": EntityNode("Person", "B", ["long " * 30], [source])}
        children = [communities.Community("a", 1, "parent", ("a",)),
                    communities.Community("b", 1, "parent", ("b",))]
        parent = communities.Community("parent", 0, None, ("a", "b"))
        reports = {"a": communities.CommunityReport(title="A", summary="Report A", sources=["document.md#0"]),
                   "b": communities.CommunityReport(title="B", summary="Report B", sources=["document.md#0"])}
        edges = {("a", "CONNECTS", "b"): [source, Evidence("missing.md", "Fabricated quote", "bad")]}
        with patch.object(communities.rag, "count_tokens", side_effect=lambda value: len(value.split())):
            context, refs, omitted, rollup = communities.report_context(parent, nodes, edges, proof, children, reports, 27)
            self.assertIn("Child report: A", context)
            self.assertIn("Child report: B", context)
            self.assertIn("A -CONNECTS-> B", context)
            self.assertNotIn("Fabricated quote", context)
            self.assertEqual(refs, {"document.md#0"})
            self.assertTrue(rollup)
            self.assertEqual(omitted, 0)
            self.assertLessEqual(len(context.split()), 27)
            context, refs, omitted, rollup = communities.report_context(children[0], nodes, edges, proof, [], {}, 15)
            self.assertIn("Boundary relationship", context)
            self.assertLessEqual(len(context.split()), 15)
            self.assertEqual((refs, omitted, rollup), ({"document.md#0"}, 1, False))

    def test_report_cache_reuses_verified_sources_and_rejects_fabrications(self):
        refs = {"source.md#0"}
        with tempfile.TemporaryDirectory() as temp, patch.object(
            communities, "get_settings", return_value=Settings(extraction_cache_dir=Path(temp))
        ), patch.object(communities.rag, "chat_model") as model:
            invoke = model.return_value.with_structured_output.return_value.invoke
            invoke.return_value = communities.CommunityReport(
                title="A title", summary="Original cited summary", sources=["source.md#0", "source.md#0"]
            )
            reply, usage, calls = communities.cached_report("Context", refs, 2400)
            self.assertEqual(calls, 1)
            self.assertIsNone(usage)
            self.assertEqual(reply.sources, ["source.md#0"])
            self.assertEqual(communities.cached_report("Context", refs, 2400), (reply, usage, 0))
            invoke.assert_called_once()
            invoke.return_value = communities.CommunityReport(
                title="A title", summary="Unsupported summary", sources=["source.md#999"]
            )
            with self.assertRaisesRegex(ValueError, "invalid references"):
                communities.cached_report("Changed context", refs, 2400)
            invoke.return_value = reply
            self.assertEqual(communities.cached_report("Changed context", refs, 2400)[2], 1)

    def test_oversized_leaf_keeps_an_exact_quote_and_missing_proofs_fail_fast(self):
        first = Evidence("doc.md", "A leads Atlas.", "one")
        second = Evidence("doc.md", "A leads Beacon.", "two")
        proofs = {first.chunk_id: {"source": "doc.md", "reference": "doc.md#0", "chunk": 0, "snippet": first.quote},
                  second.chunk_id: {"source": "doc.md", "reference": "doc.md#1", "chunk": 1, "snippet": second.quote}}
        item = communities.Community("a", 0, None, ("a",), isolated=True)
        nodes = {"a": EntityNode("Person", "A", ["description " * 20], [first, second])}
        with (patch.object(communities.rag, "count_tokens", side_effect=lambda value: len(value.split())),
              patch.object(communities, "cached_report") as call):
            context, refs, omitted, rollup = communities.report_context(item, nodes, {}, proofs, [], {}, 8)
            self.assertEqual(context, "Person A\n[doc.md#0] A leads Atlas.")
            self.assertEqual((refs, omitted, rollup), ({"doc.md#0"}, 2, False))
            with self.assertRaisesRegex(ValueError, "no verified evidence"):
                communities.summarize_communities([item], nodes, {}, {}, report_budget=8)
            call.assert_not_called()

    def test_report_retries_with_short_ids_and_restores_exact_sources(self):
        with patch.object(communities.rag, "chat_model") as model:
            invoke = model.return_value.with_structured_output.return_value.invoke
            invoke.side_effect = [
                communities.CommunityReport(title="Title", summary="Claim", sources=["other.md#9"]),
                communities.CommunityReport(title="Title", summary="Claim [S1]", sources=["[S1]"]),
            ]
            report, calls = communities.request_report("[notes.md#3] Quoted fact", {"notes.md#3"})
            self.assertEqual(calls, 2)
            self.assertEqual(report.sources, ["notes.md#3"])
            self.assertEqual(report.summary, "Claim [notes.md#3]")
            self.assertEqual(invoke.call_args.args[0][1][1], "[S1] Quoted fact")


if __name__ == "__main__":
    unittest.main()
