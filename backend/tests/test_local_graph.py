import asyncio
import os
import unittest
from hashlib import sha256
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from langchain_core.documents import Document

from app import chat, extraction, graph_store, local_graph, main, rag
from app.config import Settings
from app.contracts import evaluation_evidence
from app.graph_store import Evidence
from app.local_graph import Candidate, LocalContext, build_context, select_proof


class LocalGraphTests(unittest.TestCase):
    def test_misaligned_stored_evidence_never_pairs_a_quote_with_another_chunk(self):
        row = {"evidence_sources": ["one.md", "two.md"], "quotes": ["Second fact."], "chunk_ids": ["one", "two"]}
        self.assertEqual(local_graph.evidence_rows(row), [])
        row["quotes"] = ["First fact.", "Second fact."]
        self.assertEqual(local_graph.evidence_rows(row),
                         [Evidence("one.md", "First fact.", "one"), Evidence("two.md", "Second fact.", "two")])

    def test_best_same_hop_parent_and_node_cap_use_the_selected_score(self):
        dataset = graph_store.EXTRACTED_SEED
        row = {"proof": {}, "label": "Project", "name": "Candidate", "dataset": dataset}
        session = Mock()
        session.run.return_value = [
            {"origin": "a", "neighbors": [dict(row, id="direct", relevance=.8), dict(row, id="bridge", relevance=.5)]},
            {"origin": "b", "neighbors": [dict(row, id="bridge", relevance=.5)]},
        ]
        for alpha, selected, score in [(0, "bridge", .85), (.5, "bridge", .675), (1, "direct", .8)]:
            nodes = {"a": Candidate("Vendor", "A", dataset, .1, []), "b": Candidate("Vendor", "B", dataset, 1, [])}
            metrics = {}
            with patch.object(local_graph, "MAX_NODES", 3):
                local_graph.expand(session, nodes, [1., 0.], [dataset], 1, alpha, metrics)
            self.assertEqual(list(nodes), ["a", "b", selected])
            self.assertAlmostEqual(nodes[selected].score, score)
            self.assertTrue(metrics["node_limited"])
            self.assertEqual(metrics["frontier_sizes"], [2, 1])

    def test_budget_retains_only_facts_with_real_sources_and_complete_endpoints(self):
        dataset = graph_store.EXTRACTED_SEED
        proof = [Evidence("net.md", "Blue supplies Red.", "first")]
        second = [Evidence("roles.md", "Kelly leads Red.", "second")]
        candidates = {
            "vendor": Candidate("Vendor", "Blue", dataset, 1, []),
            "p": Candidate("Project", "Red", dataset, .8, []),
            "person": Candidate("Person", "Kelly", dataset, .6, []),
        }
        chunks = {
            ("first", "net.md"): {"chunk": 0, "reference": "net.md#0", "text": "Blue supplies Red.", "dataset": graph_store.SEED_DATASET},
            ("second", "roles.md"): {"chunk": 1, "reference": "roles.md#1", "text": "Kelly leads Red." + " extra" * 1000, "dataset": graph_store.SEED_DATASET},
        }
        links = {("person", "LEADS", "p"): second, ("vendor", "SUPPLIES", "p"): proof}
        retrieval = {"token_budget_limited": False, "ranked_edges": 0, "ranked_nodes": 0}
        with patch.object(local_graph, "count_tokens", side_effect=lambda text: len(text.split())) as count:
            context, sources, subgraph = build_context(candidates, links, chunks, 256, retrieval, compact=False)
        self.assertEqual(count.call_count, 2)
        self.assertEqual([source["reference"] for source in sources], ["net.md#0"])
        self.assertEqual([node["id"] for node in subgraph["nodes"]], ["vendor", "p"])
        self.assertEqual(subgraph["edges"], [{"start": "vendor", "kind": "SUPPLIES", "end": "p"}])
        self.assertIn("Blue supplies Red.", context)
        self.assertEqual(retrieval["context_tokens"], len(context.split()))
        self.assertEqual(retrieval["ranked_edges"], 2)
        self.assertTrue(retrieval["token_budget_limited"])
        self.assertIsNone(select_proof(proof, graph_store.EXTRACTED_UPLOADS, chunks, {}))
        self.assertIsNone(select_proof([Evidence("net.md", "fabrication", "first")], dataset, chunks, {}))
        self.assertEqual(select_proof(proof + second, dataset, chunks, {("second", "roles.md"): {}}), second[0])

    def test_two_hop_bridge_can_outrank_a_semantic_distractor_in_a_tight_context(self):
        dataset = graph_store.EXTRACTED_SEED
        base = {"label": "Project", "dataset": dataset, "proof": {}}
        noise = "Beta is a separate project."
        support = "Morgan leads Cedar."
        proof = {"evidence_sources": ["notes.md"], "quotes": [noise], "chunk_ids": ["noise"]}
        steps = [[{"origin": "a", "neighbors": [dict(base, id="bridge", name="Cedar", relevance=.5)]},
                  {"origin": "b", "neighbors": [dict(base, id="decoy", name="Beta", relevance=.8, proof=proof)]}],
                 [{"origin": "bridge", "neighbors": [dict(base, id="answer", name="Morgan", label="Person", relevance=.6)]}]]
        chunks = {}
        for index, (identity, text) in enumerate([("noise", noise), ("hit", support)]):
            chunks[identity, "notes.md"] = {"chunk": index, "dataset": graph_store.SEED_DATASET,
                                            "reference": f"notes.md#{index}", "text": text + " padding" * 50}
        link = ("answer", "LEADS", "bridge")
        for alpha, expected_source in [(1., "notes.md#0"), (.5, "notes.md#1")]:
            nodes = {"a": Candidate("Vendor", "A", dataset, 1, []), "b": Candidate("Vendor", "B", dataset, .1, [])}
            metrics = {"ranked_nodes": 0, "ranked_edges": 0}
            session = Mock()
            session.run.side_effect = steps
            local_graph.expand(session, nodes, [1., 0.], [dataset], 2, alpha, metrics)
            self.assertIn("answer", nodes)
            with patch.object(local_graph, "count_tokens", side_effect=lambda text: len(text.split())):
                context, sources, _ = build_context(nodes, {link: [Evidence("notes.md", support, "hit")]},
                                                    chunks, 90, metrics, compact=False)
            self.assertEqual([source["reference"] for source in sources], [expected_source])
            self.assertEqual(support in context, alpha == .5)

    def test_ranked_facts_keep_edges_first_on_equal_scores(self):
        dataset = graph_store.EXTRACTED_SEED
        proof = [Evidence("net.md", "Blue supplies Red.", "first")]
        nodes = {
            "vendor": Candidate("Vendor", "Blue", dataset, 1, proof),
            "project": Candidate("Project", "Red", dataset, 1, proof),
        }
        supplier = ("vendor", "SUPPLIES", "project")
        edges = {("project", "SUPPLIES", "vendor"): proof, supplier: proof}
        self.assertEqual(local_graph.ranked_facts(nodes, edges), [("project", "SUPPLIES", "vendor"), supplier, "project", "vendor"])

    def test_compact_evidence_shares_paragraphs_and_keeps_each_distinct_proof(self):
        source = "plan.md"
        paragraph = "Morgan leads Cedar. The rollout starts on Tuesday."
        other = "The handover needs written approval."
        text = f"An unrelated introduction.\n\n{paragraph}\n\n{other}"
        scope = graph_store.EXTRACTED_SEED
        lead = Evidence(source, "Morgan leads Cedar.", "c")
        proof = Evidence(source, "written approval", "c")
        nodes = {"p": Candidate("Person", "Morgan", scope, 1, [lead]),
                 "project": Candidate("Project", "Cedar", scope, .8, [proof])}
        edges = {("p", "LEADS", "project"): [lead]}
        chunks = {("c", source): {"dataset": graph_store.SEED_DATASET, "text": text,
                                  "chunk": 3, "reference": "plan.md#graph-1300-130:3"}}
        stats = {"ranked_nodes": 0, "ranked_edges": 0}
        evidence = {}
        token = evaluation_evidence.set(evidence)
        self.addCleanup(evaluation_evidence.reset, token)
        context, sources, graph = build_context(nodes, edges, chunks, 3000, stats, compact=True, seed_only=True)
        self.assertEqual(context.split("\n", 1)[1], "".join(evidence["context"]).lstrip("\n"))
        self.assertEqual(evidence["ranked_sources"], [source])
        self.assertEqual(context.count(paragraph), 1)
        self.assertEqual(context.count(other), 1)
        self.assertNotIn("unrelated introduction", context)
        self.assertEqual(sources[0]["snippet"], paragraph)
        self.assertEqual(len(sources), 1)
        self.assertEqual(len(graph["edges"]), 1)
        long_text = "prologue " * 80 + other
        self.assertEqual(local_graph.evidence_passage(long_text, other), other)

    def test_shared_chunk_keeps_the_owner_named_in_each_proof(self):
        scope = graph_store.EXTRACTED_SEED
        text = "Morgan leads Cedar."
        chunks = {}
        nodes = {}
        for source in ["b.md", "a.md"]:
            chunks["shared", source] = {"dataset": graph_store.SEED_DATASET, "text": text,
                                        "chunk": 0, "reference": source + "#0"}
            nodes[source] = Candidate("Project", "Cedar", scope, 1, [Evidence(source, text, "shared")])
        nodes["orphan"] = Candidate("Project", "Unverified", scope, 1, [Evidence("missing.md", text, "shared")])
        for compact in (True, False):
            stats = {"ranked_nodes": 0, "ranked_edges": 0}
            context, sources, graph = build_context(nodes, {}, chunks, 3000, stats, compact)
            self.assertEqual([source["reference"] for source in sources], ["a.md#0", "b.md#0"])
            self.assertEqual([node["id"] for node in graph["nodes"]], ["a.md", "b.md"])
            self.assertNotIn("Unverified", context)

    def test_stream_includes_graph_in_sources_event_with_existing_done_event(self):
        subgraph = {"nodes": [{"id": "a", "label": "Project", "name": "Atlas"}], "edges": []}
        local = LocalContext("Atlas is a project.", [], subgraph, {"used_nodes": 1}, {"graph_queries": 2})
        async def token_stream(inputs):
            yield "Atlas is a project."
        with (TestClient(main.app) as client, patch("app.chat.retrieve_local", return_value=local),
              patch("app.chat.answer_chain", return_value=Mock(astream=token_stream))):
            result = client.post("/api/chat/stream", json={"question": "Where is Atlas?", "mode": "local-graph"})
        self.assertEqual(result.status_code, 200)
        self.assertIn('"subgraph"', result.text)
        self.assertIn('"name": "Atlas"', result.text)
        self.assertIn('"type": "done"', result.text)

    def test_upload_only_readiness_skips_seed_manifest_and_unused_indexes(self):
        session = Mock()
        state = Mock(single=Mock(return_value={"seed_nodes": False, "uploads": True}))
        indexes = [{"name": graph_store.INDEXES[graph_store.EXTRACTED_UPLOADS]}]
        session.run.side_effect = [state, state, indexes]
        with patch.object(local_graph, "seed_fingerprint") as seed_fingerprint:
            self.assertEqual(local_graph.ready_datasets(session, "fixture", seed_only=True), [])
            session.run.assert_called_once()
            self.assertEqual(local_graph.ready_datasets(session, "fixture"), [graph_store.EXTRACTED_UPLOADS])
        seed_fingerprint.assert_not_called()


class LocalGraphStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_stopping_graph_response_closes_its_answer_stream(self):
        closed = []

        async def tokens(inputs):
            try:
                yield "Partial answer"
                await asyncio.Event().wait()
            finally:
                closed.append(True)

        local = LocalContext("facts", [], {"nodes": [], "edges": []}, {}, {"graph_queries": 2})
        with (patch.object(chat, "retrieve_local", return_value=local),
              patch.object(chat, "answer_chain", return_value=Mock(astream=tokens)),
              patch.object(chat, "client") as qdrant):
            stream = chat.stream_answer("Who leads Atlas?", 4, "local-graph")
            self.assertEqual((await anext(stream))["type"], "sources")
            self.assertEqual((await anext(stream))["text"], "Partial answer")
            await stream.aclose()
            qdrant.assert_not_called()
        self.assertEqual(closed, [True])


@unittest.skipUnless(os.getenv("TEST_NEO4J_LOCAL_URI") and os.getenv("TEST_NEO4J_DISPOSABLE") == "yes",
                     "Requires a disposable Neo4j instance.")
class LocalGraphIntegration(unittest.TestCase):
    def test_semantic_limit_visited_parallel_links_and_induced_edges(self):
        settings = Settings(neo4j_uri=os.environ["TEST_NEO4J_LOCAL_URI"])
        scope = graph_store.EXTRACTED_UPLOADS
        # A second valid link kind between the same endpoint types exercises a topology
        # absent from the current seed ontology. It must not consume a neighbor slot.
        with (patch.object(graph_store, "get_settings", return_value=settings),
              graph_store.graph_driver() as driver, graph_store.graph_session(driver) as session):
            with session.begin_transaction() as tx:
                # All fixture writes roll back, even when another integration suite uses this database.
                tx.run("""
                    CREATE (v:Entity {type:'Vendor', id:'control-v', name:'Anchor', upload_embedding:[1.0,0.0]}),
                           (d:Entity {type:'Department', id:'control-d', name:'Co-anchor', upload_embedding:[1.0,0.0]}),
                           (d)-[:RELATES_TO {kind:'OWNS_CONTRACT', dataset:$scope}]->(v)
                    WITH v, d
                    UNWIND $projects AS project
                    CREATE (p:Entity {type:'Project', id:project.id, name:project.id, upload_embedding:project.vector}),
                           (v)-[:RELATES_TO {kind:'SUPPLIES', dataset:$scope}]->(p)
                    SET v.dataset=$scope, v.upload_document_id='owner',
                        d.dataset=$scope, d.upload_document_id='owner',
                        p.dataset=$scope, p.upload_document_id=project.owner
                """, projects=[
                    {"id":"a-low", "vector":[-1., 0.], "owner":"owner"},
                    {"id":"z-best", "vector":[1., 0.], "owner":"owner"},
                    {"id":"z-second", "vector":[.8, .6], "owner":"owner"},
                    {"id":"foreign", "vector":[1., 0.], "owner":"other"},
                    {"id":"missing", "vector":None, "owner":"owner"},
                    {"id":"zero", "vector":[0., 0.], "owner":"owner"},
                    {"id":"short", "vector":[1.], "owner":"owner"},
                    {"id":"text", "vector":"no vector", "owner":"owner"},
                    {"id":"nan", "vector":[float("nan"), 0.], "owner":"owner"},
                    {"id":"infinite", "vector":[float("inf"), 0.], "owner":"owner"},
                    {"id":"underflow", "vector":[1e-300, 0.], "owner":"owner"},
                ], scope=scope).consume()
                tx.run("""
                    MATCH (v:Entity {type:'Vendor', id:'control-v'}), (p:Entity {type:'Project', id:'z-best'})
                    CREATE (v)-[r:RELATES_TO {kind:'MANAGES', dataset:$scope}]->(p)
                    SET r.evidence_sources=['proof.md'], r.chunk_ids=['own'], r.quotes=['Second kind.']
                    WITH v
                    MATCH (v)-[link]-() SET link.dataset=$scope
                """, scope=scope).consume()
                # The driver accepts Query(timeout=...) on auto-commit sessions only.
                session_in_tx = Mock()
                session_in_tx.run.side_effect = lambda query, **params: tx.run(str(query), **params)
                nodes = {"control-v": Candidate("Vendor", "Anchor", scope, 1., []),
                         "control-d": Candidate("Department", "Co-anchor", scope, .75, [])}
                metrics = {}
                all_valid = nodes.copy()
                local_graph.expand(session_in_tx, all_valid, [1., 0.], [scope], 1, .5, metrics)
                self.assertEqual(set(all_valid) - set(nodes), {"z-best", "z-second", "a-low"})
                with patch.object(local_graph, "MAX_NEIGHBORS", 2):
                    local_graph.expand(session_in_tx, nodes, [1., 0.], [scope], 1, .5, metrics)
                self.assertEqual(list(nodes), ["control-v", "control-d", "z-best", "z-second"])
                self.assertEqual(metrics["frontier_sizes"], [2, 2])
                self.assertTrue(metrics["neighbor_limited"])
                self.assertAlmostEqual(nodes["z-second"].score, (.9 + .85) / 2, places=5)

                edges = local_graph.induced_edges(session_in_tx, nodes, [scope], metrics)
                self.assertIn(("control-d", "OWNS_CONTRACT", "control-v"), edges)  # two original anchors
                self.assertIn(("control-v", "SUPPLIES", "z-second"), edges)
                self.assertIn(("control-v", "SUPPLIES", "z-best"), edges)
                self.assertEqual(edges["control-v", "MANAGES", "z-best"], [Evidence("proof.md", "Second kind.", "own")])
                with patch.object(local_graph, "MAX_EDGES", 1):
                    limited = local_graph.induced_edges(session_in_tx, nodes, [scope], metrics)
                self.assertEqual(list(limited), [("control-v", "MANAGES", "z-best")])
                self.assertTrue(metrics["edge_limited"])
                tx.rollback()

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
        docs = [Document(id="seed-fixture", page_content=text,
                         metadata={"source": "fixture.md", "chunk": 0, "document_id": "fixture"})]
        uploads = [Document(id="upload-fixture", page_content=upload_text,
                            metadata={"source": "uploads/fixture/extra.md", "chunk": 0, "document_id": "fixture"})]
        def vector(text):
            first = 1.0 if text.startswith(("Acme", "Who")) else 0.0
            return [first, 1.0 - first] + [0.0] * 1534
        embedder = SimpleNamespace(embed_documents=lambda texts: [vector(text) for text in texts], embed_query=vector)
        manifest = {"fingerprint": sha256(b"seed-fixture").hexdigest()}
        with (
            patch.object(graph_store, "get_settings", return_value=settings),
            patch.object(local_graph, "seed_fingerprint", return_value=manifest["fingerprint"]),
            patch.object(local_graph, "embeddings", return_value=embedder),
            patch.object(rag, "embeddings", return_value=embedder),
            patch.object(local_graph, "count_tokens", side_effect=lambda text: len(text.split())),
        ):
            with graph_store.graph_driver() as driver, graph_store.graph_session(driver, read=True) as session:
                self.assertEqual(session.run("MATCH (n) RETURN count(n) AS count").single()["count"], 0)
            extraction.publish([raw], docs)
            graph_store.sync_upload(uploads)
            extraction.publish([upload], uploads, document_id="fixture")
            self.assertEqual(local_graph.local_status(), {"ready": True, "uploads_ready": True})
            result = local_graph.retrieve_local("Who works with Acme?", seed_only=True, top_k=1)
            self.assertEqual(result.retrieval["anchors"], 1)
            self.assertEqual(result.retrieval["used_nodes"], len(result.subgraph["nodes"]))
            self.assertEqual(result.retrieval["used_edges"], len(result.subgraph["edges"]))
            self.assertEqual({edge["kind"] for edge in result.subgraph["edges"]}, {"SUPPLIES", "LEADS", "WORKS_IN"})
            self.assertEqual([source["source"] for source in result.sources], ["fixture.md"])
            self.assertIn("Kelly works in Engineering.", result.context)
            combined = local_graph.retrieve_local("Who works with Acme?", top_k=16)
            self.assertIn("uploads/fixture/extra.md", {source["source"] for source in combined.sources})
            # Old stores can share a Chunk between documents. The stored profile belongs
            # to the chunk, while the citation names the owner in the entity's proof.
            with graph_store.graph_driver() as driver, graph_store.graph_session(driver) as session:
                session.run("""
                    MATCH (c:Chunk {id:'seed-fixture'}), (p:Entity {type:'Project', name:'Orion', dataset:$extracted})
                    CREATE (d:Document {id:'legacy-alias', source:'alias.md', dataset:$docs})-[:CONTAINS]->(c)
                    SET c.reference='fixture.md#graph-1300-130:0', p.evidence_sources=['alias.md']
                """, docs=graph_store.SEED_DATASET, extracted=graph_store.EXTRACTED_SEED).consume()
            shared = local_graph.retrieve_local("Who works with Acme?", seed_only=True, top_k=16)
            self.assertEqual({source["reference"] for source in shared.sources},
                             {"fixture.md#graph-1300-130:0", "alias.md#graph-1300-130:0"})
            with patch.object(local_graph, "seed_fingerprint", return_value="changed corpus"):
                self.assertEqual(local_graph.local_status(), {"ready": False, "uploads_ready": True})
                self.assertFalse(local_graph.retrieve_local("Who works with Acme?", seed_only=True).sources)
                upload_only = local_graph.retrieve_local("Who works with Acme?", top_k=16)
                self.assertEqual({source["source"] for source in upload_only.sources}, {"uploads/fixture/extra.md"})
