from collections.abc import Iterable
from typing import Literal, NotRequired

from typing_extensions import TypedDict


SearchMode = Literal["standard", "multi-step", "local-graph", "global-graph", "auto"]
RoutedMode = Literal["standard", "local-graph", "global-graph"]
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
    reports_available: int
    reports_selected: int
    positive_answers: int
    used_answers: int
    context_tokens: int


class SearchDetails(TypedDict, total=False):
    subgraph: Subgraph
    retrieval: Retrieval
    global_retrieval: GlobalRetrieval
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
