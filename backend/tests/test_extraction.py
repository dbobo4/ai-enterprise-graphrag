import json
import os
import sqlite3
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

import httpx
from langchain_core.documents import Document
from langchain_core.messages import AIMessage

from app import extraction, graph_store, rag
from app.config import Settings
from app.benchmark import ExtractionRun, measure_chunk
from app.extraction import Entity, Extraction, Relationship


QUOTE = "Ada Example leads Project Atlas."
RAW = Extraction(entities=[
    Entity(label="Person", name="Ada Example", description="Atlas project lead", quote=QUOTE),
    Entity(label="Project", name="Project Atlas", description="Internal support", quote=QUOTE),
], relationships=[Relationship(kind="LEADS", start=0, end=1, quote=QUOTE)])


def document(text=QUOTE, source="example.md", index=0, *, chunk_id="a"):
    return Document(id=chunk_id, page_content=text, metadata={"source": source, "chunk": index, "document_id": "one"})


def extracted(doc, raw=RAW):
    facts, _ = extraction.validate_extraction(raw, doc.page_content)
    return extraction.ChunkExtraction(source=doc.metadata["source"], chunk=doc.metadata["chunk"],
                                      chunk_id=doc.id, accepted=facts)


class ExtractionTests(unittest.TestCase):
    def test_seed_chunk_profiles_have_stable_distinct_ids_and_resolvable_citations(self):
        root = Path(__file__).resolve().parents[2] / "data/seed"
        with patch.object(rag, "SEED_DIR", root):
            small = rag.seed_chunks()
            larger = rag.seed_chunks(size=1300)
            self.assertEqual((len(small), len(larger), len(rag.seed_chunks(size=2600))), (170, 74, 40))
            self.assertEqual(larger, rag.seed_chunks(size=1300))
        self.assertTrue(set(rag.chunk_ids(small)).isdisjoint(rag.chunk_ids(larger)))
        self.assertEqual({doc.metadata["document_id"] for doc in small}, {doc.metadata["document_id"] for doc in larger})
        for doc in larger:
            self.assertIn(doc.page_content, (root / doc.metadata["source"]).read_text(encoding="utf-8"))
            self.assertEqual(doc.metadata["reference"], f'{doc.metadata["source"]}#graph-1300-130:{doc.metadata["chunk"]}')

    def test_guided_wire_schema_enumerates_types_and_free_schema_does_not(self):
        guided = extraction.GUIDED_SCHEMA["$defs"]
        self.assertEqual(set(guided["GuidedEntity"]["properties"]["label"]["enum"]), extraction.LABELS)
        self.assertEqual(set(guided["GuidedRelationship"]["properties"]["kind"]["enum"]), set(extraction.RELATION_TYPES))
        free = extraction.FREE_SCHEMA["$defs"]
        self.assertNotIn("enum", free["Entity"]["properties"]["label"])
        self.assertNotIn("enum", free["Relationship"]["properties"]["kind"])
        for schema, expected in (
            (extraction.FREE_SCHEMA, "d750b021f6a7e5ef0d7d31487d320dfeb119e3d10ffabef3bd3522029d38c741"),
            (extraction.GUIDED_SCHEMA, "873d2b0ee80ea487a87b3e89b9e20f687ec8be65c60f7f377d35adbed941f407"),
        ):
            self.assertEqual(sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest(), expected)

    def test_responses_request_keeps_strict_schema_and_reads_original_json(self):
        def respond(request):
            self.assertEqual(request.url.path, "/v1/responses")
            payload = json.loads(request.content)
            self.assertEqual(payload["text"]["format"], {
                "type": "json_schema", "name": "GuidedExtraction", "strict": True, "schema": extraction.GUIDED_SCHEMA,
            })
            return httpx.Response(200, json={
                "id": "resp_fixture", "object": "response", "model": "fixture", "created_at": 1,
                "status": "completed", "parallel_tool_calls": False, "tool_choice": "auto", "tools": [], "output": [{
                    "id": "msg_fixture", "type": "message", "role": "assistant", "status": "completed", "content": [{
                        "type": "output_text", "text": RAW.model_dump_json(), "annotations": [],
                    }],
                }],
            })

        with TemporaryDirectory() as temporary, httpx.Client(transport=httpx.MockTransport(respond)) as http:
            settings = Settings(extraction_cache_dir=Path(temporary))
            llm = extraction.ChatOpenAI(model="fixture", api_key="offline-test-key", base_url="http://fixture/v1",
                                       use_responses_api=True, http_client=http, max_retries=0)
            with (patch.object(extraction, "get_settings", return_value=settings),
                  patch.object(extraction, "ChatOpenAI", return_value=llm),
                  patch.object(rag, "count_tokens", return_value=9)):
                self.assertEqual(extraction.extract_chunk(document(), model="fixture"), RAW)

    def test_validates_labels_types_endpoint_direction_and_exact_evidence(self):
        raw = RAW.model_copy(deep=True)
        raw.entities.insert(0, Entity(label="City", name="Budapest", description="A city", quote=QUOTE))
        raw.entities.append(Entity(label="Policy", name="Retention", description="Policy", quote="Retention policy"))
        raw.entities.append(Entity(label="Policy", name="Fabricated policy", description="Policy", quote="Absent"))
        raw.entities.append(Entity(label="Person", name="Ada Example II", description="Project lead", quote=QUOTE))
        raw.relationships = [
            Relationship(kind="LEADS", start=1, end=2, quote=QUOTE),
            Relationship(kind="LEADS", start=2, end=1, quote=QUOTE),
            Relationship(kind="LEADS", start=0, end=2, quote=QUOTE),
            Relationship(kind="INVENTED", start=1, end=2, quote=QUOTE),
            Relationship(kind="LEADS", start=1, end=2, quote="Ada leads Atlas"),
            Relationship(kind="LEADS", start=1, end=-1, quote=QUOTE),
        ]
        accepted, issues = extraction.validate_extraction(raw, QUOTE + " Retention policy. Budapest.")
        self.assertEqual([node.name for node in accepted.entities], ["Ada Example", "Project Atlas", "Retention"])
        self.assertEqual(accepted.relationships, RAW.relationships)
        self.assertEqual(len(issues), 8)
        self.assertTrue(any("invalid label" in issue for issue in issues))
        self.assertTrue(any("invalid type" in issue for issue in issues))
        self.assertTrue(any("incompatible endpoint" in issue for issue in issues))
        self.assertTrue(any("quote absent" in issue for issue in issues))
        self.assertTrue(any("name absent" in issue for issue in issues))
        free, _ = extraction.validate_extraction(raw, QUOTE + " Retention policy. Budapest.", schema=False)
        self.assertEqual(free.entities[0].label, "City")
        self.assertTrue(any(item.kind == "INVENTED" for item in free.relationships))

    def test_deduplication_keeps_distinct_names_and_observations(self):
        variant = RAW.model_copy(deep=True)
        variant.entities[0].name = " ADA  EXAMPLE. "
        variant.entities[0].description = "Onboarding supervisor\nRotates weekly"
        variant.entities[0].quote = "Ada Example supervises onboarding."
        for label, name, detail in (
            ("Vendor", "ClearID", "Supplies identity verification"),
            ("Vendor", "ClearID Audit", "Supplies terminal access audits"),
            ("Project", "Project Atlas Archive", "Migrates archive records"),
            ("Project", "Project Bridge", "Supports onboarding"),
            ("Project", "Project Bridge North", "Supports northern warehouse onboarding"),
            ("Project", "Project Beacon", "Renews the network"),
            ("Project", "Project Beacon Lab", "Tests laboratory networks"),
            ("Person", "Alma Example", "Leads accounting"),
        ):
            variant.entities.append(Entity(label=label, name=name, description=detail, quote=f"{name} {detail.lower()}."))
        second_text = " ".join(entity.quote for entity in variant.entities)
        runs = [extracted(document(source="one.md")), extracted(document(second_text, source="two.md", chunk_id="b"), variant)]
        before, before_links = extraction.build_graph(runs, deduplicate=False)
        after, links = extraction.build_graph(runs)
        self.assertEqual((len(before), len(before_links)), (12, 2))
        self.assertEqual((len(after), len(links)), (10, 1))
        self.assertEqual(next(iter(links.values())),
                         [graph_store.Evidence("one.md", QUOTE, "a"), graph_store.Evidence("two.md", QUOTE, "b")])
        ada = next(node for node in after.values() if node.name == "Ada Example")
        self.assertEqual(ada.descriptions, ["Atlas project lead", "Onboarding supervisor\nRotates weekly"])
        self.assertEqual(ada.description, "Atlas project lead\nOnboarding supervisor\nRotates weekly")
        self.assertEqual(ada.evidence, [graph_store.Evidence("one.md", QUOTE, "a"),
                                        graph_store.Evidence("two.md", variant.entities[0].quote, "b")])
        self.assertEqual(extraction.build_graph([runs[1], *runs]), (after, links))
        uploads, _ = extraction.build_graph(runs, extraction.EXTRACTED_UPLOADS)
        self.assertEqual(len(uploads), 12)

    def test_cache_isolated_by_model_mode_and_prior_output(self):
        result = AIMessage(content=RAW.model_dump_json(), usage_metadata={"input_tokens": 7, "output_tokens": 5, "total_tokens": 12})
        with TemporaryDirectory() as temporary:
            settings = Settings(extraction_cache_dir=Path(temporary), openai_extraction_model="a")
            with (patch.object(extraction, "get_settings", return_value=settings),
                  patch.object(extraction, "ChatOpenAI") as model,
                  patch.object(rag, "count_tokens", return_value=9)):
                bind = model.return_value.bind
                invoke = bind.return_value.invoke
                invoke.return_value = result
                original = measure_chunk(document())
                cached = measure_chunk(document())
                extraction.extract_chunk(document(), model="b")
                extraction.extract_chunk(document(), mode="free")
                extraction.extract_chunk(document(), mode="gleaning", previous=RAW)
                formats = [call.kwargs["response_format"]["json_schema"] for call in bind.call_args_list]
                self.assertTrue(all(item["strict"] for item in formats))
                self.assertEqual([item["schema"] for item in formats], [extraction.GUIDED_SCHEMA, extraction.GUIDED_SCHEMA,
                                                                       extraction.FREE_SCHEMA, extraction.GUIDED_SCHEMA])
                previous = json.loads(invoke.call_args.args[0][1][1])["previous"]
                self.assertEqual(previous, RAW.model_dump())
                self.assertEqual(invoke.call_count, 4)
                self.assertFalse(original.cached)
                self.assertTrue(cached.cached)
                self.assertEqual(cached.accepted, RAW)
                self.assertEqual(cached.usage["total_tokens"], 12)
                self.assertEqual(cached.tokens, 9)

    def test_open_identity_normalization_drops_accidental_self_links_but_keeps_distinct_facts(self):
        quote = "Facilities needs a working telephone in dispatch."
        raw = Extraction(entities=[
            Entity(label="Team", name="Facilities", description="Facilities team", quote=quote),
            Entity(label="team", name="FACILITIES", description="Same team", quote=quote),
            Entity(label="Device", name="working telephone", description="Office line", quote=quote),
        ], relationships=[
            Relationship(kind="needs", start=0, end=1, quote=quote),
            Relationship(kind="needs", start=1, end=2, quote=quote),
            Relationship(kind="uses", start=0, end=2, quote=quote),
        ])
        chunk = extraction.ChunkExtraction(source="example.md", chunk=0, chunk_id="proof", accepted=raw)
        nodes, links = extraction.build_graph([chunk])
        self.assertEqual(len(nodes), 2)
        self.assertEqual({kind for _, kind, _ in links}, {"NEEDS", "USES"})
        self.assertTrue(all(start != end for start, _, end in links))
        self.assertTrue(all(proofs == [graph_store.Evidence("example.md", quote, "proof")] for proofs in links.values()))

    def test_legacy_cache_and_fresh_replies_produce_same_validated_extraction(self):
        doc = document(chunk_id="legacy")
        key_data = ["legacy", "a", "schema", extraction.extraction_prompt("schema"),
                    extraction.GUIDED_SCHEMA, doc.page_content]
        key = sha256(json.dumps(key_data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        old = ExtractionRun(source="example.md", chunk=0, chunk_id="legacy", tokens=20, model="a", mode="schema",
                            raw=RAW, accepted=Extraction(entities=[], relationships=[]), issues=["obsolete"],
                            usage={"total_tokens": 12}, seconds=0.5)
        with TemporaryDirectory() as temporary:
            settings = Settings(extraction_cache_dir=Path(temporary), openai_extraction_model="a")
            with closing(sqlite3.connect(Path(temporary) / "extractions.sqlite3")) as database, database:
                database.execute("CREATE TABLE extractions (key TEXT PRIMARY KEY, result TEXT NOT NULL)")
                database.execute("INSERT INTO extractions VALUES (?, ?)", (key, old.model_dump_json()))
            with (patch.object(extraction, "get_settings", return_value=settings),
                  patch.object(extraction, "ChatOpenAI") as model,
                  patch.object(rag, "count_tokens", return_value=9) as count):
                self.assertEqual(extraction.extract_chunks([doc]), [RAW])
                model.assert_not_called()
                count.assert_not_called()
                cached = measure_chunk(doc)
                self.assertEqual((cached.accepted, cached.issues, cached.usage, cached.seconds), (RAW, [], old.usage, 0.5))
                self.assertTrue(cached.cached)
                invoke = model.return_value.bind.return_value.invoke
                invoke.return_value = AIMessage(content=RAW.model_dump_json())
                fresh = extraction.extract_chunks([doc], model="b")
                self.assertEqual(fresh[0].model_dump_json(), cached.accepted.model_dump_json())
                reused = extraction.extract_chunks([doc], model="b")
                self.assertEqual([result.model_dump() for result in reused], [RAW.model_dump()])
                self.assertEqual(extraction.extract_chunk(document(chunk_id="other-origin"), model="b"), RAW)
                invoke.assert_called_once()
                self.assertEqual(model.call_args.kwargs["model"], "b")
                with closing(sqlite3.connect(Path(temporary) / "extractions.sqlite3")) as database:
                    rows = [json.loads(row[0]) for row in database.execute("SELECT result FROM extractions")]
                self.assertEqual(rows[0], old.model_dump(mode="json"))
                self.assertTrue(all(set(row) == {"raw", "usage", "seconds"} for row in rows[1:]))

    def test_publish_rejects_chunks_outside_upload_and_unpaired_extractions(self):
        doc = document()
        with patch.object(extraction, "graph_driver") as driver:
            with self.assertRaises(ValueError):
                extraction.publish([RAW], [doc], document_id="other")
            with self.assertRaises(ValueError):
                extraction.publish([RAW], [])
            with self.assertRaises(ValueError):
                extraction.publish([RAW], [doc.model_copy(update={"id": None})])
            driver.assert_not_called()

    def test_schema_extraction_rejects_missing_reply_and_discards_unverified_facts(self):
        with TemporaryDirectory() as temporary:
            settings = Settings(extraction_cache_dir=Path(temporary))
            with (patch.object(extraction, "get_settings", return_value=settings),
                  patch.object(extraction, "ChatOpenAI") as model,
                  patch.object(rag, "count_tokens", return_value=9)):
                invoke = model.return_value.bind.return_value.invoke
                invoke.return_value = AIMessage(content=RAW.model_dump_json())
                self.assertEqual(extraction.extract_chunks([document("Different text")]),
                                 [Extraction(entities=[], relationships=[])])
                invoke.reset_mock()
                invoke.return_value = AIMessage(content="")
                with self.assertRaisesRegex(extraction.InvalidExtraction, "example.md#0: Missing structured response"):
                    extraction.extract_chunks([document(), document(source="later.md", chunk_id="b")])
                invoke.assert_called_once()
                invoke.return_value = AIMessage(content=RAW.model_dump_json()[:-1])
                with self.assertRaisesRegex(extraction.InvalidExtraction, "Invalid structured response"):
                    extraction.extract_chunk(document())
                invalid = measure_chunk(document())
                self.assertIn("Invalid structured response", invalid.error)
                self.assertEqual(invalid.invalid_output, invoke.return_value.text)
                self.assertIsNone(invalid.usage)
                invoke.return_value = AIMessage(content=RAW.model_dump_json(), response_metadata={"status": "incomplete"})
                graph_chunk = document()
                graph_chunk.metadata["reference"] = "example.md#graph-1300-130:0"
                truncated = measure_chunk(graph_chunk)
                self.assertIn("example.md#graph-1300-130:0: Incomplete structured response", truncated.error)
                self.assertFalse(truncated.accepted.entities)
                invoke.return_value = AIMessage(content=RAW.model_dump_json())
                recovered = measure_chunk(document())
                self.assertEqual(recovered.accepted, RAW)
                self.assertFalse(recovered.cached)

    def test_parallel_first_requests_share_one_extraction(self):
        waiting = Barrier(2)

        def extract(chunk_id):
            waiting.wait()
            return measure_chunk(document(chunk_id=chunk_id))

        with TemporaryDirectory() as temporary:
            settings = Settings(extraction_cache_dir=Path(temporary), openai_extraction_model="test")
            with (patch.object(extraction, "get_settings", return_value=settings),
                  patch.object(extraction, "ChatOpenAI") as model,
                  patch.object(rag, "count_tokens", return_value=9),
                  ThreadPoolExecutor(2) as pool):
                invoke = model.return_value.bind.return_value.invoke
                invoke.return_value = AIMessage(content=RAW.model_dump_json())
                results = [pool.submit(extract, "same-text-A"), pool.submit(extract, "same-text-B")]
                self.assertCountEqual([work.result().cached for work in results], [True, False])
                invoke.assert_called_once()

    def test_exact_legacy_record_wins_over_shared_cache_and_failed_record_can_retry(self):
        alt = RAW.model_copy(deep=True)
        alt.entities[0].description = "Previously measured description"
        with TemporaryDirectory() as temporary:
            path = Path(temporary)
            settings = Settings(extraction_cache_dir=path, openai_extraction_model="fixture")
            with patch.object(extraction, "get_settings", return_value=settings), patch.object(extraction, "ChatOpenAI") as llm:
                invoke = llm.return_value.bind.return_value.invoke
                invoke.return_value = AIMessage(content=RAW.model_dump_json())
                self.assertEqual(extraction.extract_chunk(document(chunk_id="shared")), RAW)
                keys = extraction.extraction_keys("legacy", "fixture", "schema", extraction.extraction_prompt("schema"),
                                                  extraction.GUIDED_SCHEMA, QUOTE)
                record = {"raw": alt.model_dump(), "usage": None, "seconds": 0.1}
                failed_doc = document(QUOTE + " Added context.", chunk_id="failed")
                failed_keys = extraction.extraction_keys("failed", "fixture", "schema", extraction.extraction_prompt("schema"),
                                                         extraction.GUIDED_SCHEMA, failed_doc.page_content)
                with closing(sqlite3.connect(path / "extractions.sqlite3")) as db, db:
                    db.execute("INSERT INTO extractions VALUES (?, ?)", (keys[1], json.dumps(record)))
                    db.execute("INSERT INTO extractions VALUES (?, ?)", (failed_keys[1], json.dumps({"error": "Old failure"})))
                self.assertEqual(extraction.extract_chunk(document(chunk_id="legacy")), alt)
                self.assertEqual(extraction.extract_chunk(document(chunk_id="new-origin")), RAW)
                self.assertEqual(extraction.extract_chunk(failed_doc), RAW)
                self.assertTrue(measure_chunk(failed_doc).cached)
                self.assertEqual(invoke.call_count, 2)

    def test_paid_reply_is_cached_before_local_token_counting(self):
        with TemporaryDirectory() as temporary:
            settings = Settings(extraction_cache_dir=Path(temporary))
            with (patch.object(extraction, "get_settings", return_value=settings),
                  patch.object(extraction, "ChatOpenAI") as model,
                  patch.object(rag, "count_tokens", side_effect=[RuntimeError("Tokenizer unavailable"), 9])):
                invoke = model.return_value.bind.return_value.invoke
                invoke.return_value = AIMessage(content=RAW.model_dump_json())
                with self.assertRaisesRegex(RuntimeError, "Tokenizer unavailable"):
                    measure_chunk(document())
                self.assertTrue(measure_chunk(document()).cached)
                invoke.assert_called_once()


@unittest.skipUnless(os.getenv("TEST_NEO4J_EXTRACTION_URI") and os.getenv("TEST_NEO4J_DISPOSABLE") == "yes",
                     "requires a separate disposable empty Neo4j instance")
class ExtractionIntegrationTests(unittest.TestCase):
    def test_real_publishing_preserves_shared_documents_and_separates_graphs(self):
        settings = Settings(neo4j_uri=os.environ["TEST_NEO4J_EXTRACTION_URI"],
                            neo4j_password=os.getenv("TEST_NEO4J_PASSWORD", "enterprise-demo-password"))
        doc = document(chunk_id="id")
        upload = document(source="uploads/one/example.md", chunk_id="upload")
        with patch.object(graph_store, "get_settings", return_value=settings), patch.object(rag, "embeddings") as embeddings:
            embeddings.return_value.embed_documents.side_effect = lambda texts: [[1.0] + [0.0] * 1535 for _ in texts]
            with graph_store.graph_driver() as driver, graph_store.graph_session(driver) as session:
                self.assertEqual(session.run("MATCH (n) RETURN count(n) AS count").single()["count"], 0)
                session.run("CREATE (:Person {id:'manual', dataset:$scope})", scope=graph_store.SEED_DATASET).consume()
                graph_store.sync_upload([upload])
                counts = extraction.publish([RAW], [doc])
                self.assertTrue(counts["changed"])
                self.assertEqual(extraction.publish([RAW], [doc]), dict(counts, changed=False))
                session.run("MATCH (c:Chunk {id:'id'}) DETACH DELETE c").consume()
                self.assertEqual(extraction.publish([RAW], [doc]), dict(counts, changed=False))
                shared = session.run("MATCH (d:Document)-[:CONTAINS]->(:Chunk {id:'id'}) RETURN d.source AS source").single()
                self.assertEqual(shared["source"], doc.metadata["source"])
                self.assertEqual(embeddings.return_value.embed_documents.call_count, 1)
                self.assertEqual(counts["entities"], 2)
                bogus = RAW.model_copy(deep=True)
                bogus.relationships[0].quote = "The relationship has no source evidence."
                with self.assertRaisesRegex(ValueError, "missing chunk or quote"):
                    extraction.publish([bogus], [doc])
                self.assertEqual(extraction.publish([RAW], [doc]), dict(counts, changed=False))
                with TemporaryDirectory() as temporary:
                    upload_settings = settings.model_copy(update={"extraction_cache_dir": Path(temporary)})
                    with (patch.object(extraction, "get_settings", return_value=upload_settings),
                          patch.object(extraction, "extract_chunks", return_value=[RAW]),
                          ThreadPoolExecutor(2) as pool):
                        writes = [pool.submit(extraction.sync_extracted_upload, [upload]) for _ in range(2)]
                        self.assertCountEqual([write.result() for write in writes], [True, False])
                self.assertEqual(embeddings.return_value.embed_documents.call_count, 2)
                by_dataset = Counter()
                for record in session.run("MATCH (n) RETURN n.dataset AS dataset, count(n) AS count"):
                    by_dataset[record["dataset"]] = record["count"]
                self.assertEqual(by_dataset, {graph_store.SEED_DATASET: 3, graph_store.UPLOAD_DATASET: 2,
                                              extraction.EXTRACTED_SEED: 2, extraction.EXTRACTED_UPLOADS: 2, None: 2})
                proven = session.run("MATCH ()-[r:RELATES_TO {kind:'LEADS'}]->() RETURN r.dataset AS dataset, r.quotes AS quotes "
                                     "ORDER BY dataset").data()
                self.assertEqual(proven, [{"dataset": extraction.EXTRACTED_SEED, "quotes": [QUOTE]},
                                          {"dataset": extraction.EXTRACTED_UPLOADS, "quotes": [QUOTE]}])
                session.run("CREATE (:Other {id:'foreign-kind', dataset:$scope}), (:Chunk {id:'foreign-scope', dataset:'other'})",
                            scope=graph_store.SEED_DATASET).consume()
                replacement = document("Updated instructions.", source="replacement.md")
                new_run = Extraction(entities=[], relationships=[])
                self.assertTrue(extraction.publish([new_run], [replacement.model_copy(update={"id": "replacement"})])["changed"])
                survivors = session.run(
                    "MATCH (n) WHERE n.id IN ['id', 'document:example.md', 'replacement', 'document:replacement.md', "
                    "'manual', 'foreign-kind', 'foreign-scope', 'upload'] RETURN n.id AS id ORDER BY id"
                ).data()
                self.assertEqual([row["id"] for row in survivors], ["document:replacement.md", "foreign-kind", "foreign-scope",
                                                                  "manual", "replacement", "upload"])
                remaining = session.run("MATCH ()-[r:RELATES_TO {kind:'LEADS'}]->() RETURN r.dataset AS dataset, r.quotes AS quotes").data()
                self.assertEqual(remaining, [{"dataset": extraction.EXTRACTED_UPLOADS, "quotes": [QUOTE]}])


if __name__ == "__main__":
    unittest.main()
