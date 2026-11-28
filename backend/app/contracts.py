from typing import Literal, NotRequired

from typing_extensions import TypedDict


SearchMode = Literal["standard", "multi-step", "graph", "local-graph"]
EvidenceStatus = Literal["complete", "partial", "missing", "insufficient", "unsupported", "error"]


class Source(TypedDict):
    source: str
    chunk: int
    reference: str
    snippet: str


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


class SourcesEvent(TypedDict):
    type: Literal["sources"]
    sources: list[Source]
    top_k: int
    subgraph: NotRequired[Subgraph]
    retrieval: NotRequired[Retrieval]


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


class Answer(TypedDict):
    answer: str
    sources: list[Source]
    top_k: int
    status: EvidenceStatus
    calls: Calls
    note: NotRequired[str | None]
    subgraph: NotRequired[Subgraph]
    retrieval: NotRequired[Retrieval]


class SeedManifest(TypedDict):
    documents: int
    chunks: int
    top_k: int
    fingerprint: str
