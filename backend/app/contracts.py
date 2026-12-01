from collections.abc import Iterable
from contextvars import ContextVar
from typing import Literal, NotRequired

from typing_extensions import TypedDict


RoutedMode = Literal["standard", "local-graph", "global-graph", "drift"]
SearchMode = RoutedMode | Literal["multi-step", "ppr", "auto"]
GlobalSelection = Literal["static", "dynamic", "hierarchical"]
GlobalControl = Literal["global-static", "global-dynamic", "global-hierarchical"]
GLOBAL_CONTROLS: dict[GlobalControl, GlobalSelection] = {
    "global-static": "static", "global-dynamic": "dynamic", "global-hierarchical": "hierarchical",
}
EvaluationMode = SearchMode | GlobalControl | Literal["pure-local", "standard-rerank", "auto-cost", "hybrid", "drift-off"]
EvidenceStatus = Literal["complete", "partial", "missing", "insufficient", "error"]


class Source(TypedDict):
    source: str
    chunk: int
    reference: str
    snippet: str


class CommunityReport(TypedDict):
    id: str
    title: str
    summary: str
    sources: list[Source]
    parent: NotRequired[str | None]


class GraphNode(TypedDict):
    id: str
    label: str
    name: str


class GraphEdge(TypedDict):
    start: str
    kind: str
    end: str


class Subgraph(TypedDict):
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class Retrieval(TypedDict):
    frontier_sizes: NotRequired[list[int]]
    neighbor_limited: NotRequired[bool]
    node_limited: NotRequired[bool]
    edge_limited: NotRequired[bool]
    anchors: int
    candidate_nodes: int
    candidate_edges: int
    ranked_nodes: int
    ranked_edges: int
    used_nodes: int
    used_edges: int
    context_tokens: int
    top_k_limited: bool
    token_budget_limited: bool


class TokenUsage(TypedDict):
    input_tokens: int
    output_tokens: int
    total_tokens: int


def total_usage(usage_by_model: Iterable[TokenUsage]) -> TokenUsage:
    totals: TokenUsage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    for usage in usage_by_model:
        totals["input_tokens"] += usage["input_tokens"]
        totals["output_tokens"] += usage["output_tokens"]
        totals["total_tokens"] += usage["total_tokens"]
    return totals


class Routing(TypedDict):
    seconds: float
    calls: int
    usage: NotRequired[TokenUsage]


class GlobalRetrieval(TypedDict):
    selection: NotRequired[GlobalSelection]
    selection_calls: NotRequired[int]
    reports_considered: NotRequired[int]
    map_calls: NotRequired[int]
    reduce_calls: NotRequired[int]
    reports_available: int
    reports_selected: int
    positive_answers: int
    used_answers: int
    context_tokens: int


class DriftStep(TypedDict):
    question: str
    quote: str
    reference: str
    vector_fallback: bool


class DriftRetrieval(TypedDict):
    exploration: bool
    reports_selected: int
    selection_calls: int
    primer_calls: int
    refinement_calls: int
    final_calls: int
    steps: list[DriftStep]
    stop_reason: str
    context_tokens: int


class PPRRetrieval(TypedDict):
    damping: float
    ranked_entities: int
    projection_seconds: float
    pagerank_seconds: float


class SearchDetails(TypedDict, total=False):
    subgraph: Subgraph
    retrieval: Retrieval
    global_retrieval: GlobalRetrieval
    drift_retrieval: DriftRetrieval
    ppr_retrieval: PPRRetrieval
    hybrid_modes: list[str]
    routed_mode: RoutedMode
    routing: Routing
    fallback: Literal["standard"]


class SourcesEvent(SearchDetails):
    type: Literal["sources"]
    sources: list[Source]
    top_k: int


class TokenEvent(TypedDict):
    type: Literal["token"]
    text: str


class DoneEvent(TypedDict):
    type: Literal["done"]


class ErrorEvent(TypedDict):
    type: Literal["error"]
    message: str


ChatEvent = SourcesEvent | TokenEvent | DoneEvent | ErrorEvent


class Calls(TypedDict):
    llm: int
    vector_searches: int
    graph_queries: int


class Answer(SearchDetails):
    answer: str
    sources: list[Source]
    top_k: int
    status: EvidenceStatus
    calls: Calls
    note: NotRequired[str | None]


class SeedManifest(TypedDict):
    documents: int
    chunks: int
    top_k: int
    fingerprint: str


class SearchEvidence(TypedDict, total=False):
    context: list[str]
    retrieved_sources: list[str]
    ranked_sources: list[str] | None
    admitted_report_refs: dict[str, list[str]]
    original_context: list[str]
    intermediate_context: list[str]
    rerank_seconds: float
    rerank_load_seconds: float
    vector_candidates: list[dict]
    vector_retrieval_seconds: float
    embedding_calls: int
    embedding_model: str
    embedding_tokens: int | None


# Set only by the seed Evaluation for one question and reset before metrics run.
evaluation_evidence: ContextVar[SearchEvidence | None] = ContextVar("evaluation_evidence", default=None)
