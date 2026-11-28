import unittest

from app.benchmark import context_change, graph_metrics, matched_deltas
from app.extraction import Entity, Extraction, ExtractionRun, Relationship, build_graph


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
    def test_dedup_uses_the_same_business_graph_and_preserves_proof_identities(self):
        runs = [
            extraction("one", "Project Atlas", "ClearID"),
            extraction("two", "Project Atlas", "ClearID"),
            extraction("three", "Project Atlas Archive", "ClearID Audit"),
        ]
        before_nodes, before_edges, _ = build_graph(runs, deduplicate=False)
        after_nodes, after_edges, _ = build_graph(runs, deduplicate=True)
        before, after = graph_metrics(before_nodes, before_edges), graph_metrics(after_nodes, after_edges)
        self.assertEqual((before["nodes"], before["edges"]), (9, 3))
        self.assertEqual((after["nodes"], after["edges"]), (5, 2))
        self.assertEqual((before["largest_component"], after["largest_component"]), (2, 2))
        self.assertEqual((before["isolated"], after["isolated"]), (3, 1))
        self.assertEqual(after["single_chunk"], 2)
        self.assertEqual(before["distinct_entity_proofs"], after["distinct_entity_proofs"])
        self.assertEqual(before["distinct_relationship_proofs"], after["distinct_relationship_proofs"])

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
