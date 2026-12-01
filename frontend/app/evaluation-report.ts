import type { GraphEvidence, Retrieval, RoutedMode, SearchDetails, SearchMode, Source, Subgraph, TokenUsage } from "./chat-stream";

export const evaluationNames: Record<SearchMode, string> = {
  standard: "Standard RAG", "multi-step": "Multi-step RAG", "local-graph": "Local Graph RAG",
  "global-graph": "Global Graph RAG", auto: "Auto",
};
export const searchModes = Object.keys(evaluationNames) as SearchMode[];
export const comparisonModes = ["standard", "local-graph", "global-graph"] as const;
export const supplementaryModes = ["multi-step", "auto"] as const;
export type Question = { id: string; type: string; question: string; expected_answer: string; required_sources: string[] };
type Calls = { llm: number; vector_searches: number; graph_queries: number };
type Result = Question & GraphEvidence & SearchDetails & {
  answer: string | null; sources: Source[]; source_coverage: number | null; response_time_seconds: number;
  error: string | null; status: string; note: string | null; calls: Calls | null; token_usage?: TokenUsage;
  acceptable_modes?: RoutedMode[];
};
type Summary = {
  total: number; successful: number; incomplete: number;
  average_source_coverage: number | null; average_response_time_seconds: number | null; calls: Calls | null;
};
export type Evaluation = {
  system: SearchMode; results: Result[]; summary: Summary; categories: Record<string, Summary>; completed_at: string;
  corpus: { documents: number; chunks: number; top_k: number; fingerprint: string };
  graph_snapshot?: string;
};
export type Evaluations = Partial<Record<SearchMode, Evaluation>>;
type Comparison = Evaluations & Record<RoutedMode, Evaluation>;

const evidenceStatuses: Record<string, string> = {
  complete: "Expected sources found", partial: "Some expected sources missing", missing: "No usable evidence",
  insufficient: "Intermediate evidence unverified", unsupported: "Question unsupported", error: "Request failed",
};

export function* evaluationSummaries(evaluations: Evaluations) {
  for (const mode of [...comparisonModes, ...supplementaryModes]) {
    const run = evaluations[mode];
    if (!run) continue;
    for (const [category, summary] of Object.entries({ Overall: run.summary, ...run.categories })) {
      yield { mode, category, summary };
    }
  }
}

export function coverage(value: number | null) { return value === null ? "—" : `${(value * 100).toFixed(1)}%`; }
export function seconds(value: number | null) { return value === null ? "—" : `${value.toFixed(2)} s`; }

export function evidenceStatus(status: string, mode?: SearchMode) {
  if (status === "insufficient" && mode === "global-graph") return "Insufficient report evidence";
  if (status === "insufficient" && mode === "local-graph") return "Insufficient graph evidence";
  return evidenceStatuses[status] ?? status;
}

export function work(calls: Calls | null) {
  if (!calls) return "Call counts unavailable";
  const parts = [`${calls.llm} model calls`];
  if (calls.vector_searches) parts.push(`${calls.vector_searches} vector searches`);
  if (calls.graph_queries) parts.push(`${calls.graph_queries} graph queries`);
  return parts.join(", ");
}

export function tokens(usage: TokenUsage) {
  return `${usage.total_tokens} model tokens (${usage.input_tokens} input, ${usage.output_tokens} output)`;
}

export function routingSummary(results: Result[]) {
  let correct = 0, incorrect = 0, unavailable = 0;
  for (const result of results) {
    if (!result.acceptable_modes?.length) continue;
    if (!result.routed_mode) unavailable++;
    else if (result.acceptable_modes.includes(result.routed_mode)) correct++;
    else incorrect++;
  }
  const total = correct + incorrect;
  if (!total && !unavailable) return null;
  return `${correct} correct, ${incorrect} incorrect, ${unavailable} unavailable · Accuracy ${coverage(total ? correct / total : null)}`;
}

export function routeDetails(result: SearchDetails & { acceptable_modes?: RoutedMode[] }) {
  const details = [];
  if (result.routed_mode) details.push(`Selected ${evaluationNames[result.routed_mode]}`);
  if (result.fallback) details.push("Standard RAG fallback after insufficient graph evidence");
  if (result.acceptable_modes?.length) {
    const label = `Accepted routes ${result.acceptable_modes.map(mode => evaluationNames[mode]).join(", ")}`;
    const correct = result.routed_mode && result.acceptable_modes.includes(result.routed_mode);
    details.push(result.routed_mode ? `${label} (${correct ? "correct" : "incorrect"})` : label);
  }
  if (result.routing) {
    details.push(`Routing ${seconds(result.routing.seconds)}, ${result.routing.calls} model call`);
    if (result.routing.usage) details.push(tokens(result.routing.usage));
  }
  return details.join(" · ");
}

export function globalSummary(retrieval: NonNullable<SearchDetails["global_retrieval"]>) {
  return `Reports mapped ${retrieval.reports_selected}/${retrieval.reports_available} · Useful parts ${retrieval.positive_answers}, used ${retrieval.used_answers} · Context ${retrieval.context_tokens} tokens`;
}

export function retrievalSummary(retrieval: Retrieval) {
  const limits = [];
  if (retrieval.top_k_limited) limits.push("anchor limit reached");
  if (retrieval.neighbor_limited) limits.push("neighbor limit reached");
  if (retrieval.node_limited) limits.push("entity limit reached");
  if (retrieval.edge_limited) limits.push("induced edge limit reached");
  if (retrieval.token_budget_limited) limits.push("token budget reached");
  return [
    `Anchors ${retrieval.anchors}`,
    `Entities found ${retrieval.candidate_nodes}, ranked ${retrieval.ranked_nodes}, sent ${retrieval.used_nodes}`,
    `Links found ${retrieval.candidate_edges}, ranked ${retrieval.ranked_edges}, sent ${retrieval.used_edges}`,
    `Context ${retrieval.context_tokens} tokens`,
    ...(retrieval.frontier_sizes?.length ? [`Frontiers ${retrieval.frontier_sizes.join(" → ")}`] : []),
    ...limits,
  ].join(" · ");
}

function graphLines(subgraph: Subgraph) {
  const names = new Map(subgraph.nodes.map(node => [node.id, node.name]));
  const lines = [];
  for (const node of subgraph.nodes) lines.push(`${node.name} (${node.label})`);
  for (const edge of subgraph.edges) lines.push(`${names.get(edge.start)} → ${edge.kind} → ${names.get(edge.end)}`);
  return lines.join("\n");
}

function matchesComparison(run: Evaluation | undefined, mode: SearchMode, baseline: Evaluation): run is Evaluation {
  if (!run || run.system !== mode || !run.completed_at) return false;
  const { corpus, results } = baseline;
  if (run.summary.total !== results.length || run.results.length !== results.length) return false;
  if (run.corpus.fingerprint !== corpus.fingerprint || run.corpus.documents !== corpus.documents ||
      run.corpus.chunks !== corpus.chunks || run.corpus.top_k !== 4) return false;
  for (const [index, item] of run.results.entries()) {
    const expected = results[index];
    if (item.id !== expected.id || item.type !== expected.type || item.question !== expected.question ||
        item.expected_answer !== expected.expected_answer || item.required_sources.length !== expected.required_sources.length ||
        item.required_sources.some((source, position) => source !== expected.required_sources[position])) return false;
  }
  return true;
}

export function canDownloadReport(evaluations: Evaluations): evaluations is Comparison {
  const baseline = evaluations.standard;
  if (!baseline || !baseline.corpus.fingerprint || baseline.corpus.chunks < 1 || baseline.results.length === 0) return false;
  const { results } = baseline;
  if (new Set(results.map(item => item.id)).size !== results.length) return false;
  if (evaluations["local-graph"]?.graph_snapshot !== evaluations["global-graph"]?.graph_snapshot) return false;
  return comparisonModes.every(mode => matchesComparison(evaluations[mode], mode, baseline));
}

function quote(text: string) {
  return text.split(/\r?\n/).map(line => "> " + line).join("\n");
}

export function evaluationReport(evaluations: Evaluations): string {
  if (!canDownloadReport(evaluations)) throw new Error("Run all three comparison modes on the same corpus and questions.");
  const baseline = evaluations.standard;
  // Optional runs appear in the export only when they used the same corpus and questions.
  const runs: Evaluations = {};
  const modes: SearchMode[] = [];
  for (const mode of [...comparisonModes, ...supplementaryModes]) {
    const run = evaluations[mode];
    if (mode === "auto" && run?.graph_snapshot !== evaluations["global-graph"].graph_snapshot) continue;
    if (matchesComparison(run, mode, baseline)) {
      runs[mode] = run;
      modes.push(mode);
    }
  }
  const { documents, chunks, top_k } = baseline.corpus;
  const lines = [
    "# Benchmark answers", "",
    `HelioWorks has ${documents} synthetic business documents and ${chunks} chunks, split at 650 characters with 65-character overlap. Vector Standard retrieves ${top_k} excerpts per question (${(100 * top_k / chunks).toFixed(2)}% of the chunks). All modes use the same ${baseline.results.length} seed-only questions.`, "",
    "- Standard RAG uses one vector search with top_k=4.",
    "- Local Graph RAG searches entity neighborhoods and uses Standard RAG when the graph evidence is insufficient. Individual answers identify that fallback.",
    "- Global Graph RAG maps community reports, ranks useful partial answers and synthesizes the strongest evidence.",
    "",
    "Source coverage measures retrieved expected documents, not answer correctness. Times describe these runs, not a performance guarantee. Model calls include planning, extraction retries and answer generation. Counts cover finished questions, exclude readiness checks and are unavailable for errors. Model token usage is shown where reported by the API.", "",
    "## Results", "",
    "| Mode | Category | Finished | Source coverage | Average time |",
    "|---|---|---:|---:|---:|",
  ];
  for (const { mode, category, summary } of evaluationSummaries(runs)) {
    lines.push(`| ${evaluationNames[mode]} | ${category} | ${summary.successful}/${summary.total} | ${coverage(summary.average_source_coverage)} | ${seconds(summary.average_response_time_seconds)} |`);
  }
  lines.push("", "Averages include finished questions, including incomplete retrieval; errors are listed below.", "");
  for (const mode of modes) {
    const run = runs[mode]!;
    lines.push(`${evaluationNames[mode]} — completed ${run.completed_at}; ${work(run.summary.calls)}.`, "");
  }
  if (runs.auto) {
    const summary = routingSummary(runs.auto.results);
    if (summary) lines.push("## Routing", "", summary, "");
  }
  lines.push("## Answers", "");
  for (let index = 0; index < baseline.results.length; index++) {
    const expected = baseline.results[index];
    lines.push(`### ${expected.id} · ${expected.type} — ${expected.question}`, "", "Expected answer:", "", quote(expected.expected_answer), "",
               `Relevant sources: ${expected.required_sources.join(", ")}.`, "");
    for (const mode of modes) {
      const item = runs[mode]!.results[index];
      lines.push(`**${evaluationNames[mode]}**`, "", quote(item.answer ?? "No answer returned."), "");
      const references = item.sources.map(source => source.reference);
      lines.push(`Retrieved sources: ${references.length ? references.join(", ") : "none"}.`, "",
                 `Source coverage: ${coverage(item.source_coverage)} · Time: ${seconds(item.response_time_seconds)} · Evidence: ${evidenceStatus(item.status, item.routed_mode ?? mode)} · ${work(item.calls)}.`, "");
      if (item.error) lines.push(`Error: ${item.error}`, "");
      if (item.note) lines.push(`Note: ${item.note}`, "");
      if (item.token_usage) lines.push(`${tokens(item.token_usage)}.`, "");
      const route = routeDetails(item);
      if (route) lines.push(`${route}.`, "");
      if (item.global_retrieval) lines.push(`${globalSummary(item.global_retrieval)}.`, "");
      if (item.retrieval) lines.push(`${retrievalSummary(item.retrieval)}.`, "");
      if (item.subgraph?.nodes.length) lines.push("Subgraph sent to the model", "", quote(graphLines(item.subgraph)), "");
    }
  }
  lines.push("## Missing evidence", "");
  let observations = 0;
  let gaps = 0;
  for (const mode of modes) {
    const missingEvidence = runs[mode]!.results.filter(item => item.error || item.status !== "complete" || item.source_coverage !== 1);
    const examples = missingEvidence.slice(0, 2);
    gaps += missingEvidence.length;
    observations += examples.length;
    for (const item of examples) {
      let reason = item.error || item.note || "Some expected source documents were not retrieved.";
      const retrieved = new Set(item.sources.map(source => source.source));
      const missing = item.required_sources.filter(source => !retrieved.has(source));
      if (!item.error && missing.length) reason += ` Missing: ${missing.join(", ")}.`;
      if (mode === "standard" && !item.error && item.required_sources.length > top_k) {
        reason += ` Four excerpts can cover at most four of the ${item.required_sources.length} required documents.`;
      }
      lines.push(`- ${item.id}, ${evaluationNames[mode]}: ${reason}`);
    }
  }
  if (!observations) lines.push("No missing expected source documents were recorded. Answer correctness still needs manual review.");
  if (gaps > observations) lines.push("", `Showing ${observations} examples from ${gaps} evidence gaps; all question-level details appear above.`);
  return lines.join("\n").trimEnd() + "\n";
}
