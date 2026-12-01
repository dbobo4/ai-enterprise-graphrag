import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import Mock, patch
from uuid import NAMESPACE_URL, uuid5
from zipfile import ZipFile

from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.runnables import RunnableLambda
from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from qdrant_client import QdrantClient, models

from app import graph_store, main, rag, uploads
from app.config import Settings

PROJECT = Path(__file__).resolve().parents[2]
TEXT = "Uploaded knowledge for testing."


def sample_files() -> dict[str, bytes]:
    word = BytesIO()
    with ZipFile(word, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{TEXT}</w:t></w:r></w:p></w:body></w:document>')
    excel = BytesIO()
    workbook = Workbook()
    workbook.active.title = "Knowledge"
    workbook.active.append(["Fact", "Count"])
    workbook.active.append([TEXT, 0])
    workbook.active.append(['="FORMULA_MUST_NOT_RUN"'])
    workbook.save(excel)
    workbook.close()
    pdf = BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 20 200 Td ({TEXT}) Tj ET".encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    writer.write(pdf)
    return {
        "notes.txt": ("\ufeff" + TEXT).encode("utf-8"), "notes.md": ("# Notes\n\n" + TEXT).encode(),
        "notes.pdf": pdf.getvalue(), "notes.docx": word.getvalue(), "notes.xlsx": excel.getvalue(),
        "notes.html": f'<html><body><script>DO_NOT_EXECUTE</script><p>{TEXT}</p><img src="https://example.invalid/image"></body></html>'.encode(),
    }


class FakeEmbeddings(Embeddings):
    def __init__(self):
        self.calls = []

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        vectors = []
        for text in texts:
            value = int(sha256(text.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
            vectors.append([1.0, value] + [0.0] * 1534)
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.db = QdrantClient(":memory:")
        self.addCleanup(self.db.close)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(self.db, "close"))
        self.stack.enter_context(patch.object(uploads, "UPLOAD_DIR", self.root))
        self.stack.enter_context(patch.object(rag, "client", return_value=self.db))
        self.graph_nodes = {}
        self.graph_edges = set()
        self.graph = self.stack.enter_context(patch.object(uploads, "sync_upload", side_effect=self.save_graph))
        self.stack.enter_context(patch.dict(os.environ, {"LANGSMITH_TRACING": "false", "LANGCHAIN_TRACING_V2": "false"}))
        self.embeddings = FakeEmbeddings()
        self.stack.enter_context(patch.object(rag, "OpenAIEmbeddings", return_value=self.embeddings))
        self.stack.enter_context(patch.object(rag, "ChatOpenAI", return_value=RunnableLambda(lambda prompt: "Generated answer.")))
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def save_graph(self, documents):
        before = (len(self.graph_nodes), len(self.graph_edges))
        for document in graph_store.document_rows(documents, upload=True):
            owner = document["properties"]
            self.graph_nodes[owner["id"]] = owner
            chunks = document["chunks"]
            for index, chunk in enumerate(chunks):
                self.graph_nodes[chunk["id"]] = chunk
                self.graph_edges.add((owner["id"], "CONTAINS", chunk["id"]))
                if index:
                    self.graph_edges.add((chunks[index - 1]["id"], "NEXT_CHUNK", chunk["id"]))
        return before != (len(self.graph_nodes), len(self.graph_edges))

    def test_all_six_formats_are_loaded_saved_and_indexed(self):
        for name, content in sample_files().items():
            with self.subTest(filename=name):
                response = self.client.post("/api/ingest/upload", files={"file": (name, content)})
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertFalse(result["unchanged"])
                self.assertEqual(result["filename"], name)
                self.assertEqual(result["document_id"], sha256(content).hexdigest())
                self.assertEqual((self.root / result["document_id"] / name).read_bytes(), content)
                scope = models.Filter(must=[models.FieldCondition(key="metadata.document_id", match=models.MatchValue(value=result["document_id"]))])
                points, _ = self.db.scroll(rag.COLLECTION, scroll_filter=scope)
                self.assertEqual(len(points), result["chunks"])
                for point in points:
                    self.assertIn(TEXT, point.payload["page_content"])
                    self.assertNotIn("DO_NOT_EXECUTE", point.payload["page_content"])
                    self.assertNotIn("FORMULA_MUST_NOT_RUN", point.payload["page_content"])
                    self.assertEqual(point.payload["metadata"]["source"], result["source"])
                    self.assertEqual(point.payload["metadata"]["kind"], "upload")
                    owner = "document:upload:" + result["document_id"]
                    chunk_id, = [target for start, kind, target in self.graph_edges if start == owner and kind == "CONTAINS"]
                    self.assertNotEqual(chunk_id, str(point.id))
                    chunk = self.graph_nodes[chunk_id]
                    self.assertEqual(chunk["text"], point.payload["page_content"])
                    self.assertEqual(chunk["reference"], result["source"] + "#graph-1300-130:0")
                    self.assertEqual(self.graph_nodes[owner]["source"], result["source"])
                    for key in ("page", "sheet"):
                        if key in point.payload["metadata"]:
                            self.assertEqual(chunk[key], point.payload["metadata"][key])

    def test_renamed_duplicate_preserves_source_and_skips_embeddings(self):
        first = uploads.upload_document("notes.md", TEXT.encode())
        calls = len(self.embeddings.calls)
        repeated = uploads.upload_document("renamed.txt", TEXT.encode())
        self.assertTrue(repeated["unchanged"])
        self.assertEqual(first["document_id"], repeated["document_id"])
        self.assertEqual(first["source"], repeated["source"])
        self.assertEqual(repeated["filename"], "notes.md")
        self.assertEqual(len(self.embeddings.calls), calls)
        self.assertEqual(self.db.count(rag.COLLECTION).count, first["chunks"])
        self.assertEqual(len(list((self.root / first["document_id"]).iterdir())), 1)

    def test_large_graph_chunks_share_owner_and_preserve_vector_chunks_on_retry(self):
        content = ("The original source includes the contract evidence. " * 70).encode()
        with patch.object(uploads, "get_settings", return_value=Settings(graph_chunk_size=1300)):
            result = uploads.upload_document("windows.txt", content)
            points, _ = self.db.scroll(rag.COLLECTION, limit=100)
            graph_chunks = self.graph.call_args.args[0]
            self.assertEqual(result["chunks"], len(points))
            self.assertLess(len(graph_chunks), len(points))
            self.assertTrue(set(rag.chunk_ids(graph_chunks)).isdisjoint(str(point.id) for point in points))
            self.assertEqual({chunk.metadata["document_id"] for chunk in graph_chunks}, {result["document_id"]})
            self.assertTrue(all("#graph-1300-130:" in chunk.metadata["reference"] for chunk in graph_chunks))
            with patch("app.extraction.sync_extracted_upload", return_value=True) as extract:
                again = uploads.upload_document("renamed.txt", content, extract_graph=True)
            self.assertEqual(result["source"], again["source"])
            self.assertEqual(extract.call_args.args[0], graph_chunks)
            self.assertEqual(len(self.embeddings.calls), 1)

    def test_opt_in_graph_build_changes_an_existing_upload_only_once(self):
        file = {"file": ("notes.txt", TEXT.encode())}
        self.assertEqual(self.client.post("/api/ingest/upload", files=file).status_code, 200)
        with patch("app.extraction.sync_extracted_upload", side_effect=[RuntimeError("private"), True, False]) as extract:
            failed = self.client.post("/api/ingest/upload", files=file, data={"extract_graph": "true"})
            self.assertEqual(failed.status_code, 502)
            self.assertIn("Retry to build its local graph", failed.json()["detail"])
            self.assertNotIn("private", failed.text)
            self.assertFalse(self.client.post("/api/ingest/upload", files=file, data={"extract_graph": "true"}).json()["unchanged"])
            self.assertTrue(self.client.post("/api/ingest/upload", files=file, data={"extract_graph": "true"}).json()["unchanged"])
            self.assertEqual(extract.call_count, 3)

    def test_same_filename_with_different_content_has_distinct_sources(self):
        first = uploads.upload_document("notes.txt", b"First document")
        second = uploads.upload_document("notes.txt", b"Second document")
        self.assertNotEqual(first["document_id"], second["document_id"])
        self.assertNotEqual(first["source"], second["source"])
        self.assertEqual(self.db.count(rag.COLLECTION).count, 2)

    def test_filenames_cannot_escape_upload_directory(self):
        self.assertEqual(uploads.safe_filename("../../notes.txt"), "notes.txt")
        self.assertEqual(uploads.safe_filename("..\\..\\notes<script>.TXT"), "notesscript.txt")
        self.assertEqual(uploads.safe_filename("CON.txt"), "document_CON.txt")
        result = uploads.upload_document("../../notes.txt", TEXT.encode())
        self.assertEqual(result["source"], f'uploads/{result["document_id"]}/notes.txt')
        self.assertTrue((self.root / result["document_id"] / "notes.txt").is_file())

    def test_invalid_empty_and_mislabeled_files_are_rejected_without_embeddings(self):
        unrelated = BytesIO()
        with ZipFile(unrelated, "w") as archive:
            archive.writestr("other.xml", "Not an Office document")
        cases = [
            ("run.exe", b"code"), ("empty.txt", b""), ("blank.md", b" \n"), ("binary.txt", b"text\x00binary"),
            ("wrong.txt", b"\xff"), ("wrong.pdf", b"not PDF"), ("wrong.docx", b"not DOCX"), ("wrong.xlsx", b"not XLSX"),
            ("wrong-entry.docx", unrelated.getvalue()), ("wrong-entry.xlsx", unrelated.getvalue()),
        ]
        for name, content in cases:
            with self.subTest(filename=name):
                response = self.client.post("/api/ingest/upload", files={"file": (name, content)})
                self.assertEqual(response.status_code, 400, response.text)
                self.assertIsInstance(response.json()["detail"], str)
        self.assertEqual(self.embeddings.calls, [])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_size_limit_returns_413_before_processing(self):
        with patch.object(main, "MAX_UPLOAD_BYTES", 8), patch.object(main, "upload_document") as process:
            response = self.client.post("/api/ingest/upload", files={"file": ("large.txt", b"123456789")})
        self.assertEqual(response.status_code, 413)
        process.assert_not_called()

    def test_index_failure_is_sanitized_and_manual_reupload_recovers(self):
        with patch.object(rag, "store", side_effect=ValueError("private backend details")):
            response = self.client.post("/api/ingest/upload", files={"file": ("notes.txt", TEXT.encode())})
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("private backend details", response.text)
        response = self.client.post("/api/ingest/upload", files={"file": ("notes.txt", TEXT.encode())})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["unchanged"])

    def test_partial_index_is_completed_without_reindexing_existing_chunks(self):
        content = ("Longer document content. " * 100).encode()
        rag.ensure_collection(self.db)
        vectors = rag.store(self.db)
        def fail_after_first_chunk(documents):
            vectors.add_documents(documents=documents[:1])
            raise RuntimeError("Interrupted")
        interrupted = Mock()
        interrupted.add_documents.side_effect = fail_after_first_chunk
        with patch.object(rag, "store", return_value=interrupted):
            with self.assertRaises(RuntimeError):
                uploads.upload_document("long.txt", content)
        existing, _ = self.db.scroll(rag.COLLECTION)
        self.assertEqual(len(existing), 1)
        resumed = Mock(wraps=vectors)
        with patch.object(rag, "store", return_value=resumed):
            result = uploads.upload_document("long.txt", content)
        added_ids = [document.id for document in resumed.add_documents.call_args.kwargs["documents"]]
        self.assertNotIn(str(existing[0].id), added_ids)
        self.assertEqual(len(added_ids), result["chunks"] - 1)
        self.assertEqual(self.db.count(rag.COLLECTION).count, result["chunks"])
        graph_chunks = [node for node in self.graph_nodes.values() if "chunk" in node]
        graph_chunks.sort(key=lambda node: node["chunk"])
        self.assertEqual([node["text"] for node in graph_chunks], rag.text_splitter(1300).split_text(content.decode()))
        vector_ids = {str(point.id) for point in self.db.scroll(rag.COLLECTION)[0]}
        self.assertTrue(vector_ids.isdisjoint(node["id"] for node in graph_chunks))

    def test_graph_failure_is_visible_and_retry_repairs_it_without_embedding_again(self):
        data = {"file": ("notes.txt", TEXT.encode())}
        self.graph.side_effect = RuntimeError("private graph error")
        failed = self.client.post("/api/ingest/upload", files=data)
        self.assertEqual(failed.status_code, 502)
        self.assertNotIn("private graph error", failed.text)
        self.assertIn("Retry the same file", failed.json()["detail"])
        self.assertEqual(len(self.graph_nodes), 0)
        self.assertEqual(self.db.count(rag.COLLECTION).count, 1)
        calls = len(self.embeddings.calls)
        self.graph.side_effect = self.save_graph
        recovered = self.client.post("/api/ingest/upload", files=data).json()
        self.assertFalse(recovered["unchanged"])
        self.assertTrue(self.client.post("/api/ingest/upload", files=data).json()["unchanged"])
        self.assertEqual(len(self.embeddings.calls), calls)
        self.assertEqual(len(self.graph_nodes), 2)

    def test_retry_repairs_truncated_legacy_file_and_removes_its_obsolete_vector(self):
        content = b"The complete approved budget and scope."
        identity = sha256(content).hexdigest()
        directory = self.root / identity
        directory.mkdir()
        local_file = directory / "original.txt"
        local_file.write_bytes(b"The complete")
        rag.ensure_collection(self.db)
        obsolete = str(uuid5(NAMESPACE_URL, "old-upload-chunk"))
        partial = Document(page_content="The complete", metadata={"source": f"uploads/{identity}/original.txt",
                           "document_id": identity, "chunk": 0, "kind": "upload"})
        rag.store(self.db).add_documents([partial], ids=[obsolete])

        result = uploads.upload_document("renamed.txt", content)
        self.assertEqual(result["filename"], "original.txt")
        self.assertEqual(local_file.read_bytes(), content)
        points, _ = self.db.scroll(rag.COLLECTION)
        self.assertEqual(len(points), 1)
        self.assertNotEqual(str(points[0].id), obsolete)
        graph_chunk, = [node for node in self.graph_nodes.values() if "chunk" in node]
        self.assertEqual(graph_chunk["text"], content.decode())
        self.assertEqual(points[0].payload["page_content"], graph_chunk["text"])

    def test_parallel_first_publication_keeps_one_complete_file_and_stable_ids(self):
        barrier = Barrier(2, timeout=5)
        original = uploads.read_pages
        content = TEXT.encode()

        def read_chunks(path):
            if path.parent.name.startswith(".upload-"):
                barrier.wait()
            return original(path)

        with patch.object(uploads, "read_pages", side_effect=read_chunks), patch.object(uploads, "sync_points", return_value=(1, 0)) as index:
            with ThreadPoolExecutor(max_workers=2) as workers:
                first = workers.submit(uploads.upload_document, "first.txt", content)
                second = workers.submit(uploads.upload_document, "second.txt", content)
                results = [first.result(timeout=10), second.result(timeout=10)]
        self.assertEqual(results[0]["source"], results[1]["source"])
        for invocation in index.call_args_list:
            self.assertEqual(invocation.kwargs["document_id"], results[0]["document_id"])
        self.assertEqual([chunk.id for chunk in index.call_args_list[0].args[0]],
                         [chunk.id for chunk in index.call_args_list[1].args[0]])
        directory = self.root / results[0]["document_id"]
        self.assertEqual(list(directory.iterdir()), [directory / results[0]["filename"]])
        self.assertEqual((directory / results[0]["filename"]).read_bytes(), content)
        self.assertEqual(list(self.root.iterdir()), [directory])

    def test_upload_only_corpus_can_be_chatted_but_not_evaluated_as_seed(self):
        uploads.upload_document("notes.txt", TEXT.encode())
        status = rag.corpus_status()
        self.assertTrue(status["ready"])
        self.assertFalse(status["seed_ready"])
        result = rag.answer(TEXT, 4)
        self.assertTrue(result["sources"][0]["source"].startswith("uploads/"))
        with self.assertRaises(ValueError):
            rag.answer(TEXT, 4, seed_only=True)

    def test_golden_set_results_and_seed_points_survive_upload(self):
        self.stack.enter_context(patch.object(rag, "SEED_DIR", PROJECT / "data" / "seed"))
        rag.index_seed()
        before_points, _ = self.db.scroll(rag.COLLECTION, limit=1000)
        before = {}
        for point in before_points:
            before[str(point.id)] = point.payload
        with patch.object(main, "Path", return_value=PROJECT / "evaluation" / "questions.json"):
            baseline = self.client.post("/api/evaluate").json()
            upload = uploads.upload_document("notes.txt", TEXT.encode())
            after = self.client.post("/api/evaluate", json={"seed_only": False, "judge": False}).json()
        self.assertEqual(baseline["summary"]["successful"], 18)
        self.assertEqual(after["summary"]["successful"], 18)
        self.assertEqual(baseline["summary"]["average_source_coverage"], after["summary"]["average_source_coverage"])
        for previous, current in zip(baseline["results"], after["results"]):
            self.assertEqual(previous["sources"], current["sources"])
            self.assertEqual(previous["answer"], current["answer"])
            self.assertEqual(previous["source_coverage"], current["source_coverage"])
            for source in current["sources"]:
                self.assertFalse(source["source"].startswith("uploads/"))
        points = self.db.retrieve(rag.COLLECTION, ids=list(before), with_payload=True)
        for point in points:
            self.assertEqual(point.payload, before[str(point.id)])
        chat = self.client.post("/api/chat", json={"question": TEXT, "top_k": 4}).json()
        self.assertIn(upload["source"], [source["source"] for source in chat["sources"]])


if __name__ == "__main__":
    unittest.main()
