import type { GraphEvidence, Retrieval, RoutedMode, SearchDetails, SearchMode, Source, Subgraph, TokenUsage } from "./chat-stream";

export const searchModes: SearchMode[] = ["standard", "multi-step", "local-graph", "global-graph", "drift", "ppr", "auto"];
export const comparisonModes = ["standard", "local-graph", "global-graph", "drift"] as const;
export const additionalModes = ["multi-step", "auto", "ppr"] as const;
export const experimentalModes = ["pure-local", "standard-rerank", "auto-cost",
  "global-static", "global-dynamic", "global-hierarchical", "hybrid", "drift-off"] as const;
export const supplementaryModes = [...additionalModes, ...experimentalModes];
export type EvaluationMode = SearchMode | typeof supplementaryModes[number];

export const evaluationNames: Record<EvaluationMode, string> = {
  standard: "Standard RAG", "multi-step": "Multi-step RAG", "local-graph": "Local Graph RAG",
  "global-graph": "Global Graph RAG", auto: "Auto", "pure-local": "Pure Local Graph RAG",
  "standard-rerank": "Standard RAG + reranking", "auto-cost": "Cost-aware Auto",
  "global-static": "Global · static", "global-dynamic": "Global · dynamic",
  "global-hierarchical": "Global · hierarchical",
  drift: "DRIFT GraphRAG", "drift-off": "DRIFT · exploration off", ppr: "PPR GraphRAG", hybrid: "Hybrid",
};

const deterministic = "Deterministic (custom)";
const judge = "DeepEval LLM Judge";

export const retrievalMetrics = {
  source_recall: { label: "Source Recall", description: "Fraction of expected documents retrieved.", method: deterministic },
  contextual_recall: { label: "Contextual Recall", description: "How well the context supports the facts in the reference answer.", method: judge },
  contextual_precision: { label: "Contextual Precision", description: "Whether relevant context is ranked before irrelevant context.", method: judge },
  contextual_relevancy: { label: "Contextual Relevancy", description: "How much of the context is relevant to the question.", method: judge },
  mrr: { label: "MRR@4", description: "Reciprocal rank of the first expected document within the top four distinct documents.", method: deterministic },
  ndcg: { label: "NDCG@4", description: "Ranking quality of the top four distinct documents, giving more weight to expected documents near the top.", method: deterministic },
};
export const generationMetrics = {
  faithfulness: { label: "Faithfulness", description: "Whether the answer is supported by the context supplied to the model.", method: judge },
  answer_relevancy: { label: "Answer Relevancy", description: "How well the answer addresses the question.", method: judge },
  answer_correctness: { label: "Answer Correctness", description: "Correctness and completeness against the reference answer and available evidence.",
    method: "DeepEval GEval (custom rubric)" },
  source_faithfulness: { label: "Original Evidence Faithfulness",
    description: "Whether the Global answer is supported by the verified original evidence behind the reports used in Reduce.", method: judge },
};
type Metric = { score: number | null; reason?: string; error?: string };
type MetricMean = { mean: number | null; measured: number };
type Performance = {
  cost_usd?: number | null; token_usage?: TokenUsage | null; embedding_calls?: number | null; embedding_tokens?: number | null;
  judge_cost_usd?: number | null; judge_token_usage?: TokenUsage | null; judge_calls?: number | null; judge_seconds?: number | null;
  rerank_seconds?: number | null; rerank_load_seconds?: number | null;
};
export type Question = { id: string; type: string; question: string; expected_answer: string; required_sources: string[] };
export type GoldenSet = { sha256: string; questions: number };
type Calls = { llm: number; vector_searches: number; graph_queries: number };
export type Result = Question & GraphEvidence & SearchDetails & Performance & {
  answer: string | null; sources: Source[]; source_coverage: number | null; response_time_seconds: number;
  error: string | null; status: string; note: string | null; calls: Calls | null;
  acceptable_modes?: RoutedMode[];
  metrics?: Record<string, Metric>;
  retrieved_sources?: string[];
  cited_references?: string[];
  measurement_source?: string;
};
export type Summary = Performance & {
  total: number; successful: number; incomplete: number;
  average_source_coverage: number | null; average_response_time_seconds: number | null; calls: Calls | null;
  metrics?: Record<string, MetricMean>;
};
export type Evaluation = {
  system: EvaluationMode; results: Result[]; summary: Summary; categories: Record<string, Summary>; completed_at: string;
  corpus: { documents: number; chunks: number; top_k: number; fingerprint: string };
  golden_set?: GoldenSet;
  graph_snapshot?: string;
  community_snapshot?: string | null;
  measurement_source?: string;
  observability?: string;
  settings?: Record<string, unknown>;
  routing_summary?: RoutingSummary;
};
export type Evaluations = Partial<Record<EvaluationMode, Evaluation>>;
type Comparison = Evaluations & Record<RoutedMode, Evaluation>;
export type EvaluationSummary = { mode: EvaluationMode; category: string; summary: Summary };
type RoutingSummary = { correct: number; incorrect: number; unavailable: number; accuracy: number | null;
  routes: Partial<Record<RoutedMode, number>> };

const evidenceStatuses: Record<string, string> = {
  complete: "Expected sources found", partial: "Some expected sources missing", missing: "No usable evidence",
  insufficient: "Intermediate evidence unverified", unsupported: "Question unsupported", error: "Request failed",
};

export function* evaluationSummaries(evaluations: Evaluations): Generator<EvaluationSummary> {
  for (const mode of [...comparisonModes, ...supplementaryModes]) {
    const run = evaluations[mode];
    if (!run) continue;
    for (const [category, summary] of Object.entries({ Overall: run.summary, ...run.categories })) {
      yield { mode, category, summary };
    }
  }
}

export function coverage(value?: number | null) { return value == null ? "—" : `${(value * 100).toFixed(1)}%`; }
export function seconds(value?: number | null) { return value == null ? "—" : `${value.toFixed(2)} s`; }
export function dollars(value?: number | null) { return value == null ? "—" : `$${value.toFixed(6)}`; }

export function metricMean(summary: Summary, key: string) {
  const metric = summary.metrics?.[key];
  if (metric) return metric;
  if (key === "source_recall" && summary.average_source_coverage != null) {
    return { mean: summary.average_source_coverage, measured: summary.successful };
  }
  return { mean: null, measured: 0 };
}

export function metricScore(result: Result, key: string): Metric {
  const metric = result.metrics?.[key];
  if (metric) return metric;
  return { score: key === "source_recall" ? result.source_coverage : null };
}

export function scoreLabel(result: Result, key: string, mode: EvaluationMode) {
  const metric = metricScore(result, key);
  if (metric.error) return "Failed";
  if (metric.score != null) return coverage(metric.score);
  const route = result.routed_mode ?? mode;
  const global = route.startsWith("global-");
  if (key === "source_recall" && !result.required_sources.length) return "Not applicable";
  if (key === "source_faithfulness" && !global && route !== "auto" && route !== "auto-cost") {
    return "Not applicable";
  }
  if ((key === "mrr" || key === "ndcg") && (global || ["multi-step", "drift", "drift-off", "ppr", "hybrid"].includes(route) || result.metrics?.[key])) {
    return "Not applicable";
  }
  return "Not measured";
}

export function retrievedDocuments(result: Result) {
  // Older runs computed coverage from returned sources when retrieval evidence was unavailable.
  const names = result.retrieved_sources ?? (result.source_coverage == null ? null : result.sources.map(source => source.source));
  if (names == null) return null;
  const documents = new Map<string, Set<number>>();
  for (const name of names) {
    if (!documents.has(name)) documents.set(name, new Set());
  }
  for (const source of result.sources) documents.get(source.source)?.add(source.chunk);
  return documents;
}

export function totalApiCost(result: Performance) {
  if (result.cost_usd == null || result.judge_cost_usd == null) return null;
  return result.cost_usd + result.judge_cost_usd;
}

export function evidenceStatus(status: string, mode?: EvaluationMode) {
  if (status === "insufficient" && mode?.startsWith("global-")) return "Insufficient report evidence";
  if (status === "insufficient" && (mode === "local-graph" || mode === "pure-local" || mode === "ppr")) return "Insufficient graph evidence";
  if (status === "insufficient" && (mode === "drift" || mode === "drift-off" || mode === "hybrid")) return "Insufficient original evidence";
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

export function tokenPair(usage?: TokenUsage | null) {
  return usage ? `${usage.input_tokens} / ${usage.output_tokens}` : "—";
}

export function routingSummary(results: Result[], scored?: RoutingSummary) {
  if (scored) {
    const routes = Object.entries(scored.routes).map(([mode, count]) => `${evaluationNames[mode as RoutedMode]} ${count}`);
    const summary = `${scored.correct} correct, ${scored.incorrect} incorrect, ${scored.unavailable} unavailable · Accuracy ${coverage(scored.accuracy)}`;
    return routes.length ? `${summary} · ${routes.join(", ")}` : summary;
  }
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
  const parts = [`Reports mapped ${retrieval.reports_selected}/${retrieval.reports_available}`,
    `Useful parts ${retrieval.positive_answers}, used ${retrieval.used_answers}`,
    `Context ${retrieval.context_tokens} tokens`];
  if (retrieval.selection && retrieval.selection_calls != null) {
    parts.unshift(`${retrieval.selection} selection · ${retrieval.selection_calls} selector calls`);
  }
  return parts.join(" · ");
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

function matchesComparison(run: Evaluation | undefined, mode: EvaluationMode, baseline: Evaluation): run is Evaluation {
  if (!run || run.system !== mode || !run.completed_at) return false;
  const { corpus, results } = baseline;
  if (run.golden_set?.sha256 !== baseline.golden_set?.sha256 || run.golden_set?.questions !== baseline.golden_set?.questions) return false;
  if (run.golden_set && run.golden_set.questions !== results.length) return false;
  if (JSON.stringify(run.settings) !== JSON.stringify(baseline.settings)) return false;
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
  const graph = evaluations["global-graph"];
  if (evaluations["local-graph"]?.graph_snapshot !== graph?.graph_snapshot ||
      evaluations.drift?.graph_snapshot !== graph?.graph_snapshot ||
      evaluations.drift?.community_snapshot !== graph?.community_snapshot) return false;
  return comparisonModes.every(mode => matchesComparison(evaluations[mode], mode, baseline));
}

function quote(text: string) {
  return text.split(/\r?\n/).map(line => "> " + line).join("\n");
}

export function evaluationReport(evaluations: Evaluations): string {
  if (!canDownloadReport(evaluations)) throw new Error("Run all four comparison modes on the same corpus and questions.");
  const baseline = evaluations.standard;
  // Optional runs appear in the export only when they used the same corpus and questions.
  const runs: Evaluations = {};
  const modes: EvaluationMode[] = [];
  for (const mode of [...comparisonModes, ...supplementaryModes]) {
    const run = evaluations[mode];
    const graph = evaluations["global-graph"];
    if ((mode === "auto" || mode === "auto-cost" || mode.startsWith("global-") && mode !== "global-graph") &&
        (run?.graph_snapshot !== graph.graph_snapshot || run?.community_snapshot !== graph.community_snapshot)) continue;
    if (["pure-local", "ppr", "hybrid", "drift-off"].includes(mode) && run?.graph_snapshot !== graph.graph_snapshot) continue;
    if (mode === "hybrid" && run?.community_snapshot && run.community_snapshot !== graph.community_snapshot) continue;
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
    "- DRIFT selects community reports to guide bounded Local follow-ups and answers from the original passages found.",
    "",
    "Source Recall measures the fraction of expected documents retrieved. MRR and NDCG use distinct documents in first-occurrence order where a source ranking is available. Model usage comes from provider responses.", "",
    "## Results", "",
    "| Mode | Category | Finished | Source Recall | Average time |",
    "|---|---|---:|---:|---:|",
  ];
  for (const { mode, category, summary } of evaluationSummaries(runs)) {
    lines.push(`| ${evaluationNames[mode]} | ${category} | ${summary.successful}/${summary.total} | ${coverage(summary.average_source_coverage)} | ${seconds(summary.average_response_time_seconds)} |`);
  }
  if (baseline.golden_set) {
    const graph = evaluations["global-graph"];
    lines.push("", `Golden Set SHA-256 \`${baseline.golden_set.sha256}\`. Corpus \`${baseline.corpus.fingerprint}\`. Graph \`${graph.graph_snapshot ?? "unavailable"}\`. Community index \`${graph.community_snapshot ?? "unavailable"}\`.`);
  }
  if (modes.some(mode => runs[mode]?.summary.metrics)) {
    const summaries = Array.from(evaluationSummaries(runs));
    for (const [title, group] of [["Retrieval metrics", retrievalMetrics], ["Generation metrics", generationMetrics]] as const) {
      lines.push("", `## ${title}`, "", `| Mode | Category | ${Object.values(group).map(metric => metric.label).join(" | ")} |`,
                 `|---|---|${Object.keys(group).map(() => "---:|").join("")}`);
      for (const { mode, category, summary } of summaries) {
        const values = Object.keys(group).map(key => {
          const metric = metricMean(summary, key);
          return `${coverage(metric.mean)} (${metric.measured}/${summary.total})`;
        });
        lines.push(`| ${evaluationNames[mode]} | ${category} | ${values.join(" | ")} |`);
      }
    }
    lines.push("", "Scores are means with measured and total question counts in parentheses.", "",
               "## Performance", "",
               "| Mode | Category | Answer avg. | Search input / output | Search cost | Judge calls | Judge input / output | Judge time (total) | Judge cost | Rerank (total) |",
               "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|");
    for (const { mode, category, summary } of summaries) {
      lines.push(`| ${evaluationNames[mode]} | ${category} | ${seconds(summary.average_response_time_seconds)} | ${tokenPair(summary.token_usage)} | ${dollars(summary.cost_usd)} | ${summary.judge_calls ?? "—"} | ${tokenPair(summary.judge_token_usage)} | ${seconds(summary.judge_seconds)} | ${dollars(summary.judge_cost_usd)} | ${seconds(summary.rerank_seconds)} |`);
    }
  }
  lines.push("", "Averages include finished questions with incomplete retrieval. Question results include errors.", "");
  for (const mode of modes) {
    const run = runs[mode]!;
    lines.push(`${evaluationNames[mode]} completed ${run.completed_at}. ${work(run.summary.calls)}.`, "");
    if (run.measurement_source) lines.push(`Measurement source: ${run.measurement_source}.`, "");
    if (run.observability) lines.push(`Langfuse: ${run.observability}.`, "");
  }
  const routing = [];
  for (const mode of ["auto", "auto-cost"] as const) {
    const run = runs[mode];
    const summary = routingSummary(run?.results ?? [], run?.routing_summary);
    if (summary) routing.push(`- ${evaluationNames[mode]} · ${summary}`);
  }
  if (routing.length) lines.push("## Routing", "", ...routing, "");
  lines.push("## Answers", "");
  for (let index = 0; index < baseline.results.length; index++) {
    const expected = baseline.results[index];
    lines.push(`### ${expected.id} · ${expected.type} — ${expected.question}`, "", "Expected answer:", "", quote(expected.expected_answer), "",
               `Relevant sources: ${expected.required_sources.join(", ")}.`, "");
    for (const mode of modes) {
      const item = runs[mode]!.results[index];
      lines.push(`**${evaluationNames[mode]}**`, "", quote(item.answer ?? "No answer returned."), "");
      const references = item.sources.map(source => source.reference);
      if (item.retrieved_sources) {
        lines.push(`Retrieved documents: ${item.retrieved_sources.join(", ") || "none"}. Returned sources: ${references.join(", ") || "none"}.`, "");
      } else {
        lines.push(`Retrieved sources: ${references.join(", ") || "none"}.`, "");
      }
      if (item.cited_references) lines.push(`Answer citations: ${item.cited_references.join(", ") || "none"}.`, "");
      const recallLabel = item.metrics ? "Source Recall" : "Source coverage";
      lines.push(`${recallLabel}: ${coverage(item.source_coverage)} · Time: ${seconds(item.response_time_seconds)} · Evidence: ${evidenceStatus(item.status, item.routed_mode ?? mode)} · ${work(item.calls)}.`, "");
      if (item.error) lines.push(`Error: ${item.error}`, "");
      if (item.note) lines.push(`Note: ${item.note}`, "");
      if (item.measurement_source && item.measurement_source !== runs[mode]?.measurement_source) {
        lines.push(`Measurement source: ${item.measurement_source}.`, "");
      }
      if (item.token_usage) lines.push(`${tokens(item.token_usage)}.`, "");
      if (item.metrics) {
        for (const group of [retrievalMetrics, generationMetrics]) {
          const labels = Object.entries(group);
          const scores = labels.map(([key, { label }]) => `${label} ${coverage(metricScore(item, key).score)}`);
          lines.push(scores.join(" · "), "");
        }
        lines.push(`Estimated search cost ${dollars(item.cost_usd)} · Judge ${item.judge_calls ?? "—"} calls, ${tokenPair(item.judge_token_usage)} input/output, ${seconds(item.judge_seconds)}, ${dollars(item.judge_cost_usd)}.`, "");
        if (item.rerank_seconds != null) lines.push(`Reranking ${seconds(item.rerank_seconds)} · Initial model load ${seconds(item.rerank_load_seconds)}.`, "");
        const correctness = metricScore(item, "answer_correctness");
        if (correctness.reason) lines.push("Correctness rationale", "", quote(correctness.reason), "");
      }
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
      const retrieved = new Set(item.retrieved_sources ?? item.sources.map(source => source.source));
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
