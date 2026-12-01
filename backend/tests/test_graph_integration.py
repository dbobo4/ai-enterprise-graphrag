"""Opt-in integration check; requires an empty, disposable Neo4j database."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from langchain_core.documents import Document

from app import graph_store
from app.communities import Community, CommunityReport, community_config_key
from app.config import Settings
from app.graph_store import SEED_DATASET, UPLOAD_DATASET


def uploaded(identity: str, index: int = 0, *, chunk_id: str | None = None) -> Document:
    return Document(id=chunk_id or f"{identity}-{index}", page_content=f"Stored text {identity} {index}.", metadata={
        "source": f"uploads/{identity}/note.txt", "document_id": identity, "filename": "note.txt",
        "chunk": index, "page": index, "kind": "upload",
    })


@unittest.skipUnless(os.getenv("TEST_NEO4J_URI") and os.getenv("TEST_NEO4J_DISPOSABLE") == "yes",
                     "Requires a disposable empty Neo4j instance.")
class Neo4jIntegrationTests(unittest.TestCase):
    def test_seed_rechunk_keeps_original_reviewed_evidence_and_exercise_eight(self):
        settings = Settings(neo4j_uri=os.environ["TEST_NEO4J_URI"],
                            neo4j_password=os.getenv("TEST_NEO4J_PASSWORD", "enterprise-demo-password"))
        with (patch.object(graph_store, "get_settings", return_value=settings),
              graph_store.graph_driver() as driver, graph_store.graph_session(driver) as session,
              session.begin_transaction() as tx):
            source = "historical.md"
            original = [Document(id=f"old-{i}", page_content=text, metadata={
                "source": source, "document_id": "original", "chunk": i,
            }) for i, text in enumerate(["August outage.", "The supplier served Atlas.", "Node proof.", "Unused."])]
            current = [Document(id="new-graph", page_content="Updated source.", metadata={
                "source": source, "document_id": "original", "chunk": 0, "reference": source + "#graph-2600-260:0",
            })]
            old_rows, new_rows = graph_store.document_rows(original), graph_store.document_rows(current)
            graph_store.write_documents(tx, old_rows)
            tx.run("""
                CREATE (i:Incident {id:'incident:atlas', date:'August', dataset:$scope, chunk_ids:['old-2']}),
                       (p:Project {id:'project:atlas', name:'Atlas', dataset:$scope}),
                       (v:Vendor {id:'vendor:service', name:'Supplier', dataset:$scope}),
                       (i)-[:AFFECTS {dataset:$scope, chunk_ids:['old-0'], evidence_sources:[$source], quotes:['August']}]->(p),
                       (v)-[:SUPPLIES {dataset:$scope, chunk_ids:['old-1'], evidence_sources:[$source], quotes:['supplier']}]->(p)
                WITH i
                MATCH (d:Document {source:$source})
                CREATE (i)-[:SUPPORTED_BY {dataset:$scope}]->(d)
            """, scope=SEED_DATASET, source=source).consume()
            exercise = (Path(__file__).parents[1] / "graph.cypher").read_text(encoding="utf-8").split("// 8.")[1].split("\n", 1)[1]
            before = tx.run(exercise).data()
            self.assertEqual(len(before), 2)
            for rows in (new_rows, new_rows, old_rows, new_rows):
                graph_store.write_documents(tx, rows)
                self.assertEqual(tx.run(exercise).data(), before)
            historical = tx.run("""
                MATCH (:HistoricalDocument {source:$source})-[:CONTAINS]->(c:HistoricalChunk)
                RETURN c.id AS id ORDER BY id
            """, source=source).value()
            self.assertEqual(historical, ["old-0", "old-1", "old-2"])
            self.assertEqual(tx.run("MATCH (:Document {source:$source})-[:CONTAINS]->(c) RETURN c.id",
                                    source=source).value(), ["new-graph"])
            replacement = Document(id="other", page_content="Separate source.", metadata={
                "source": "other.md", "document_id": "other", "chunk": 0,
            })
            graph_store.write_documents(tx, graph_store.document_rows([replacement]))
            self.assertEqual(tx.run(exercise).data(), before)
            self.assertEqual(tx.run("""
                MATCH (:Incident {id:'incident:atlas'})-[r:SUPPORTED_BY]->(d:HistoricalDocument)
                RETURN d.source AS source, r.dataset AS dataset
            """).single().data(), {"source": source, "dataset": SEED_DATASET})
            tx.rollback()

    def test_shared_upload_sync_preserves_ids_and_removes_only_owned_obsolete_chunks(self):
        settings = Settings(neo4j_uri=os.environ["TEST_NEO4J_URI"],
                            neo4j_password=os.getenv("TEST_NEO4J_PASSWORD", "enterprise-demo-password"))
        with patch.object(graph_store, "get_settings", return_value=settings):
            with graph_store.graph_driver() as driver, graph_store.graph_session(driver) as session:
                self.assertEqual(session.run("MATCH (n) RETURN count(n) AS count").single()["count"], 0)
                legacy_id = session.run(
                    "CREATE (d:Document {id:'document:upload:legacy', source:'uploads/legacy/note.txt', "
                    "document_id:'legacy', filename:'note.txt', dataset:$uploads}), "
                    "(c:Chunk {id:'legacy-chunk', source:'uploads/legacy/note.txt', document_id:'legacy', "
                    "text:'Stored text legacy 0.', chunk:0, page:0, dataset:$uploads}), "
                    "(d)-[:CONTAINS {id:'old-contains', dataset:$uploads}]->(c), "
                    "(:Person {id:'person:historic', dataset:$seed}), (:Chunk {id:'built-in', dataset:$seed}) "
                    "RETURN elementId(c) AS chunk",
                    uploads=UPLOAD_DATASET, seed=SEED_DATASET,
                ).single()["chunk"]
                self.assertFalse(graph_store.sync_upload([uploaded("legacy", chunk_id="legacy-chunk")]))
                record = session.run(
                    "MATCH (:Document)-[r:CONTAINS]->(c:Chunk {id:'legacy-chunk'}) "
                    "RETURN elementId(c) AS chunk, r.id AS relationship, c.source AS source, c.page AS page"
                ).single().data()
                self.assertEqual(record, {"chunk": legacy_id, "relationship": None, "source": None, "page": 0})

                documents = [uploaded("new", index) for index in range(3)]
                with ThreadPoolExecutor(max_workers=2) as workers:
                    first = workers.submit(graph_store.sync_upload, list(reversed(documents)))
                    second = workers.submit(graph_store.sync_upload, documents)
                    self.assertCountEqual([first.result(timeout=15), second.result(timeout=15)], [True, False])
                self.assertFalse(graph_store.sync_upload(documents))
                chain = session.run(
                    "MATCH (:Document {id:'document:upload:new'})-[:CONTAINS]->(a:Chunk)-[:NEXT_CHUNK]->(b:Chunk) "
                    "RETURN a.id AS start, b.id AS end ORDER BY start"
                ).data()
                self.assertEqual(chain, [{"start": "new-0", "end": "new-1"}, {"start": "new-1", "end": "new-2"}])

                # Repair an obsolete edge between retained chunks and an erroneous extra owner.
                session.run(
                    "MATCH (d:Document {id:'document:upload:new'}), (a:Chunk {id:'new-0'}), "
                    "(b:Chunk {id:'new-1'}), (other:Chunk {id:'legacy-chunk'}) "
                    "CREATE (b)-[:NEXT_CHUNK {dataset:$scope}]->(a), (d)-[:CONTAINS {dataset:$scope}]->(other), "
                    "(d)-[:CONTAINS {dataset:$scope}]->(a)",
                    scope=UPLOAD_DATASET,
                ).consume()
                self.assertTrue(graph_store.sync_upload(documents))
                self.assertFalse(graph_store.sync_upload(documents))
                remaining = session.run(
                    "MATCH (a:Chunk)-[:NEXT_CHUNK]->(b:Chunk) RETURN a.id AS start, b.id AS end ORDER BY start"
                ).data()
                self.assertEqual(remaining, chain)
                self.assertEqual(session.run(
                    "MATCH (d)-[:CONTAINS]->(:Chunk {id:'legacy-chunk'}) RETURN d.id AS owner"
                ).single(strict=True)["owner"], "document:upload:legacy")
                self.assertTrue(graph_store.sync_upload(documents[:2]))
                rows = session.run("MATCH (c:Chunk) RETURN c.id AS id ORDER BY id").data()
                self.assertEqual([row["id"] for row in rows], ["built-in", "legacy-chunk", "new-0", "new-1"])
                self.assertEqual(session.run("MATCH (:Person {id:'person:historic'}) RETURN count(*) AS count").single()["count"], 1)

                # An explicit extraction can replace legacy chunks; ordinary retries must keep its evidence.
                migrated = uploaded("new", chunk_id="new-graph-id")
                migrated.metadata["reference"] = migrated.metadata["source"] + "#graph-1300-130:0"
                proof = graph_store.Evidence(migrated.metadata["source"], migrated.page_content, migrated.id)
                node = graph_store.EntityNode("Person", "Mira", ["Lead"], [proof], [1.0] + [0.0] * 1535)

                def publish(tx, document, entity):
                    rows = graph_store.document_rows([document], upload=True)
                    return graph_store.write_extracted(tx, {"person:new": entity}, {}, fingerprint="fixture",
                                                       snapshot=document.id, document_id="new", documents=rows)

                self.assertTrue(session.execute_write(publish, migrated, node))
                self.assertFalse(graph_store.sync_upload(documents))
                self.assertFalse(session.execute_write(publish, migrated, node))
                broken = replace(node, evidence=[graph_store.Evidence(proof.source, "invented quote", "broken")])
                with self.assertRaisesRegex(ValueError, "missing chunk or quote"):
                    session.execute_write(publish, uploaded("new", chunk_id="broken"), broken)
                self.assertEqual(graph_store.current_extraction_snapshot("new"), migrated.id)
                current = session.run("""
                    MATCH (:Document {document_id:'new'})-[:CONTAINS]->(c:Chunk)
                    RETURN c.id AS id, c.reference AS reference
                """).data()
                self.assertEqual(current, [{"id": migrated.id, "reference": migrated.metadata["reference"]}])


@unittest.skipUnless(os.getenv("TEST_NEO4J_COMMUNITY_URI") and os.getenv("TEST_NEO4J_DISPOSABLE") == "yes",
                     "Requires a separate disposable empty Neo4j instance.")
class CommunityIndexIntegrationTests(unittest.TestCase):
    def test_scope_hierarchy_sources_and_transactional_replacement(self):
        settings = Settings(neo4j_uri=os.environ["TEST_NEO4J_COMMUNITY_URI"])
        key = community_config_key()
        with (patch.object(graph_store, "get_settings", return_value=settings),
              patch.object(graph_store, "seed_fingerprint", return_value="fixture"),
              graph_store.graph_driver() as driver, graph_store.graph_session(driver) as session):
            self.assertEqual(session.run("MATCH (n) RETURN count(n) AS count").single()["count"], 0)
            for owner, text, dataset in ((None, "Anna owns the policy.", SEED_DATASET),
                                         ("u", "Bela owns the checklist.", UPLOAD_DATASET)):
                scope = graph_store.extraction_marker(owner)
                business = graph_store.extracted_dataset(owner)
                session.run("""
                    CREATE (:ExtractionRun {id:$scope, snapshot:'v1', fingerprint:'fixture'}),
                      (d:Document {id:$did, source:$source, document_id:$owner, dataset:$dataset}),
                      (c:Chunk {id:$cid, chunk:0, text:$text, dataset:$dataset}),
                      (d)-[:CONTAINS {dataset:$dataset}]->(c),
                      (:Person {id:$person, name:'Policy owner', description:$text, dataset:$business,
                         upload_document_id:$owner, quotes:[$text], chunk_ids:[$cid], evidence_sources:[$source]})
                """, scope=scope, did=f"{scope}-d", cid=f"{scope}-c", source=f"{scope}.md", owner=owner,
                    person=f"{scope}-p", text=text, dataset=dataset, business=business).consume()
                if owner is None:
                    session.run("""
                        MATCH (d:Document {id:$doc}), (p:Person {id:$person})
                        CREATE (d)-[:CONTAINS]->(:Chunk {id:'seed-child-proof', chunk:1, text:$text, dataset:$dataset})
                        SET p.quotes = p.quotes + [$text, 'fabricated claim'],
                            p.chunk_ids = p.chunk_ids + ['seed-child-proof', 'seed-child-proof'],
                            p.evidence_sources = p.evidence_sources + [d.source, d.source]
                    """, doc=f"{scope}-d", person=f"{scope}-p", text=text, dataset=dataset).consume()
                if owner:
                    # Previously deduplicated uploads can share text with another document.
                    session.run("""
                        MATCH (c:Chunk {id:$id})
                        CREATE (:Document {id:'other', document_id:'other', dataset:$dataset, source:'other.md'})-[:CONTAINS]->(c)
                        SET c.reference = 'other.md#graph-2600-260:0'
                    """, id=f"{scope}-c", dataset=dataset).consume()
                snapshot, entities, edges, proven = graph_store.read_community_graph(owner)
                self.assertNotIn("fabricated claim", [proof.quote for proof in entities[f"{scope}-p"].evidence])
                self.assertEqual(entities.keys(), {f"{scope}-p"})
                self.assertFalse(edges)
                reference = f"{scope}.md#graph-2600-260:0" if owner else f"{scope}.md#0"
                expected = {reference} if owner else {reference, f"{scope}.md#1"}
                self.assertEqual({proof["reference"] for proof in proven.values()}, expected)
                top = Community(f"{scope}-top", 0, None, tuple(entities), bool(owner))
                hierarchy = [top]
                reports = {top.id: CommunityReport(title="Top", summary=text, sources=[reference])}
                if owner is None:
                    child = Community("seed-child", 1, top.id, tuple(entities), False)
                    hierarchy.append(child)
                    reports[child.id] = CommunityReport(title="Child", summary=text, sources=[f"{scope}.md#1"])
                graph_store.publish_community_index(snapshot, key, hierarchy, reports, proven_sources=proven,
                                                    document_id=owner)
                with self.assertRaisesRegex(ValueError, "member is absent"):
                    graph_store.publish_community_index(snapshot, key, [replace(top, members=("foreign",))],
                                                        reports, proven_sources=proven, document_id=owner)
                available = graph_store.community_index_status(key, document_id=owner)
                self.assertTrue(available["ready"])
                self.assertEqual(available["reports"][0]["sources"], [reference])
            self.assertEqual([row["title"] for row in graph_store.read_community_reports(1, seed_only=True)], ["Child"])
            self.assertEqual({row["title"] for row in graph_store.read_community_reports(1)}, {"Child", "Top"})
            shared = next(row for row in graph_store.read_community_reports(1) if row["title"] == "Top")
            self.assertEqual(shared["sources"][0]["reference"], "extracted-uploads:u.md#graph-2600-260:0")
            session.run("""
                MATCH (d:Document)-[:CONTAINS]->(c:Chunk {id:'seed-child-proof'})
                CREATE (:Document {id:'duplicate-owner', dataset:d.dataset, source:d.source})-[:CONTAINS]->(c)
            """).consume()
            with self.assertRaisesRegex(ValueError, "Ambiguous community source"):
                graph_store.read_community_graph()
            self.assertTrue(graph_store.community_index_status(key)["stale"])
            session.run("MATCH (d:Document {id:'duplicate-owner'}) DETACH DELETE d").consume()
            session.run("MATCH (c:Chunk {id:'extracted-uploads:u-c'}) SET c.id='changed-upload-chunk'").consume()
            self.assertTrue(graph_store.community_index_status(key, document_id="u")["stale"])
            self.assertFalse(graph_store.community_index_status(key)["uploads_ready"])
            self.assertEqual([row["title"] for row in graph_store.read_community_reports(1)], ["Child"])
            session.run("MATCH (r:ExtractionRun {id:$scope}) SET r.snapshot='v2'",
                        scope=graph_store.extraction_marker("u")).consume()
            self.assertTrue(graph_store.community_index_status(key, document_id="u")["stale"])
            self.assertEqual(len(graph_store.read_community_reports()), 1)
            session.run("MATCH (c:Chunk {id:'seed-child-proof'}) SET c.id='different-content-id'").consume()
            self.assertTrue(graph_store.community_index_status(key)["stale"])
            with self.assertRaises(graph_store.CommunityIndexUnavailable):
                graph_store.read_community_reports(level=0, seed_only=True)


if __name__ == "__main__":
    unittest.main()
