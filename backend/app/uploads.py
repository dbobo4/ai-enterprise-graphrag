from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from langchain_core.documents import Document
from langchain_community.document_loaders import BSHTMLLoader, Docx2txtLoader, PyPDFLoader, TextLoader
from openpyxl import load_workbook
from typing_extensions import TypedDict

from app.graph_store import sync_upload
from app.config import get_settings
from app.rag import VECTOR_CHUNK_SIZE, split_document, sync_points

UPLOAD_DIR = Path("/app/data/uploads")
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class UploadResult(TypedDict):
    filename: str
    document_id: str
    source: str
    chunks: int
    unchanged: bool


class UploadError(ValueError):
    pass


class UploadExtractionError(RuntimeError):
    pass


def safe_filename(filename: str) -> str:
    name = Path(filename.replace("\\", "/").rsplit("/", 1)[-1])
    suffix = name.suffix.lower()
    if suffix not in (".txt", ".md", ".pdf", ".docx", ".html", ".xlsx"):
        raise UploadError("Choose a TXT, MD, PDF, DOCX, HTML or XLSX document.")
    stem = "".join(character for character in name.stem if character.isalnum() or character in " ._-")
    stem = stem.strip(" .")[:80] or "document"
    reserved = stem.split(".", 1)[0].upper()
    if reserved in ("CON", "PRN", "AUX", "NUL") or (len(reserved) == 4 and reserved[:3] in ("COM", "LPT") and reserved[3] in "123456789"):
        stem = "document_" + stem
    return stem + suffix


def load_sheets(path: Path) -> list[Document]:
    documents = []
    with closing(load_workbook(path, read_only=True, data_only=True, keep_links=False)) as workbook:
        for sheet in workbook:
            lines = []
            for row in sheet.iter_rows(values_only=True):
                line = " | ".join("" if value is None else str(value) for value in row)
                if line.strip(" |"):
                    lines.append(line)
            if lines:
                documents.append(Document(page_content=f"Sheet: {sheet.title}\n" + "\n".join(lines), metadata={"sheet": sheet.title}))
    return documents


def read_pages(path: Path) -> list[Document]:
    suffix = path.suffix.lower()
    try:
        if suffix in (".docx", ".xlsx"):
            required = "word/document.xml" if suffix == ".docx" else "xl/workbook.xml"
            with ZipFile(path) as archive:
                archive.getinfo(required)
                if sum(entry.file_size for entry in archive.infolist()) > 50 * 1024 * 1024:
                    raise ValueError("Oversized document archive.")
        if suffix in (".md", ".txt"):
            pages = TextLoader(str(path), encoding="utf-8-sig").load()
        elif suffix == ".pdf":
            with path.open("rb") as document:
                if document.read(5) != b"%PDF-":
                    raise ValueError("Invalid PDF document.")
            pages = PyPDFLoader(str(path)).load()
        elif suffix == ".docx":
            pages = Docx2txtLoader(str(path)).load()
        elif suffix == ".html":
            pages = BSHTMLLoader(str(path), open_encoding="utf-8-sig", bs_kwargs={"features": "html.parser"},
                                 get_text_separator="\n").load()
        elif suffix == ".xlsx":
            pages = load_sheets(path)
        else:
            raise ValueError("Unsupported document format.")
        if not any(page.page_content.strip() for page in pages):
            raise ValueError("No readable text.")
        if any("\x00" in page.page_content for page in pages):
            raise ValueError("Binary content is not supported.")
        return pages
    except Exception as exc:
        raise UploadError("The document could not be read. Check its format and that it contains text.") from exc


def saved_upload(name: str, content: bytes, document_id: str) -> tuple[str, list[Document]]:
    root = UPLOAD_DIR.resolve()
    root.mkdir(parents=True, exist_ok=True)
    directory = root / document_id
    original = next(directory.glob("*"), None)
    if original is not None and original.read_bytes() == content:
        return original.name, read_pages(original)

    # The complete file and its first accepted name become visible together.
    with TemporaryDirectory(prefix=".upload-", dir=root) as staging:
        temporary = Path(staging)
        path = temporary / (original.name if original else name)
        path.write_bytes(content)
        documents = read_pages(path)
        if original is not None:
            path.replace(original)
            return original.name, documents
        try:
            # An empty directory can remain from an older upload interrupted before writing.
            directory.rmdir()
        except OSError:
            pass
        try:
            temporary.rename(directory)
        except OSError:
            winner = next(directory.glob("*"), None)
            if winner is None:
                raise
            if winner.read_bytes() != content:
                raise UploadError("The saved document is incomplete. Retry the same file.")
            return winner.name, read_pages(winner)
        return name, documents


def upload_document(filename: str, content: bytes, extract_graph: bool = False) -> UploadResult:
    name = safe_filename(filename)
    if not content:
        raise UploadError("The document is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise UploadError("The document exceeds the 10 MB limit.")
    document_id = sha256(content).hexdigest()
    filename, pages = saved_upload(name, content, document_id)
    source = f"uploads/{document_id}/{filename}"
    metadata = {"source": source, "document_id": document_id, "filename": filename, "kind": "upload"}
    for page in pages:
        page.metadata.update(metadata)
    documents = split_document(pages)
    added, removed = sync_points(documents, document_id=document_id)
    size = get_settings().graph_chunk_size
    graph_chunks = documents if size == VECTOR_CHUNK_SIZE else split_document(pages, size=size)
    if extract_graph:
        from app.extraction import sync_extracted_upload

        try:
            graph_changed = sync_extracted_upload(graph_chunks)
        except Exception as exc:
            # Keep document ingestion usable when the optional model call fails.
            sync_upload(graph_chunks)
            raise UploadExtractionError("The document is available in Vector RAG. Retry to build its local graph.") from exc
    else:
        graph_changed = sync_upload(graph_chunks)
    return {"filename": filename, "document_id": document_id, "source": source, "chunks": len(documents),
            "unchanged": added == 0 and removed == 0 and not graph_changed}
