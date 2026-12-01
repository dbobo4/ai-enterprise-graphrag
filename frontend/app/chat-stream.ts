export type Source = { source: string; chunk: number; reference: string; snippet: string };
export type RoutedMode = "standard" | "local-graph" | "global-graph" | "drift";
export type SearchMode = RoutedMode | "multi-step" | "auto" | "ppr";
export type GraphNode = { id: string; label: string; name: string };
export type Subgraph = { nodes: GraphNode[]; edges: { start: string; kind: string; end: string }[] };
export type Retrieval = {
  anchors: number; candidate_nodes: number; candidate_edges: number; ranked_nodes: number; ranked_edges: number;
  used_nodes: number; used_edges: number; context_tokens: number; top_k_limited: boolean; token_budget_limited: boolean;
  frontier_sizes?: number[]; neighbor_limited?: boolean; node_limited?: boolean; edge_limited?: boolean;
};
export type GraphEvidence = { subgraph?: Subgraph; retrieval?: Retrieval };
export type TokenUsage = { input_tokens: number; output_tokens: number; total_tokens: number };
export type DriftRetrieval = {
  exploration?: boolean;
  reports_selected: number; selection_calls: number; primer_calls: number; refinement_calls: number; final_calls: number;
  steps: { question: string; quote: string; reference: string; vector_fallback: boolean }[];
  stop_reason: string; context_tokens: number;
};
export type PPRRetrieval = { damping: number; ranked_entities: number; projection_seconds: number; pagerank_seconds: number };
export type SearchDetails = {
  routed_mode?: RoutedMode;
  fallback?: "standard";
  routing?: { seconds: number; calls: number; usage?: TokenUsage };
  drift_retrieval?: DriftRetrieval;
  ppr_retrieval?: PPRRetrieval;
  hybrid_modes?: string[];
  global_retrieval?: {
    selection?: "static" | "dynamic" | "hierarchical";
    selection_calls?: number; reports_considered?: number; map_calls?: number; reduce_calls?: number;
    reports_available: number; reports_selected: number; positive_answers: number; used_answers: number; context_tokens: number;
  };
};
export type ChatEvent =
  | ({ type: "sources"; sources: Source[]; top_k: number } & GraphEvidence & SearchDetails)
  | { type: "token"; text: string }
  | { type: "done" }
  | { type: "error"; message: string };

export function requestChat(question: string, mode: SearchMode, signal: AbortSignal, filename?: string) {
  return fetch("/api/chat/stream", {
    method: "POST", headers: { "Content-Type": "application/json" }, signal,
    body: JSON.stringify({
      question, top_k: 4, mode,
      filename: mode === "standard" || mode === "multi-step" ? filename?.trim() || undefined : undefined,
    }),
  });
}

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" ? value as Record<string, unknown> : null;
}

function checkSubgraph(value: unknown) {
  const graph = record(value);
  if (!Array.isArray(graph?.nodes) || !Array.isArray(graph.edges)) throw new Error("Invalid chat subgraph.");
  const ids = new Set<string>();
  for (const item of graph.nodes) {
    const node = record(item);
    if (!node || typeof node.id !== "string" || typeof node.label !== "string" || typeof node.name !== "string" ||
        ids.has(node.id)) throw new Error("Invalid chat subgraph node.");
    ids.add(node.id);
  }
  for (const item of graph.edges) {
    const edge = record(item);
    if (!edge || typeof edge.start !== "string" || typeof edge.kind !== "string" || typeof edge.end !== "string" ||
        !ids.has(edge.start) || !ids.has(edge.end)) throw new Error("Invalid chat subgraph edge.");
  }
}

function counts(value: unknown, fields: string[]) {
  const object = record(value);
  if (!object) return false;
  for (const field of fields) {
    const count = object[field];
    if (typeof count !== "number" || !Number.isInteger(count) || count < 0) return false;
  }
  return true;
}

function checkRetrieval(value: unknown) {
  const retrieval = record(value);
  if (!retrieval || !counts(retrieval, ["anchors", "candidate_nodes", "candidate_edges", "ranked_nodes", "ranked_edges",
    "used_nodes", "used_edges", "context_tokens"]) || typeof retrieval.top_k_limited !== "boolean" ||
    typeof retrieval.token_budget_limited !== "boolean") {
    throw new Error("Invalid chat retrieval.");
  }
  if ("frontier_sizes" in retrieval && (!Array.isArray(retrieval.frontier_sizes)
      || retrieval.frontier_sizes.some(n => !Number.isInteger(n) || n < 0))) throw new Error("Invalid frontier sizes.");
  for (const limit of ["neighbor_limited", "node_limited", "edge_limited"]) {
    if (limit in retrieval && typeof retrieval[limit] !== "boolean") throw new Error("Invalid graph limit.");
  }
}

function decodeEvent(data: string): ChatEvent {
  const event = record(JSON.parse(data));
  if (event?.type === "done") return { type: "done" };
  if (event?.type === "token" && typeof event.text === "string") return { type: "token", text: event.text };
  if (event?.type === "error" && typeof event.message === "string") return { type: "error", message: event.message };
  if (event?.type === "sources" && Array.isArray(event.sources) && Number.isInteger(event.top_k)) {
    for (const item of event.sources) {
      const source = record(item);
      if (!source || typeof source.source !== "string" || !Number.isInteger(source.chunk) ||
          typeof source.reference !== "string" || typeof source.snippet !== "string") {
        throw new Error("Invalid chat source.");
      }
    }
    if ("subgraph" in event) checkSubgraph(event.subgraph);
    if ("fallback" in event && (event.fallback !== "standard" || "subgraph" in event)) {
      throw new Error("Invalid chat fallback.");
    }
    if ("retrieval" in event) checkRetrieval(event.retrieval);
    if ("routed_mode" in event && event.routed_mode !== "standard" && event.routed_mode !== "local-graph" &&
        event.routed_mode !== "global-graph" && event.routed_mode !== "drift") throw new Error("Invalid chat route.");
    if ("routing" in event) {
      const routing = record(event.routing);
      if (!routing || !counts(routing, ["calls"]) || typeof routing.seconds !== "number" ||
          !Number.isFinite(routing.seconds) || routing.seconds < 0 ||
          ("usage" in routing && !counts(routing.usage, ["input_tokens", "output_tokens", "total_tokens"]))) {
        throw new Error("Invalid chat routing metrics.");
      }
    }
    if ("global_retrieval" in event && !counts(event.global_retrieval,
      ["reports_available", "reports_selected", "positive_answers", "used_answers", "context_tokens"])) {
      throw new Error("Invalid chat global retrieval.");
    }
    if ("drift_retrieval" in event) {
      const drift = record(event.drift_retrieval);
      if (!drift || !counts(drift, ["reports_selected", "selection_calls", "primer_calls", "refinement_calls", "final_calls", "context_tokens"])
          || typeof drift.stop_reason !== "string" || !Array.isArray(drift.steps)) throw new Error("Invalid DRIFT retrieval.");
      for (const item of drift.steps) {
        const step = record(item);
        if (!step || typeof step.question !== "string" || typeof step.quote !== "string" ||
            typeof step.reference !== "string" || typeof step.vector_fallback !== "boolean") {
          throw new Error("Invalid DRIFT follow-up.");
        }
      }
    }
    if ("ppr_retrieval" in event) {
      const ppr = record(event.ppr_retrieval);
      if (!ppr || !counts(ppr, ["ranked_entities"]) || typeof ppr.damping !== "number" || !(ppr.damping > 0 && ppr.damping < 1)
          || typeof ppr.projection_seconds !== "number" || !Number.isFinite(ppr.projection_seconds) || ppr.projection_seconds < 0
          || typeof ppr.pagerank_seconds !== "number" || !Number.isFinite(ppr.pagerank_seconds) || ppr.pagerank_seconds < 0) {
        throw new Error("Invalid PPR retrieval.");
      }
    }
    return event as ChatEvent;
  }
  throw new Error("Invalid chat event.");
}

export async function readChatStream(response: Response, onEvent: (event: ChatEvent) => void, signal: AbortSignal) {
  if (!response.ok) throw new Error("The answer could not be started.");
  await readEventStream(response, data => {
    const event = decodeEvent(data);
    onEvent(event);
    if (event.type === "error") throw new Error(event.message);
    return event.type === "done";
  }, signal);
}

export async function readEventStream(response: Response, onData: (data: string) => boolean, signal: AbortSignal) {
  signal.throwIfAborted();
  if (!response.body) throw new Error("The response stream is unavailable.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  const cancel = () => { void reader.cancel().catch(() => {}); };
  signal.addEventListener("abort", cancel, { once: true });
  try {
    while (true) {
      const { value, done } = await reader.read();
      signal.throwIfAborted();
      if (done) throw new Error("The response was interrupted.");
      buffer += decoder.decode(value, { stream: true });
      while (true) {
        const boundary = /\r?\n\r?\n/.exec(buffer);
        if (!boundary) break;
        signal.throwIfAborted();
        const frame = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        let data = "";
        for (const line of frame.split(/\r?\n/)) {
          if (line.startsWith("data:")) data += line.slice(5).trimStart() + "\n";
        }
        if (data && onData(data)) return;
      }
    }
  } finally {
    signal.removeEventListener("abort", cancel);
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
