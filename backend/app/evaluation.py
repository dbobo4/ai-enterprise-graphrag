import logging
import traceback
from collections.abc import Callable
from datetime import datetime, timezone
from functools import partial
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from pydantic import TypeAdapter
from typing_extensions import NotRequired, TypedDict
from langchain_core.callbacks import get_usage_metadata_callback

from app.chat import answer_multi_step, auto_answer, with_local_fallback
from app.contracts import Answer, Calls, EvidenceStatus, RoutedMode, SearchDetails, SearchMode, SeedManifest, Source, TokenUsage, total_usage
from app.global_graph import global_answer
from app.graph_store import CommunityIndexUnavailable, current_extraction_snapshot, read_community_reports
from app.local_graph import local_status
from app.rag import answer, corpus_status, seed_manifest

logger = logging.getLogger(__name__)


class Question(TypedDict):
    id: str
    type: str
    question: str
    expected_answer: str
    required_sources: list[str]


QUESTION_SCHEMA = TypeAdapter(list[Question])


class Result(Question, SearchDetails):
    answer: str | None
    sources: list[Source]
    source_coverage: float | None
    error: str | None
    status: EvidenceStatus
    note: str | None
    calls: Calls | None
    response_time_seconds: float
    token_usage: NotRequired[TokenUsage]
    acceptable_modes: NotRequired[list[RoutedMode]]


class Summary(TypedDict):
    total: int
    successful: int
    average_source_coverage: float | None
    average_response_time_seconds: float | None
    incomplete: int
    calls: Calls | None


class Evaluation(TypedDict):
    results: list[Result]
    summary: Summary
    categories: dict[str, Summary]


class EvaluationRun(Evaluation):
    system: SearchMode
    corpus: SeedManifest
    completed_at: str
    graph_snapshot: NotRequired[str]


# Fixed before the Auto run. Each key binds the decision rubric to the original question wording.
ROUTING_RUBRIC: dict[tuple[str, str], list[RoutedMode]] = {
    ("Q01", "9305d18f7dd0"): ["standard", "local-graph"],
    ("Q02", "7fe4e3899360"): ["standard"],
    ("Q03", "b1ee11dc12bf"): ["standard"],
    ("Q04", "cb338c7dec6f"): ["standard"],
    ("Q05", "775f87b29fa6"): ["local-graph"],
    ("Q06", "e7a27715f0db"): ["local-graph"],
    ("Q07", "72cbe5591b54"): ["local-graph"],
    ("Q08", "a47bff087882"): ["local-graph"],
    ("Q09", "f860db1cbda7"): ["global-graph"],
    ("Q10", "f1b0f265eb50"): ["global-graph"],
    ("Q11", "cf2d1df4e679"): ["global-graph"],
    ("Q12", "efa328b7a498"): ["global-graph"],
}


def acceptable_modes(question: Question) -> list[RoutedMode]:
    wording = sha256(question["question"].encode()).hexdigest()[:12]
    return ROUTING_RUBRIC.get((question["id"], wording), [])


class EvaluationUnavailable(RuntimeError):
    pass


class EvaluationConflict(RuntimeError):
    pass


def load_questions(path: Path) -> list[Question]:
    return QUESTION_SCHEMA.validate_json(path.read_bytes())


def log_failure(question_id: str, system: str, error: Exception) -> None:
    # Record exception types, causes and code locations, never messages, inputs or credentials.
    causes, seen = [], set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        detail = type(error).__name__
        if isinstance(error, RuntimeError) and "event loop is closed" in str(error).casefold():
            detail += " (event_loop_closed)"
        status = getattr(error, "status_code", None)
        if isinstance(status, int):
            detail += f" (HTTP {status})"
        frames = []
        for frame in traceback.extract_tb(error.__traceback__)[-6:]:
            frames.append(f"{Path(frame.filename).name}:{frame.lineno}:{frame.name}")
        causes.append(f"{detail} at {' > '.join(frames) or 'unknown'}")
        if error.__cause__ is not None:
            error = error.__cause__
        elif error.__suppress_context__:
            break
        else:
            error = error.__context__
    logger.error("Evaluation %s %s failed: %s", system, question_id, " <- ".join(causes))


def summarize(results: list[Result]) -> Summary:
    successful = 0
    coverage = 0.0
    response_time = 0.0
    incomplete = 0
    calls: Calls | None = None
    for result in results:
        if result["error"] is not None:
            continue
        successful += 1
        if result["source_coverage"] is not None:
            coverage += result["source_coverage"]
        response_time += result["response_time_seconds"]
        if result.get("status", "complete") != "complete":
            incomplete += 1
        work = result["calls"]
        if work is None:
            continue
        if calls is None:
            calls = work.copy()
        else:
            for metric, count in work.items():
                calls[metric] += count

    return {
        "total": len(results), "successful": successful,
        "average_source_coverage": coverage / successful if successful else None,
        "average_response_time_seconds": response_time / successful if successful else None,
        "incomplete": incomplete, "calls": calls,
    }


def evaluate_question(question: Question, answer_question: Callable[[str, int], Answer],
                      system: SearchMode) -> Result:
    result: Result = {
        **question,
        "answer": None, "sources": [], "source_coverage": None, "error": None,
        "status": "error", "note": None, "calls": None, "response_time_seconds": 0.0,
    }
    if system == "auto":
        allowed = acceptable_modes(question)
        if allowed:
            result["acceptable_modes"] = allowed
    started = perf_counter()
    with get_usage_metadata_callback() as usage:
        try:
            response = answer_question(question["question"], 4)
            for field in ("subgraph", "retrieval", "routed_mode", "routing", "global_retrieval", "fallback"):
                if field in response:
                    result[field] = response[field]
            result["calls"] = response.get("calls")
            result["note"] = response.get("note")
            if response.get("status") == "error":
                result["error"] = result["note"] or "The selected search could not be completed."
            else:
                sources = response["sources"]
                retrieved = {source["source"] for source in sources}
                required = set(question["required_sources"])
                coverage = len(required & retrieved) / len(required) if required else 1.0
                result.update(answer=response["answer"], sources=sources, source_coverage=coverage,
                              status=response.get("status", "complete"))
                if result["status"] == "complete" and coverage < 1:
                    result["status"] = "partial" if sources else "missing"
                    result["note"] = "Some expected source documents were not retrieved."
        except Exception as exc:
            log_failure(question["id"], system, exc)
            result["error"] = "This question could not be evaluated."
    if usage.usage_metadata:
        result["token_usage"] = total_usage(usage.usage_metadata.values())
    result["response_time_seconds"] = perf_counter() - started
    return result


def summarize_evaluation(results: list[Result]) -> Evaluation:
    categories = {}
    for category in ("local", "multi-hop", "global"):
        categories[category] = summarize([result for result in results if result["type"] == category])

    return {"results": results, "summary": summarize(results), "categories": categories}


def run_evaluation(questions: list[Question], answer_question: Callable[[str, int], Answer], system: SearchMode = "standard") -> Evaluation:
    results = []
    for question in questions:
        results.append(evaluate_question(question, answer_question, system))
    return summarize_evaluation(results)


def evaluate_corpus(questions: list[Question], system: SearchMode) -> EvaluationRun:
    manifest = seed_manifest()
    snapshot = None
    graph_mode = system in ("local-graph", "global-graph", "auto")
    try:
        if system == "local-graph":
            ready = local_status()["ready"]
            respond = with_local_fallback
        elif system == "global-graph":
            read_community_reports(seed_only=True)
            ready = True
            respond = global_answer
        elif system == "auto":
            ready = True
            respond = auto_answer
        else:
            ready = corpus_status()["seed_ready"]
            respond = answer_multi_step if system == "multi-step" else partial(answer, seed_only=True)
        if ready and graph_mode:
            snapshot = current_extraction_snapshot()
    except CommunityIndexUnavailable as exc:
        raise EvaluationConflict(str(exc)) from exc
    except Exception as exc:
        label = {"local-graph": "Local graph", "global-graph": "Global graph", "auto": "Auto"}.get(system, "Vector")
        raise EvaluationUnavailable(f"{label} search is unavailable.") from exc
    if not ready:
        raise EvaluationConflict("Synchronize the built-in knowledge before evaluation.")
    result = run_evaluation(questions, respond, system=system)
    if seed_manifest() != manifest:
        raise EvaluationConflict("Built-in documents changed during evaluation. Run it again after synchronization.")
    if graph_mode and current_extraction_snapshot() != snapshot:
        raise EvaluationConflict("The knowledge graph changed during evaluation. Run it again after synchronization.")
    run: EvaluationRun = {**result, "system": system, "corpus": manifest,
                          "completed_at": datetime.now(timezone.utc).isoformat()}
    if snapshot is not None:
        run["graph_snapshot"] = snapshot
    return run
