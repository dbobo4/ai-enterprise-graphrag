export type Source = { source: string; chunk: number; reference: string; snippet: string };
export type SearchSystem = "vector" | "graph" | "local-graph";
export type VectorMode = "standard" | "multi-step";
export type GraphNode = { id: string; label: string; name: string };
export type GraphEdge = { start: string; kind: string; end: string };
export type Subgraph = { nodes: GraphNode[]; edges: GraphEdge[] };
export type Retrieval = {
  anchors: number; candidate_nodes: number; candidate_edges: number; ranked_nodes: number; ranked_edges: number;
  used_nodes: number; used_edges: number; context_tokens: number; top_k_limited: boolean; token_budget_limited: boolean;
};
export type GraphEvidence = { subgraph?: Subgraph; retrieval?: Retrieval };
export type ChatEvent =
  | ({ type: "sources"; sources: Source[]; top_k: number } & GraphEvidence)
  | { type: "token"; text: string }
  | { type: "done" }
  | { type: "error"; message: string };

export function requestChat(question: string, system: SearchSystem, mode: VectorMode, signal: AbortSignal, filename?: string) {
  return fetch("/api/chat/stream", {
    method: "POST", headers: { "Content-Type": "application/json" }, signal,
    body: JSON.stringify({ question, top_k: 4, mode: system === "vector" ? mode : system, filename: system === "graph" ? filename : undefined }),
  });
}

function decodeSubgraph(value: unknown): Subgraph {
  if (!value || typeof value !== "object" || !("nodes" in value) || !Array.isArray(value.nodes) ||
      !("edges" in value) || !Array.isArray(value.edges)) throw new Error("Invalid chat subgraph.");
  const nodes: GraphNode[] = [];
  const ids = new Set<string>();
  for (const node of value.nodes as unknown[]) {
    if (!node || typeof node !== "object" || !("id" in node) || typeof node.id !== "string" ||
        !("label" in node) || typeof node.label !== "string" || !("name" in node) || typeof node.name !== "string" ||
        ids.has(node.id)) throw new Error("Invalid chat subgraph node.");
    ids.add(node.id);
    nodes.push({ id: node.id, label: node.label, name: node.name });
  }
  const edges: GraphEdge[] = [];
  for (const edge of value.edges as unknown[]) {
    if (!edge || typeof edge !== "object" || !("start" in edge) || typeof edge.start !== "string" ||
        !("kind" in edge) || typeof edge.kind !== "string" || !("end" in edge) || typeof edge.end !== "string" ||
        !ids.has(edge.start) || !ids.has(edge.end)) throw new Error("Invalid chat subgraph edge.");
    edges.push({ start: edge.start, kind: edge.kind, end: edge.end });
  }
  return { nodes, edges };
}

function decodeRetrieval(value: unknown): Retrieval {
  if (!value || typeof value !== "object") throw new Error("Invalid chat retrieval.");
  const fields = ["anchors", "candidate_nodes", "candidate_edges", "ranked_nodes", "ranked_edges",
    "used_nodes", "used_edges", "context_tokens"] as const;
  for (const field of fields) {
    const count = (value as Record<string, unknown>)[field];
    if (typeof count !== "number" || !Number.isInteger(count) || count < 0) throw new Error("Invalid chat retrieval.");
  }
  if (!("top_k_limited" in value) || typeof value.top_k_limited !== "boolean" ||
      !("token_budget_limited" in value) || typeof value.token_budget_limited !== "boolean") {
    throw new Error("Invalid chat retrieval.");
  }
  return value as Retrieval;
}

function decodeEvent(data: string): ChatEvent {
  const event: unknown = JSON.parse(data);
  if (!event || typeof event !== "object" || !("type" in event)) throw new Error("Invalid chat event.");
  if (event.type === "done") return { type: "done" };
  if (event.type === "token" && "text" in event && typeof event.text === "string") return { type: "token", text: event.text };
  if (event.type === "error" && "message" in event && typeof event.message === "string") return { type: "error", message: event.message };
  if (event.type === "sources" && "sources" in event && Array.isArray(event.sources) &&
      "top_k" in event && typeof event.top_k === "number" && Number.isInteger(event.top_k)) {
    const sources: Source[] = [];
    for (const item of event.sources as unknown[]) {
      if (!item || typeof item !== "object" || !("source" in item) || typeof item.source !== "string" ||
          !("chunk" in item) || typeof item.chunk !== "number" || !Number.isInteger(item.chunk) ||
          !("reference" in item) || typeof item.reference !== "string" || !("snippet" in item) || typeof item.snippet !== "string") {
        throw new Error("Invalid chat source.");
      }
      sources.push({ source: item.source, chunk: item.chunk, reference: item.reference, snippet: item.snippet });
    }
    const result: Extract<ChatEvent, { type: "sources" }> = { type: "sources", sources, top_k: event.top_k };
    if ("subgraph" in event) result.subgraph = decodeSubgraph(event.subgraph);
    if ("retrieval" in event) result.retrieval = decodeRetrieval(event.retrieval);
    return result;
  }
  throw new Error("Invalid chat event.");
}

export async function readChatStream(response: Response, onEvent: (event: ChatEvent) => void, signal: AbortSignal) {
  signal.throwIfAborted();
  if (!response.ok || !response.body) throw new Error("The answer could not be started.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  const cancel = () => { void reader.cancel().catch(() => {}); };
  signal.addEventListener("abort", cancel, { once: true });
  try {
    while (true) {
      const { value, done } = await reader.read();
      signal.throwIfAborted();
      if (done) throw new Error("The answer was interrupted.");
      buffer += decoder.decode(value, { stream: true });
      buffer = buffer.replace(/\r\n/g, "\n");
      let boundary = buffer.indexOf("\n\n");
      while (boundary >= 0) {
        signal.throwIfAborted();
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        let data = "";
        for (const line of frame.split("\n")) {
          if (line.startsWith("data:")) data += line.slice(5).trimStart() + "\n";
        }
        if (data) {
          const event = decodeEvent(data);
          onEvent(event);
          if (event.type === "error") throw new Error(event.message);
          if (event.type === "done") return;
        }
        boundary = buffer.indexOf("\n\n");
      }
    }
  } finally {
    signal.removeEventListener("abort", cancel);
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
