import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.documents import Document

from app import extraction, graph, graph_seed, local_graph, main, rag
from app.config import Settings
from app.graph_seed import Evidence
from app.local_graph import Candidate, Fact, LocalContext, checked_proof, pack_facts

ROOT = Path(__file__).resolve().parents[2]


class LocalGraphTests(unittest.TestCase):
    def test_budget_retains_only_facts_with_real_sources_and_complete_endpoints(self):
        candidates = {
            "vendor": Candidate({"id": "vendor", "label": "Vendor", "name": "Blue"}, [], local_graph.SEED_GRAPH, 1),
            "p": Candidate({"id": "p", "label": "Project", "name": "Red"}, [], local_graph.SEED_GRAPH, .8),
            "person": Candidate({"id": "person", "label": "Person", "name": "Kelly"}, [], local_graph.SEED_GRAPH, .6),
        }
        proof = [Evidence("net.md", "Blue supplies Red.", "first")]
        second = [Evidence("roles.md", "Kelly leads Red.", "second")]
        chunks = {
            "first": {"source": "net.md", "chunk": 0, "text": "Blue supplies Red.", "dataset": graph_seed.DATASET},
            "second": {"source": "roles.md", "chunk": 1, "text": "Kelly leads Red." + " extra" * 1000, "dataset": graph_seed.DATASET},
        }
        facts = [Fact(1, "vendor", "SUPPLIES", "p", "Blue -SUPPLIES-> Red", proof),
                 Fact(.5, "person", "LEADS", "p", "Kelly -LEADS-> Red", second)]
        result = LocalContext("", [], {"nodes": [], "edges": []}, {"token_budget_limited": False}, {})
        with patch.object(local_graph, "count_tokens", side_effect=lambda text: len(text.split())):
            pack_facts(facts, candidates, chunks, 256, result)
        self.assertEqual([source["reference"] for source in result.sources], ["net.md#0"])
        self.assertEqual({node["id"] for node in result.subgraph["nodes"]}, {"vendor", "p"})
        self.assertEqual(result.subgraph["edges"], [{"start": "vendor", "kind": "SUPPLIES", "end": "p"}])
        self.assertIn("Blue supplies Red.", result.context)
        self.assertTrue(result.retrieval["token_budget_limited"])
        self.assertEqual(checked_proof(proof, local_graph.UPLOAD_GRAPH, chunks), [])
        self.assertEqual(checked_proof([Evidence("net.md", "fabrication", "first")], local_graph.SEED_GRAPH, chunks), [])

    def test_stream_includes_graph_in_sources_event_with_existing_done_event(self):
        subgraph = {"nodes": [{"id": "a", "label": "Project", "name": "Atlas"}], "edges": []}
        local = LocalContext("", [], subgraph, {"used_nodes": 1}, {})
        with TestClient(main.app) as client, patch("app.chat.retrieve_local", return_value=local):
            result = client.post("/api/chat/stream", json={"question": "Where is Atlas?", "mode": "local-graph"})
        self.assertEqual(result.status_code, 200)
        self.assertIn('"subgraph"', result.text)
        self.assertIn('"name": "Atlas"', result.text)
        self.assertIn('"type": "done"', result.text)


@unittest.skipUnless(os.getenv("TEST_NEO4J_LOCAL_URI") and os.getenv("TEST_NEO4J_DISPOSABLE") == "yes",
                     "Requires a disposable Neo4j instance.")
class LocalGraphIntegration(unittest.TestCase):
    def test_vector_index_neighbors_context_and_dataset_isolation(self):
        from types import SimpleNamespace

        settings = Settings(neo4j_uri=os.environ["TEST_NEO4J_LOCAL_URI"])
        text = "Acme supplies Orion. Kelly leads Orion. Kelly works in Engineering."
        upload_text = "Unrelated upload project."
        raw = extraction.Extraction(entities=[
            extraction.Entity(label="Vendor", name="Acme", description="Supplier.", quote="Acme supplies Orion."),
            extraction.Entity(label="Project", name="Orion", description="Internal project.", quote="Acme supplies Orion."),
            extraction.Entity(label="Person", name="Kelly", description="Project lead.", quote="Kelly leads Orion."),
            extraction.Entity(label="Department", name="Engineering", description="Engineering unit.", quote="Kelly works in Engineering."),
        ], relationships=[
            extraction.Relationship(kind="SUPPLIES", start=0, end=1, quote="Acme supplies Orion."),
            extraction.Relationship(kind="LEADS", start=2, end=1, quote="Kelly leads Orion."),
            extraction.Relationship(kind="WORKS_IN", start=2, end=3, quote="Kelly works in Engineering."),
        ])
        upload = extraction.Extraction(entities=[
            extraction.Entity(label="Project", name="Unrelated", description="Upload project.", quote=upload_text),
        ], relationships=[])
        docs = [Document(page_content=text, metadata={"source": "fixture.md", "chunk": 0, "document_id": "fixture"})]
        uploads = [Document(page_content=upload_text, metadata={"source": "uploads/fixture/extra.md", "chunk": 0, "document_id": "fixture"})]
        def vector(text):
            first = 1.0 if text.startswith(("Acme", "Who")) else 0.0
            return [first, 1.0 - first] + [0.0] * 1534
        embedder = SimpleNamespace(embed_documents=lambda texts: [vector(text) for text in texts], embed_query=vector)
        def run(source, chunk_id, raw):
            return extraction.ExtractionRun(source=source, chunk=0, chunk_id=chunk_id, tokens=10, model="fixture",
                                            mode="schema", raw=raw, accepted=raw, issues=[], usage={}, seconds=0)
        from hashlib import sha256
        manifest = {"fingerprint": sha256(b"seed-fixture").hexdigest()}
        with (
            patch.object(graph, "get_settings", return_value=settings),
            patch.object(local_graph, "seed_manifest", return_value=manifest),
            patch.object(local_graph, "embeddings", return_value=embedder),
            patch.object(rag, "embeddings", return_value=embedder),
            patch.object(local_graph, "count_tokens", side_effect=lambda text: len(text.split())),
        ):
            extraction.publish([run("fixture.md", "seed-fixture", raw)], docs, ["seed-fixture"])
            graph_seed.sync_upload(uploads, ["upload-fixture"])
            extraction.publish([run("uploads/fixture/extra.md", "upload-fixture", upload)], uploads, ["upload-fixture"],
                               dataset=local_graph.UPLOAD_GRAPH, document_id="fixture")
            self.assertEqual(local_graph.local_status(), {"ready": True, "uploads_ready": True})
            result = local_graph.retrieve_local("Who works with Acme?", seed_only=True, top_k=1)
            self.assertEqual(result.retrieval["anchors"], 1)
            self.assertEqual({edge["kind"] for edge in result.subgraph["edges"]}, {"SUPPLIES", "LEADS", "WORKS_IN"})
            self.assertEqual([source["source"] for source in result.sources], ["fixture.md"])
            self.assertIn("Kelly works in Engineering.", result.context)
            combined = local_graph.retrieve_local("Who works with Acme?", top_k=16)
            self.assertIn("uploads/fixture/extra.md", {source["source"] for source in combined.sources})
