import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from contextlib import aclosing, asynccontextmanager
from pathlib import Path
from threading import Event, Lock
from typing import Annotated

from anyio import to_thread
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator

from app.chat import stream_answer
from app.communities import build_community_index, community_config_key
from app.config import validate_startup
from app.contracts import Answer, SearchMode
from app.evaluation import EvaluationConflict, EvaluationRun, EvaluationUnavailable, Question, Result, evaluate_corpus, golden_set, load_questions
from app.contracts import EvaluationMode
from app.graph_store import CommunityIndexUnavailable, community_index_status
from app.local_graph import local_status
from app.rag import answer, corpus_status, index_seed
from app.uploads import MAX_UPLOAD_BYTES, UploadError, UploadExtractionError, UploadResult, upload_document


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    validate_startup()
    yield


evaluation_lock = Lock()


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
    system: EvaluationMode = "standard"
    judge: bool = True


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
    if not evaluation_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Another Evaluation is running.")
    try:
        test_questions = questions()
        if request is None:
            return evaluate_corpus(test_questions, "standard")
        return evaluate_corpus(test_questions, request.system, judge=request.judge)
    except EvaluationUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except EvaluationConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        evaluation_lock.release()


@app.post("/api/evaluate/stream")
async def evaluate_stream(request: EvaluationRequest) -> StreamingResponse:
    test_questions = questions()

    async def events() -> AsyncGenerator[str, None]:
        if not evaluation_lock.acquire(blocking=False):
            yield "data: " + json.dumps({"type": "error", "message": "Another Evaluation is running."}) + "\n\n"
            return
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict] = asyncio.Queue()
        cancelled = Event()

        def send(event: dict) -> None:
            if not cancelled.is_set():
                loop.call_soon_threadsafe(queue.put_nowait, event)

        def completed(result: Result) -> None:
            failed = bool(result["error"]) or any(metric.get("error") for metric in result.get("metrics", {}).values())
            send({"type": "progress", "failed": failed})

        def run() -> None:
            try:
                evaluation = evaluate_corpus(test_questions, request.system, request.judge, completed, cancelled.is_set)
                terminal = {"type": "done", "evaluation": evaluation}
            except (EvaluationUnavailable, EvaluationConflict) as exc:
                terminal = {"type": "error", "message": str(exc)}
            except InterruptedError:
                terminal = {"type": "error", "message": "Evaluation was cancelled."}
            except Exception as exc:
                logging.getLogger(__name__).error("Evaluation stream failed (%s).", type(exc).__name__)
                terminal = {"type": "error", "message": "Evaluation could not be completed. Check backend logs."}
            finally:
                evaluation_lock.release()
            send(terminal)

        worker = asyncio.create_task(to_thread.run_sync(run))
        try:
            yield "data: " + json.dumps({"type": "start", "total": len(test_questions)}) + "\n\n"
            while True:
                event = await queue.get()
                yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
                if event["type"] in ("done", "error"):
                    return
        finally:
            cancelled.set()
            if worker.done():
                worker.result()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@app.get("/api/evaluation/golden-set")
def evaluation_golden_set() -> dict:
    return golden_set(questions())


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
