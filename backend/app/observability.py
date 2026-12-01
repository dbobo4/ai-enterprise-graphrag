"""Export opt-in HelioWorks Evaluation runs through the Langfuse SDK."""

import json
import logging
import os
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING

from anyio import to_thread

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig
    from langfuse import Langfuse, LangfuseSpan

    from app.evaluation import Question, Result


_client: ContextVar["Langfuse | None"] = ContextVar("seed_experiment", default=None)
LOGGER = logging.getLogger(__name__)
HELIOWORKS_FINGERPRINT = "6fd8e98eb86f7ef2a17e598707d155107583b93138b24f95b12173769fffe2bf"
CLOUD_URLS = (
    "https://cloud.langfuse.com",
    "https://us.cloud.langfuse.com",
    "https://jp.cloud.langfuse.com",
    "https://hipaa.cloud.langfuse.com",
)


def langchain_config(name: str, seed_only: bool) -> "RunnableConfig":
    client = _client.get() if seed_only else None
    if client is None:
        return {}
    from langfuse.langchain import CallbackHandler

    trace_context = {"trace_id": client.get_current_trace_id(), "parent_span_id": client.get_current_observation_id()}
    return {
        "run_name": name,
        "callbacks": [CallbackHandler(public_key=os.environ["LANGFUSE_PUBLIC_KEY"].strip(), trace_context=trace_context)],
    }


@contextmanager
def evaluation_span(name: str, seed_only: bool) -> Iterator["LangfuseSpan | None"]:
    client = _client.get() if seed_only else None
    if client is None:
        yield None
        return
    with client.start_as_current_observation(name=name) as span:
        yield span


def _official_dataset(questions: list["Question"], identity: dict) -> set[str]:
    from app import rag
    from app.evaluation import load_questions

    if identity.get("corpus", {}).get("fingerprint") != HELIOWORKS_FINGERPRINT:
        return set()
    if rag.seed_manifest()["fingerprint"] != HELIOWORKS_FINGERPRINT:
        return set()
    path = Path("/app/evaluation/questions.json")
    if not path.is_file():
        path = Path(__file__).resolve().parents[2] / "evaluation" / "questions.json"
    original = {question["id"]: question for question in load_questions(path)}
    if not questions or any(original.get(question["id"]) != question for question in questions):
        return set()
    if len({question["id"] for question in questions}) != len(questions):
        return set()
    return {path.relative_to(rag.SEED_DIR).as_posix() for path in rag.SEED_DIR.rglob("*.md")}


def run_experiment(identity: dict, questions: list["Question"], evaluate: Callable[["Question"], "Result"],
                   mode: str, replay: bool = False, workers: int = 1) -> tuple[list["Result"], str]:
    """Run and return local results even when optional Cloud delivery fails."""
    completed: dict[str, "Result"] = {}
    task_errors: dict[str, Exception] = {}
    status = "disabled"
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    secret_key = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    if public_key or secret_key:
        base_url = os.getenv("LANGFUSE_BASE_URL", "").strip().rstrip("/") or CLOUD_URLS[0]
        try:
            if not public_key or not secret_key or base_url not in CLOUD_URLS:
                status = "invalid-configuration"
            elif os.getenv("LANGFUSE_TRACING_ENABLED", "true").lower() != "false":
                sources = _official_dataset(questions, identity)
                if sources:
                    status = _cloud_experiment(identity, questions, evaluate, mode, replay, completed, task_errors,
                                               sources, public_key, secret_key, base_url, workers)
                else:
                    status = "seed-scope-required"
        except Exception as exc:
            LOGGER.warning("Langfuse experiment delivery failed (%s).", type(exc).__name__)
            status = "failed"
    if task_errors:
        # A paid search that already started inside the SDK must never be attempted again here.
        raise next(iter(task_errors.values()))
    pending = [question for question in questions if question["id"] not in completed]
    if workers > 1 and len(pending) > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for question, result in zip(pending, pool.map(evaluate, pending), strict=True):
                completed[question["id"]] = result
    else:
        for question in pending:
            completed[question["id"]] = evaluate(question)
    return [completed[question["id"]] for question in questions], status


def _cloud_experiment(identity: dict, questions: list["Question"], evaluate: Callable[["Question"], "Result"],
                      mode: str, replay: bool, completed: dict, task_errors: dict, sources: set[str],
                      public_key: str, secret_key: str, base_url: str, workers: int) -> str:
    from langfuse import Langfuse
    from opentelemetry.sdk.trace import TracerProvider

    from app.evaluation import summarize

    # SDK startup emits the public key at INFO. Keep transport warnings visible.
    logging.getLogger("langfuse").setLevel(logging.WARNING)
    client = Langfuse(public_key=public_key, secret_key=secret_key, base_url=base_url,
                      tracer_provider=TracerProvider(), timeout=5)
    if not client.auth_check():
        return "failed"
    by_id = {question["id"]: question for question in questions}
    data = []
    for question in questions:
        data.append({"input": question["question"], "expected_output": question["expected_answer"],
                     "metadata": {"question_id": question["id"], "category": question["type"]}})
    export_rejected = False

    async def task(*, item: dict) -> dict:
        nonlocal export_rejected
        question = by_id[item["metadata"]["question_id"]]
        token = _client.set(None if replay else client)
        try:
            result = await to_thread.run_sync(evaluate, question)
        except Exception as exc:
            task_errors[question["id"]] = exc
            raise RuntimeError("The evaluation task failed.") from None
        finally:
            _client.reset(token)
        completed[question["id"]] = result
        if (any(result.get(field) != question[field] for field in ("id", "question", "expected_answer", "required_sources"))
                or any(source["source"] not in sources for source in result["sources"])):
            export_rejected = True
            return {"error": "Result outside the approved Golden Set or corpus."}
        output = {"question_id": question["id"]}
        for field in ("answer", "status", "error", "metrics", "response_time_seconds", "calls", "token_usage",
                      "cost_usd", "judge_seconds", "judge_calls", "judge_token_usage", "judge_cost_usd", "fallback", "routed_mode",
                      "embedding_calls", "embedding_tokens", "rerank_seconds", "rerank_load_seconds"):
            if field in result:
                output[field] = result[field]
        return output

    def item_scores(*, output: dict, **_) -> list[dict]:
        scores = []
        for name, result in output.get("metrics", {}).items():
            if result["score"] is not None:
                scores.append({"name": name, "value": result["score"], "comment": result.get("reason")})
        return scores

    def run_scores(*, item_results: list, **_) -> list[dict]:
        rows = [completed[item.output["question_id"]] for item in item_results if "question_id" in item.output]
        summary = summarize(rows)
        scores = [{"name": "measured_questions", "value": summary["successful"]}]
        for name, metric in summary.get("metrics", {}).items():
            if metric["mean"] is not None:
                scores.append({"name": name, "value": metric["mean"], "comment": f'{metric["measured"]} scored questions'})
        for name in ("average_response_time_seconds", "cost_usd", "judge_cost_usd"):
            if summary.get(name) is not None:
                scores.append({"name": name, "value": summary[name]})
        return scores

    metadata = {"mode": mode, "measurement": "replayed" if replay else "live"}
    for field in ("corpus", "golden_set", "graph_snapshot", "community_snapshot", "hybrid"):
        if field in identity:
            metadata[field] = json.dumps(identity[field], ensure_ascii=False)
    settings = identity.get("settings", {})
    fields = ("chat_model", "embedding_model", "judge_model", "local_top_k", "local_hops", "local_token_budget",
              "graph_chunk_size", "pipeline_sha256", "drift", "ppr")
    for field in fields:
        if field in settings:
            value = settings[field]
            metadata[field] = json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else str(value)
    run = client.run_experiment(name=f"HelioWorks {mode}", data=data, task=task, evaluators=[item_scores],
                                run_evaluators=[run_scores], metadata=metadata, max_concurrency=workers)
    if export_rejected or not run.experiment_url or len(run.item_results) != len(questions) or not client.auth_check():
        return "failed"
    LOGGER.info("Langfuse %s experiment submitted: %s", mode, run.experiment_url)
    # SDK export is asynchronous. This status leaves Cloud visibility for a separate verification.
    return "pending-confirmation"
