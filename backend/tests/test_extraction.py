import os
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from langchain_core.documents import Document
from langchain_core.messages import AIMessage

from app import extraction, graph, graph_seed, rag
from app.config import Settings
from app.extraction import Entity, Extraction, ExtractionRun, Relationship


QUOTE = "Ada Example leads Project Atlas."
RAW = Extraction(entities=[
    Entity(label="Person", name="Ada Example", description="Atlas project lead", quote=QUOTE),
    Entity(label="Project", name="Project Atlas", description="Internal support", quote=QUOTE),
], relationships=[Relationship(kind="LEADS", start=0, end=1, quote=QUOTE)])


def document(text=QUOTE, source="example.md", index=0):
    return Document(page_content=text, metadata={"source": source, "chunk": index, "document_id": "one"})


def extracted(doc, identity, raw=RAW):
    accepted, issues = extraction.validate_extraction(raw, doc.page_content)
    return ExtractionRun(source=doc.metadata["source"], chunk=doc.metadata["chunk"], chunk_id=identity, tokens=20,
                         model="test", mode="schema", raw=raw, accepted=accepted, issues=issues, usage={}, seconds=0)


class ExtractionTests(unittest.TestCase):
    def test_guided_wire_schema_enumerates_types_and_free_schema_does_not(self):
        guided = extraction.GuidedExtraction.model_json_schema()["$defs"]
        self.assertEqual(set(guided["GuidedEntity"]["properties"]["label"]["enum"]), graph_seed.LABELS)
        self.assertEqual(set(guided["GuidedRelationship"]["properties"]["kind"]["enum"]), set(graph_seed.RELATION_TYPES))
        free = Extraction.model_json_schema()["$defs"]
        self.assertNotIn("enum", free["Entity"]["properties"]["label"])
        self.assertNotIn("enum", free["Relationship"]["properties"]["kind"])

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
        variant.entities[0].description = "Onboarding supervisor"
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
        runs = [extracted(document(source="one.md"), "a"), extracted(document(second_text, source="two.md"), "b", variant)]
        before, before_links, _ = extraction.build_graph(runs, deduplicate=False)
        after, links, conflicts = extraction.build_graph(runs)
        self.assertEqual((len(before), len(before_links)), (12, 2))
        self.assertEqual((len(after), len(links)), (10, 1))
        self.assertEqual(len(next(iter(links.values()))), 2)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(set(after[conflicts[0]].attributes["description"].splitlines()),
                         {"Atlas project lead", "Onboarding supervisor"})
        self.assertEqual({item.source for item in after[conflicts[0]].evidence}, {"one.md", "two.md"})
        self.assertEqual(extraction.build_graph(runs[::-1])[:2], (after, links))
        uploads, _, _ = extraction.build_graph(runs, extraction.EXTRACTED_UPLOADS)
        self.assertEqual(len(uploads), 12)

    def test_cache_isolated_by_model_mode_and_prior_output(self):
        result = {"raw": AIMessage(content="", usage_metadata={"input_tokens": 7, "output_tokens": 5, "total_tokens": 12}),
                  "parsed": RAW, "parsing_error": None}
        with TemporaryDirectory() as temporary:
            settings = Settings(extraction_cache_dir=Path(temporary), openai_extraction_model="a")
            with (patch.object(extraction, "get_settings", return_value=settings),
                  patch.object(extraction, "ChatOpenAI") as model,
                  patch.object(rag, "count_tokens", return_value=9)):
                invoke = model.return_value.with_structured_output.return_value.invoke
                invoke.return_value = result
                original = extraction.extract_chunk(document(), "a")
                cached = extraction.extract_chunk(document(), "a")
                extraction.extract_chunk(document(), "a", model="b")
                extraction.extract_chunk(document(), "a", mode="free")
                extraction.extract_chunk(document(), "a", mode="gleaning", previous=RAW)
                self.assertEqual(invoke.call_count, 4)
                self.assertFalse(original.cached)
                self.assertTrue(cached.cached)
                self.assertEqual(cached.accepted, RAW)
                self.assertEqual(cached.usage["total_tokens"], 12)
                self.assertEqual(cached.tokens, 9)

    def test_publish_rejects_uncited_and_experimental_extractions(self):
        doc = document()
        run = extracted(doc, "a")
        with patch.object(extraction, "graph_driver") as driver:
            with self.assertRaises(ValueError):
                extraction.publish([run.model_copy(update={"mode": "free"})], [doc], ["a"])
            with self.assertRaises(ValueError):
                extraction.publish([run], [document("Different text")], ["a"])
            driver.assert_not_called()

    def test_parallel_first_requests_share_one_extraction(self):
        waiting = Barrier(2)

        def extract():
            waiting.wait()
            return extraction.extract_chunk(document(), "shared")

        with TemporaryDirectory() as temporary:
            settings = Settings(extraction_cache_dir=Path(temporary), openai_extraction_model="test")
            with (patch.object(extraction, "get_settings", return_value=settings),
                  patch.object(extraction, "ChatOpenAI") as model,
                  patch.object(rag, "count_tokens", return_value=9),
                  ThreadPoolExecutor(2) as pool):
                invoke = model.return_value.with_structured_output.return_value.invoke
                invoke.return_value = {"raw": AIMessage(content=""), "parsed": RAW, "parsing_error": None}
                results = [pool.submit(extract), pool.submit(extract)]
                self.assertCountEqual([work.result().cached for work in results], [True, False])
                invoke.assert_called_once()


@unittest.skipUnless(os.getenv("TEST_NEO4J_EXTRACTION_URI") and os.getenv("TEST_NEO4J_DISPOSABLE") == "yes",
                     "requires a separate disposable empty Neo4j instance")
class ExtractionIntegrationTests(unittest.TestCase):
    def test_real_publishing_preserves_shared_documents_and_separates_graphs(self):
        settings = Settings(neo4j_uri=os.environ["TEST_NEO4J_EXTRACTION_URI"],
                            neo4j_password=os.getenv("TEST_NEO4J_PASSWORD", "enterprise-demo-password"))
        doc = document()
        run = extracted(doc, "id")
        upload = document(source="uploads/one/example.md")
        upload_run = extracted(upload, "upload")
        with patch.object(graph, "get_settings", return_value=settings), patch.object(rag, "embeddings") as embeddings:
            embeddings.return_value.embed_documents.side_effect = lambda texts: [[1.0] + [0.0] * 1535 for _ in texts]
            with graph.graph_driver() as driver, graph.graph_session(driver) as session:
                self.assertEqual(session.run("MATCH (n) RETURN count(n) AS count").single()["count"], 0)
                session.run("CREATE (:Person {id:'manual', dataset:$scope})", scope=graph_seed.DATASET).consume()
                graph_seed.sync_upload([upload], ["upload"])
                counts = extraction.publish([run], [doc], ["id"])
                self.assertTrue(counts["changed"])
                self.assertEqual(extraction.publish([run], [doc], ["id"]), dict(counts, changed=False))
                self.assertEqual(embeddings.return_value.embed_documents.call_count, 1)
                self.assertEqual(counts["entities"], 2)
                with TemporaryDirectory() as temporary:
                    upload_settings = settings.model_copy(update={"extraction_cache_dir": Path(temporary)})
                    with (patch.object(extraction, "get_settings", return_value=upload_settings),
                          patch.object(extraction, "extract_chunk", return_value=upload_run),
                          ThreadPoolExecutor(2) as pool):
                        writes = [pool.submit(extraction.sync_extracted_upload, [upload], ["upload"]) for _ in range(2)]
                        self.assertCountEqual([write.result() for write in writes], [counts, dict(counts, changed=False)])
                self.assertEqual(embeddings.return_value.embed_documents.call_count, 2)
                by_dataset = Counter()
                for record in session.run("MATCH (n) RETURN n.dataset AS dataset, count(n) AS count"):
                    by_dataset[record["dataset"]] = record["count"]
                self.assertEqual(by_dataset, {graph_seed.DATASET: 3, graph_seed.UPLOAD_DATASET: 2,
                                              extraction.EXTRACTED_SEED: 2, extraction.EXTRACTED_UPLOADS: 2, None: 2})
                proven = session.run("MATCH ()-[r:LEADS]->() RETURN r.dataset AS dataset, r.quotes AS quotes "
                                     "ORDER BY dataset").data()
                self.assertEqual(proven, [{"dataset": extraction.EXTRACTED_SEED, "quotes": [QUOTE]},
                                          {"dataset": extraction.EXTRACTED_UPLOADS, "quotes": [QUOTE]}])


if __name__ == "__main__":
    unittest.main()
