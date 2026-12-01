import json
from collections.abc import AsyncGenerator
from contextlib import aclosing, asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator

from app.chat import stream_answer
from app.communities import build_community_index, community_config_key
from app.config import validate_startup
from app.contracts import Answer, SearchMode
from app.evaluation import EvaluationConflict, EvaluationRun, EvaluationUnavailable, Question, evaluate_corpus, load_questions
from app.graph_store import CommunityIndexUnavailable, community_index_status
from app.local_graph import local_status
from app.rag import answer, corpus_status, index_seed
from app.uploads import MAX_UPLOAD_BYTES, UploadError, UploadExtractionError, UploadResult, upload_document


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    validate_startup()
    yield


app = FastAPI(title="Enterprise GraphRAG API", version="0.2.0", lifespan=lifespan)


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    top_k: int = Field(default=4, ge=1, le=12)
    filename: str | None = Field(default=None, min_length=1, max_length=100)


class StreamChatRequest(ChatRequest):
    mode: SearchMode = "standard"

    @model_validator(mode="after")
    def check_filename_scope(self):
        if self.mode in ("local-graph", "global-graph", "auto") and self.filename and self.filename.strip():
            raise ValueError("Filename filtering is available in Vector RAG.")
        return self


class EvaluationRequest(BaseModel):
    system: SearchMode = "standard"


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "stage": "naive-rag"}


@app.get("/api/corpus")
def corpus() -> dict:
    try:
        return corpus_status()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Qdrant is unavailable.") from exc


@app.get("/api/local-graph")
def local_graph() -> dict:
    try:
        return local_status()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Local graph search is unavailable.") from exc


@app.get("/api/communities")
def communities(document_id: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None) -> dict:
    try:
        return community_index_status(community_config_key(), document_id=document_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Community index status is unavailable.") from exc


@app.post("/api/ingest/communities")
def ingest_communities(document_id: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None) -> dict:
    try:
        return build_community_index(document_id=document_id)
    except CommunityIndexUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Community indexing failed. Check the graph and model settings.") from exc


@app.get("/api/questions")
def questions() -> list[Question]:
    try:
        return load_questions(Path("/app/evaluation/questions.json"))
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Test questions are unavailable.") from exc


@app.post("/api/evaluate")
def evaluate(request: EvaluationRequest | None = None) -> EvaluationRun:
    test_questions = questions()
    system = request.system if request else "standard"
    try:
        return evaluate_corpus(test_questions, system)
    except EvaluationUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except EvaluationConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/ingest/upload")
def ingest_upload(file: Annotated[UploadFile, File()], extract_graph: Annotated[bool, Form()] = False) -> UploadResult:
    try:
        content = file.file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) <= MAX_UPLOAD_BYTES:
            return upload_document(file.filename or "", content, extract_graph=extract_graph)
    except UploadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except UploadExtractionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The document could not be added to both search systems. Retry the same file.") from exc
    raise HTTPException(status_code=413, detail="The document exceeds the 10 MB limit.")


@app.post("/api/ingest/seed")
def ingest_seed() -> dict:
    try:
        return index_seed()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Indexing failed. Check backend logs and configuration.") from exc


@app.post("/api/chat", response_model=None)
def chat(request: ChatRequest) -> Answer:
    try:
        return answer(request.question, request.top_k, filename=request.filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="RAG request failed. Check backend logs and API credits.") from exc


@app.post("/api/chat/stream")
async def chat_stream(request: StreamChatRequest, connection: Request) -> StreamingResponse:
    async def events() -> AsyncGenerator[str, None]:
        try:
            if await connection.is_disconnected():
                return
            async with aclosing(stream_answer(request.question, request.top_k, request.mode, filename=request.filename)) as stream:
                async for event in stream:
                    if await connection.is_disconnected():
                        return
                    yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
        except Exception:
            error = {"type": "error", "message": "The answer could not be completed. Please try again."}
            yield "data: " + json.dumps(error) + "\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
