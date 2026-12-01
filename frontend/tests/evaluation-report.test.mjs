// Offline formatter fixtures only. They are never saved as benchmark results.
import assert from "node:assert/strict";
import test from "node:test";
import { canDownloadReport, comparisonModes, evaluationReport, evidenceStatus, metricMean, metricScore, retrievedDocuments,
  routingSummary, scoreLabel, searchModes, supplementaryModes, totalApiCost } from "../app/evaluation-report.ts";

function summarize(results) {
  let successful = 0, coverage = 0, seconds = 0, incomplete = 0;
  const calls = { llm: 0, vector_searches: 0, graph_queries: 0 };
  for (const result of results) {
    if (result.error) continue;
    successful++; coverage += result.source_coverage; seconds += result.response_time_seconds;
    if (result.status !== "complete") incomplete++;
    for (const key of Object.keys(calls)) calls[key] += result.calls[key];
  }
  return { total: results.length, successful, incomplete, average_source_coverage: successful ? coverage / successful : null,
           average_response_time_seconds: successful ? seconds / successful : null, calls: successful ? calls : null };
}

function fixtures(modes = comparisonModes) {
  const runs = {};
  for (const mode of modes) {
    const results = [];
    for (const [id, type, count] of [["FORMAT-1", "local", 1], ["FORMAT-2", "global", 6]]) {
      const required = [];
      for (let index = 0; index < count; index++) required.push(`fixture/source-${index}.md`);
      const found = mode === "standard" ? required.slice(0, 4) : required;
      const sources = [];
      for (const source of found) sources.push({ source, chunk: 0, reference: `${source}#0`, snippet: "Offline source fixture" });
      results.push({ id, type, question: `Offline formatter fixture ${id}`, expected_answer: "Expected fixture text",
        required_sources: required, answer: `OFFLINE FORMAT FIXTURE: ${mode} ${id}`, sources,
        source_coverage: found.length / required.length, response_time_seconds: 0.125, error: null,
        status: found.length === required.length ? "complete" : "partial", note: null,
        calls: { llm: mode === "multi-step" ? 5 : 2, vector_searches: mode === "multi-step" ? 3 : 1, graph_queries: mode === "local-graph" ? 2 : 0 } });
    }
    const categories = {};
    for (const category of ["local", "multi-hop", "global"]) categories[category] = summarize(results.filter(item => item.type === category));
    runs[mode] = { system: mode, results, summary: summarize(results), categories, completed_at: "offline fixture time",
                   corpus: { documents: 34, chunks: 158, top_k: 4, fingerprint: "offline-fixture" } };
  }
  return runs;
}

test("report requires Standard, Local, Global and DRIFT with the same corpus and questions", () => {
  const runs = fixtures();
  assert.deepEqual(comparisonModes, ["standard", "local-graph", "global-graph", "drift"]);
  assert.equal(canDownloadReport(runs), true);
  for (const mode of comparisonModes) {
    const missing = { ...runs }; delete missing[mode];
    assert.equal(canDownloadReport(missing), false);
    assert.throws(() => evaluationReport(missing), /Run all four/);
  }
  for (const change of [
    run => { run.system = "standard"; },
    run => { run.corpus.fingerprint = "different"; },
    run => { run.corpus.documents++; },
    run => { run.corpus.chunks++; },
    run => { run.corpus.top_k = 5; },
    run => { run.results[0].question = "Changed question"; },
    run => { run.results[0].expected_answer = "Changed expected answer"; },
    run => { run.results[0].required_sources = ["other.md"]; },
    run => { run.results.pop(); },
    run => { run.completed_at = ""; },
    run => { run.results[1].id = run.results[0].id; },
  ]) {
    for (const mode of ["local-graph", "global-graph", "drift"]) {
      const changed = fixtures();
      change(changed[mode]);
      assert.equal(canDownloadReport(changed), false);
    }
  }
  runs["local-graph"].graph_snapshot = "v1";
  runs["global-graph"].graph_snapshot = "v2";
  assert.equal(canDownloadReport(runs), false);
  runs["global-graph"].graph_snapshot = "v1";
  runs.drift.graph_snapshot = "v1";
  assert.equal(canDownloadReport(runs), true);
  runs.drift.community_snapshot = "changed";
  assert.equal(canDownloadReport(runs), false);
  runs.drift.community_snapshot = runs["global-graph"].community_snapshot;
  for (const mode of comparisonModes) runs[mode].results[1].id = runs[mode].results[0].id;
  assert.equal(canDownloadReport(runs), false);
});

test("Markdown preserves supplied answers, sources, all categories, timings and work", () => {
  const modes = [...comparisonModes, ...supplementaryModes];
  const runs = fixtures(modes);
  const report = evaluationReport(runs);
  assert.ok(supplementaryModes.includes("drift-off"));
  assert.ok(!searchModes.includes("drift-off"));
  assert.match(report, /DRIFT · exploration off/);
  assert.match(report, /34 synthetic business documents and 158 chunks/);
  assert.match(report, /2\.53%/);
  for (const mode of modes) {
    for (const result of runs[mode].results) assert.ok(report.includes(result.answer));
  }
  for (const category of ["Overall", "local", "multi-hop", "global"]) assert.ok(report.includes(`| ${category} |`));
  assert.match(report, /fixture\/source-5\.md#0/);
  assert.match(report, /66\.7%/);
  assert.match(report, /0\.13 s/);
  assert.match(report, /5 model calls, 3 vector searches/);
  assert.match(report, /Four excerpts can cover at most four of the 6 required documents/);
  assert.match(report, /Source Recall measures the fraction of expected documents retrieved/);
  assert.doesNotMatch(report, /reviewed facts|\*\*Graph RAG\*\*|semantic accuracy|91\.7%|88\.9%/);
});

test("missing evidence, intermediate failure and request errors stay distinct", () => {
  const modes = [...comparisonModes, "multi-step"];
  const runs = fixtures(modes);
  const graph = runs["local-graph"].results[1];
  Object.assign(graph, { answer: "Missing evidence fixture", sources: [], source_coverage: 0, status: "missing", note: "No graph context available." });
  const multi = runs["multi-step"].results[1];
  Object.assign(multi, { answer: "No verified intermediate fixture", status: "insufficient", note: "Extraction could not be verified after one retry." });
  const failed = runs.standard.results[0];
  Object.assign(failed, { answer: null, sources: [], source_coverage: null, error: "Offline service failure fixture", status: "error", calls: null });
  for (const mode of modes) runs[mode].summary = summarize(runs[mode].results);
  const report = evaluationReport(runs);
  assert.match(report, /> No answer returned\./);
  assert.match(report, /Source coverage: —/);
  assert.match(report, /Error: Offline service failure fixture/);
  assert.match(report, /Evidence: No usable evidence/);
  assert.match(report, /Evidence: Intermediate evidence unverified/);
  assert.match(report, /Call counts unavailable/);
  assert.match(report, /Extraction could not be verified after one retry/);
});

test("multiline answers stay quoted and successful evidence does not claim semantic correctness", () => {
  const runs = fixtures();
  runs["local-graph"].results[0].answer = "First line\n## A heading inside an answer\nLast line";
  for (const mode of comparisonModes) {
    Object.assign(runs[mode].results[1], { status: "complete", source_coverage: 1 });
  }
  const report = evaluationReport(runs);
  assert.match(report, /> First line\n> ## A heading inside an answer\n> Last line/);
  assert.match(report, /Answer correctness still needs manual review/);
});

test("observations name actual missing documents and keep at most two examples per mode", () => {
  const runs = fixtures();
  for (const mode of comparisonModes) {
    const sample = runs[mode].results[1];
    const results = [];
    for (let index = 0; index < 5; index++) {
      results.push({ ...sample, id: `GAP-${index}`, sources: [], source_coverage: 0, status: "missing" });
    }
    runs[mode].results = results;
    runs[mode].summary = summarize(results);
  }
  const observations = evaluationReport(runs).split("## Missing evidence\n")[1];
  assert.equal(observations.split("\n").filter(line => line.startsWith("- ")).length, 2 * comparisonModes.length);
  assert.match(observations, /Missing: fixture\/source-0\.md/);
  assert.match(observations, /Showing 8 examples from 20 evidence gaps/);
  for (const label of ["Standard RAG", "Local Graph RAG", "Global Graph RAG"]) assert.ok(observations.includes(label));
});

test("Auto reports distinguish wrong routes and unavailable decisions from answer errors", () => {
  const runs = fixtures([...comparisonModes, ...supplementaryModes]);
  for (const mode of ["local-graph", "global-graph", "auto", "drift", "ppr", "hybrid"]) runs[mode].graph_snapshot = "current";
  const [first, second] = runs.auto.results;
  Object.assign(first, { acceptable_modes: ["local-graph"], routed_mode: "local-graph", error: "Graph unavailable" });
  Object.assign(second, { acceptable_modes: ["global-graph"], routed_mode: "standard", routing: { calls: 1, seconds: 0.29 } });
  const report = evaluationReport(runs);
  assert.match(report, /1 correct, 1 incorrect, 0 unavailable · Accuracy 50.0%/);
  assert.match(report, /Selected Local Graph RAG · Accepted routes Local Graph RAG \(correct\)/);
  assert.match(report, /Selected Standard RAG · Accepted routes Global Graph RAG \(incorrect\) · Routing 0.29 s, 1 model call/);
  assert.match(routingSummary([{ acceptable_modes: ["standard"] }]), /0 correct, 0 incorrect, 1 unavailable/);
  runs.auto.graph_snapshot = "old";
  runs["multi-step"].corpus.fingerprint = "old";
  assert.equal(canDownloadReport(runs), true);
  assert.doesNotMatch(evaluationReport(runs), /OFFLINE FORMAT FIXTURE: (auto|multi-step)/);
});

test("Local Graph RAG exports its retrieved graph, context limits and measured tokens", () => {
  const runs = fixtures();
  const run = runs["local-graph"];
  run.results[1].fallback = "standard";
  Object.assign(run.results[0], {
    subgraph: { nodes: [{ id: "person", label: "Person", name: "Tamás Fekete" }, { id: "bridge", label: "Project", name: "Bridge" }],
      edges: [{ start: "person", kind: "LEADS", end: "bridge" }] },
    retrieval: { anchors: 2, candidate_nodes: 7, candidate_edges: 5, ranked_nodes: 5, ranked_edges: 4,
      used_nodes: 2, used_edges: 1, context_tokens: 80, top_k_limited: false, token_budget_limited: true,
      frontier_sizes: [2, 5], edge_limited: true },
    token_usage: { input_tokens: 120, output_tokens: 45, total_tokens: 165 },
  });
  const report = evaluationReport(runs);
  assert.match(report, /Local Graph RAG/);
  assert.match(report, /165 model tokens \(120 input, 45 output\)/);
  assert.match(report, /Entities found 7, ranked 5, sent 2/);
  assert.match(report, /Links found 5, ranked 4, sent 1 · Context 80 tokens/);
  assert.match(report, /token budget reached/);
  assert.match(report, /Frontiers 2 → 5/);
  assert.match(report, /induced edge limit reached/);
  assert.match(report, /Standard RAG fallback after insufficient graph evidence/);
  assert.match(report, /Tamás Fekete → LEADS → Bridge/);
  run.corpus.fingerprint = "different";
  assert.equal(canDownloadReport(runs), false);
});

test("Only compatible measured runs contribute scores, provenance and costs", () => {
  const runs = fixtures([...comparisonModes, ...supplementaryModes]);
  const usage = { input_tokens: 120, output_tokens: 12, total_tokens: 132 };
  for (const run of Object.values(runs)) {
    run.golden_set = { sha256: "golden-set-hash", questions: 2 };
    run.settings = { judge_model: "judge", model: "answer" };
  }
  for (const mode of ["local-graph", "global-graph", "auto", "auto-cost", "pure-local", "drift", "ppr", "hybrid"]) runs[mode].graph_snapshot = "graph-1";
  for (const mode of ["global-graph", "auto", "auto-cost", "drift"]) runs[mode].community_snapshot = "reports-1";
  runs["auto-cost"].routing_summary = {
    correct: 1, incorrect: 0, unavailable: 0, accuracy: 1,
    routes: { standard: 1 },
  };
  const result = runs["standard-rerank"].results[0];
  result.metrics = { answer_correctness: { score: 0, reason: "A material fact was wrong." }, mrr: { score: null } };
  result.retrieved_sources = ["fixture/source-0.md"];
  result.sources = [];
  result.cost_usd = 0.000123;
  result.judge_calls = 2;
  result.judge_cost_usd = 0.000234;
  result.judge_seconds = 0.8;
  result.judge_token_usage = usage;
  result.rerank_seconds = 0.25;
  result.rerank_load_seconds = 1.2;
  const summary = runs["standard-rerank"].summary;
  summary.metrics = { answer_correctness: { mean: 0, measured: 1 }, mrr: { mean: null, measured: 0 } };
  summary.judge_cost_usd = result.judge_cost_usd;
  summary.judge_calls = 2;
  summary.judge_token_usage = usage;
  const report = evaluationReport(runs);
  assert.match(report, /Golden Set SHA-256 `golden-set-hash`/);
  assert.match(report, /## Retrieval metrics.*## Generation metrics.*## Performance/s);
  assert.match(report, /\| Mode \| Category \| Source Recall \| Contextual Recall/);
  assert.match(report, /\| Mode \| Category \| Faithfulness \| Answer Relevancy \| Answer Correctness/);
  assert.match(report, /0\.0% \(1\/2\)/);
  assert.match(report, /— \(0\/2\)/);
  assert.match(report, /\$0\.000123/);
  assert.match(report, /\$0\.000234/);
  assert.match(report, /Retrieved documents: fixture\/source-0\.md\. Returned sources: none/);
  assert.match(report, /A material fact was wrong/);
  assert.match(report, /Reranking 0\.25 s · Initial model load 1\.20 s/);
  assert.match(report, /Cost-aware Auto · 1 correct, 0 incorrect, 0 unavailable · Accuracy 100\.0% · Standard RAG 1/);
  assert.deepEqual(metricMean(summary, "mrr"), { mean: null, measured: 0 });
  assert.equal(metricScore(result, "answer_correctness").score, 0);
  assert.equal(searchModes.includes("standard-rerank"), false);
  runs["global-dynamic"].graph_snapshot = "graph-1";
  runs["global-dynamic"].community_snapshot = "reports-1";
  assert.match(evaluationReport(runs), /OFFLINE FORMAT FIXTURE: global-dynamic/);
  runs["global-dynamic"].community_snapshot = "old";
  assert.doesNotMatch(evaluationReport(runs), /OFFLINE FORMAT FIXTURE: global-dynamic/);
  runs["auto-cost"].community_snapshot = "old";
  assert.doesNotMatch(evaluationReport(runs), /OFFLINE FORMAT FIXTURE: auto-cost/);
  runs["global-graph"].golden_set = { sha256: "new", questions: 2 };
  assert.equal(canDownloadReport(runs), false);
  runs["global-graph"].golden_set = runs.standard.golden_set;
  runs["global-graph"].settings = { judge_model: "other-judge", model: "answer" };
  assert.equal(canDownloadReport(runs), false);
});

test("question scores distinguish zero, failed, unmeasured and inapplicable metrics", () => {
  const result = fixtures().standard.results[0];
  result.metrics = {
    answer_correctness: { score: 0 },
    faithfulness: { score: null, error: "Judge failed." },
    mrr: { score: null },
  };
  assert.equal(scoreLabel(result, "answer_correctness", "standard"), "0.0%");
  assert.equal(scoreLabel(result, "faithfulness", "standard"), "Failed");
  assert.equal(scoreLabel(result, "contextual_recall", "standard"), "Not measured");
  assert.equal(scoreLabel(result, "mrr", "standard"), "Not applicable");
  assert.equal(scoreLabel(result, "ndcg", "multi-step"), "Not applicable");
  assert.equal(scoreLabel(result, "source_faithfulness", "standard"), "Not applicable");
  assert.equal(scoreLabel(result, "source_faithfulness", "global-hierarchical"), "Not measured");
  assert.equal(scoreLabel(result, "source_faithfulness", "auto"), "Not measured");
  assert.equal(evidenceStatus("insufficient", "global-dynamic"), "Insufficient report evidence");
  result.routed_mode = "global-graph";
  assert.equal(scoreLabel(result, "ndcg", "auto"), "Not applicable");
  assert.equal(scoreLabel(result, "source_faithfulness", "auto-cost"), "Not measured");
  result.routed_mode = "local-graph";
  result.fallback = "standard";
  assert.equal(scoreLabel(result, "source_faithfulness", "auto"), "Not applicable");
  result.required_sources = [];
  result.metrics.source_recall = { score: null };
  assert.equal(scoreLabel(result, "source_recall", "standard"), "Not applicable");
});

test("retrieved documents preserve recorded order and only attach known returned chunks", () => {
  const result = fixtures().standard.results[0];
  const [source] = result.sources;
  assert.deepEqual([...retrievedDocuments(result)], [[source.source, new Set([0])]]);
  result.retrieved_sources = ["map-only.md", source.source, "map-only.md"];
  result.sources = [source, { ...source, chunk: 4 }, source, { ...source, source: "returned-only.md" }];
  result.cited_references = ["cited.md#1"];
  assert.deepEqual([...retrievedDocuments(result)], [["map-only.md", new Set()], [source.source, new Set([0, 4])]]);
  result.retrieved_sources = [];
  assert.equal(retrievedDocuments(result).size, 0);
  delete result.retrieved_sources;
  result.source_coverage = null;
  assert.equal(retrievedDocuments(result), null);
});

test("total estimated API cost sums measured application and judge costs once", () => {
  assert.equal(totalApiCost({ cost_usd: 0.000074, judge_cost_usd: 0.001989, embedding_tokens: 49 }).toFixed(6), "0.002063");
  assert.equal(totalApiCost({ cost_usd: 0, judge_cost_usd: 0 }), 0);
  assert.equal(totalApiCost({ cost_usd: 0, judge_cost_usd: null }), null);
  assert.equal(totalApiCost({ judge_cost_usd: 0.01 }), null);
});
