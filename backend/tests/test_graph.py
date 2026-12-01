import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from langchain_core.documents import Document

from app import graph_store, rag

ROOT = Path(__file__).resolve().parents[2]


class DocumentGraphTests(unittest.TestCase):
    def test_document_graph_reuses_original_chunks_ids_and_real_metadata(self):
        with patch.object(rag, "SEED_DIR", ROOT / "data/seed"):
            documents = rag.seed_chunks()
            document_count = len(list(rag.SEED_DIR.rglob("*.md")))
        rows = graph_store.document_rows(documents)
        by_source = {row["properties"]["source"]: row for row in rows}
        self.assertEqual(len(by_source), document_count)
        self.assertEqual(sum(len(row["chunks"]) for row in rows), len(documents))
        for document in documents:
            source, index = document.metadata["source"], document.metadata["chunk"]
            owner = by_source[source]
            self.assertEqual(owner["properties"]["id"], "document:" + source)
            self.assertEqual(owner["chunks"][index], {"id": document.id, "text": document.page_content, "chunk": index})
        self.assertEqual(rows, graph_store.document_rows(documents))

    def test_next_chunk_uses_order_with_a_separate_multichunk_fixture(self):
        chunks = rag.text_splitter().split_text("Multiple chunk fixture with distinct words. " * 45)
        self.assertGreater(len(chunks), 1)
        documents = []
        for index, text in enumerate(chunks):
            documents.append(Document(id=f"fixture-{index}", page_content=text, metadata={
                "source": "fixture.md", "document_id": "fixture", "chunk": index, "page": 0,
            }))
        owner, = graph_store.document_rows(list(reversed(documents)))
        for chunk in owner["chunks"]:
            self.assertEqual(chunk["id"], documents[chunk["chunk"]].id)
        for node in owner["chunks"]:
            self.assertEqual(node["page"], 0)
            self.assertNotIn("section", node)
        with self.assertRaises(ValueError):
            graph_store.document_rows([documents[0].model_copy(update={"id": None})])
        with self.assertRaises(ValueError):
            graph_store.document_rows([documents[0], documents[0]])
        with self.assertRaisesRegex(ValueError, "consecutive"):
            graph_store.document_rows([documents[0], documents[0].model_copy(update={"id": "another"})])
        with self.assertRaisesRegex(ValueError, "consecutive"):
            graph_store.document_rows(documents[1:])
        invalid = documents[0].model_copy(update={"metadata": dict(documents[0].metadata, chunk=False)})
        with self.assertRaisesRegex(ValueError, "chunk number"):
            graph_store.document_rows([invalid])

    def test_batched_cypher_keeps_distinct_open_types_and_validates_proofs(self):
        proof = graph_store.Evidence("details.md", "Mira hosts the quarterly session.", "chunk")
        nodes = {"lead": graph_store.EntityNode("Person", "Mira", embedding=[1.0]),
                 "session": graph_store.EntityNode("Meeting", "Quarterly review", embedding=[0.0])}
        nodes["lead"].add_observation("Meeting lead\nOn call", proof)
        nodes["lead"].add_observation("Team member", proof)
        tx = Mock()
        tx.run.return_value.single.return_value = {"total": len(nodes)}
        dataset = graph_store.EXTRACTED_UPLOADS
        links = {("lead", "HOSTS", "session"): [proof], ("lead", "ATTENDS", "session"): [proof]}
        graph_store.write_knowledge_graph(tx, nodes, links, "owner")
        self.assertEqual(tx.run.call_count, 2)
        for invocation in tx.run.call_args_list:
            self.assertNotIn("Mira", invocation.args[0])
            self.assertIn(":Entity", invocation.args[0])
            self.assertEqual(invocation.kwargs["dataset"], dataset)
        stored_person, stored_meeting = tx.run.call_args_list[0].kwargs["rows"]
        self.assertEqual(stored_person["description"], "Meeting lead\nOn call\nTeam member")
        self.assertEqual(stored_person["quotes"], [proof.quote])
        self.assertEqual(stored_person["upload_embedding"], [1.0])
        self.assertEqual(stored_meeting["type"], "Meeting")
        self.assertEqual(tx.run.call_args_list[0].kwargs["owner"], "owner")
        self.assertIn("kind:link.kind", tx.run.call_args.args[0])
        stored_links = tx.run.call_args.kwargs["links"]
        self.assertEqual([link["kind"] for link in stored_links], ["HOSTS", "ATTENDS"])
        self.assertEqual(stored_links[0]["proof"], {"evidence_sources": [proof.source],
                                                   "quotes": [proof.quote], "chunk_ids": [proof.chunk_id]})
        for link, proofs in [(("lead", "", "session"), [proof]), (("lead", "HOSTS", "session"), []),
                             (("lead", "HOSTS", "missing"), [proof])]:
            with self.assertRaisesRegex(ValueError, "Invalid relationship"):
                graph_store.write_knowledge_graph(tx, nodes, {link: proofs}, "owner")
        with self.assertRaisesRegex(ValueError, "Missing entity type or embedding"):
            graph_store.write_knowledge_graph(tx, {"bad": graph_store.EntityNode("", "A")}, {}, None)


if __name__ == "__main__":
    unittest.main()
