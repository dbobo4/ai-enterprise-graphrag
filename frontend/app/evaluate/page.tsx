"use client";

import { useEffect, useRef, useState } from "react";
import { readEventStream } from "../chat-stream";
import {
  additionalModes, experimentalModes, canDownloadReport, comparisonModes, coverage, dollars, evaluationNames, evaluationReport, evaluationSummaries,
  evidenceStatus, generationMetrics, metricMean, metricScore, retrievalMetrics, retrievedDocuments, routeDetails,
  routingSummary, scoreLabel, seconds, supplementaryModes, tokenPair, tokens, totalApiCost, work,
  type Evaluation, type EvaluationMode, type EvaluationSummary, type Evaluations, type GoldenSet, type Question, type Result,
} from "../evaluation-report";
import { ModernSearchDetails, SourceList, UsedGraph } from "../graph-evidence";

const categories: Record<string, string> = { Overall: "Overall", local: "Fact lookup", "multi-hop": "Multi-hop", global: "Global synthesis" };

const metricGroups = {
  Retrieval: {
    description: "Measures how well the system finds the information needed to answer the question.",
    metrics: retrievalMetrics,
  },
  Generation: {
    description: "Measures how well the model uses the available context to answer the question.",
    metrics: generationMetrics,
  },
};
type MetricGroup = keyof typeof metricGroups;

type Progress = { title: string; system: EvaluationMode; total: number; completed: number;
  modeTotal: number; modeCompleted: number; failed: number };
type EvaluationEvent =
  | { type: "start"; total: number }
  | { type: "progress"; failed: boolean }
  | { type: "done"; evaluation: Evaluation }
  | { type: "error"; message: string };

export default function Evaluate() {
  const [questions, setQuestions] = useState<Question[]>([]);
  const [goldenSet, setGoldenSet] = useState<GoldenSet | null>(null);
  const [evaluations, setEvaluations] = useState<Evaluations>({});
  const [progress, setProgress] = useState<Progress | null>(null);
  const controller = useRef<AbortController | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [selectedQuestion, setSelectedQuestion] = useState<Question | null>(null);
  const [selectedMode, setSelectedMode] = useState<EvaluationMode>("standard");
  const [message, setMessage] = useState("");
  const [category, setCategory] = useState("Overall");

  useEffect(() => {
    async function loadQuestions() {
      try {
        const [response, version] = await Promise.all([fetch("/api/questions"), fetch("/api/evaluation/golden-set")]);
        if (!response.ok) throw new Error();
        setQuestions(await response.json());
        if (version.ok) setGoldenSet(await version.json());
      } catch { setMessage("Golden Set could not be loaded."); }
    }
    void loadQuestions();
    return () => controller.current?.abort();
  }, []);

  async function runEvaluation(systems: readonly EvaluationMode[]) {
    if (controller.current) return;
    const run = new AbortController();
    controller.current = run;
    const title = systems.length === 1 ? evaluationNames[systems[0]] : "all comparison";
    const current: Progress = { title, system: systems[0], total: questions.length * systems.length,
      completed: 0, modeTotal: questions.length, modeCompleted: 0, failed: 0 };
    setMessage("");
    setProgress({ ...current });
    try {
      for (const system of systems) {
        current.system = system;
        current.modeCompleted = 0;
        setProgress({ ...current });
        const response = await fetch("/api/evaluate/stream", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ system }), signal: run.signal,
        });
        if (!response.ok) {
          const error = await response.json().catch(() => null);
          throw new Error(typeof error?.detail === "string" ? error.detail : `HTTP ${response.status}`);
        }
        await readEventStream(response, data => {
          const event: EvaluationEvent = JSON.parse(data);
          if (event.type === "error") throw new Error(event.message);
          if (event.type === "start") {
            current.total += event.total - questions.length;
            current.modeTotal = event.total;
          }
          if (event.type === "progress") {
            current.completed += 1;
            current.modeCompleted += 1;
            if (event.failed) current.failed += 1;
          }
          if (event.type === "done") {
            setEvaluations(previous => ({ ...previous, [system]: event.evaluation }));
            if (event.evaluation.golden_set) setGoldenSet(event.evaluation.golden_set);
            return true;
          }
          setProgress({ ...current });
          return false;
        }, run.signal);
      }
      setMessage(current.failed ? `Evaluation finished. ${current.failed} questions reported errors.` : "Evaluation finished.");
    } catch (error) {
      setMessage(run.signal.aborted ? "Evaluation stopped." :
        `${evaluationNames[current.system]}: ${error instanceof Error ? error.message : "Evaluation was interrupted."}`);
    } finally {
      controller.current = null;
      setProgress(null);
    }
  }

  function downloadReport() {
    const report = evaluationReport(evaluations);
    const url = URL.createObjectURL(new Blob([report], { type: "text/markdown;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url; link.download = "evaluation-run.md"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const summaries = Array.from(evaluationSummaries(evaluations)).filter(row => row.category === category);
  const availableModes = [...comparisonModes, ...supplementaryModes].filter(mode => evaluations[mode]);
  const actions = [
    { title: "Main comparison", modes: comparisonModes },
    { title: "Additional search modes", modes: additionalModes },
    { title: "Experimental controls", modes: experimentalModes },
  ];
  const runDisabled = !!progress || !questions.length;
  const percent = progress?.total ? Math.floor(progress.completed * 100 / progress.total) : 0;

  function openQuestion(question: Question) {
    setSelectedQuestion(question);
    if (!availableModes.includes(selectedMode)) setSelectedMode(availableModes[0] ?? "standard");
    dialog.current?.showModal();
  }

  return (
    <main className="container">
      <h1>Evaluation</h1>
      <p className="muted">HelioWorks Golden Set · {goldenSet?.questions ?? (questions.length || "—")} seed questions
        {goldenSet && <> · <code title={goldenSet.sha256}>{goldenSet.sha256.slice(0, 12)}</code></>}
      </p>
      <div className="panel evaluation-run">
        {actions.map(({ title, modes }, index) => <section key={title}>
          <h2>{title}</h2>
          <div className="evaluation-actions">
            {index === 0 && <button onClick={() => runEvaluation(comparisonModes)} disabled={runDisabled}>Run all comparison</button>}
            {modes.map(mode => <button className="secondary-button" key={mode}
              onClick={() => runEvaluation([mode])} disabled={runDisabled}>{evaluationNames[mode]}</button>)}
          </div>
        </section>)}
        {progress && <div className="evaluation-progress">
          <div className="evaluation-progress-heading">
            <strong>Running {progress.title}</strong>
            <span>{progress.completed} / {progress.total} · {percent}%</span>
          </div>
          <progress aria-label="Evaluation progress" value={progress.completed} max={progress.total} />
          <div className="evaluation-progress-heading">
            <p className="muted" role="status">{evaluationNames[progress.system]} · {progress.modeCompleted} / {progress.modeTotal} completed
              {progress.failed > 0 && ` · ${progress.failed} with errors`}</p>
            <button className="secondary-button" onClick={() => controller.current?.abort()}>Stop</button>
          </div>
        </div>}
        {message && <p className="muted" role="status">{message}</p>}
      </div>
      <section className="panel evaluation-results" aria-busy={!!progress}>
        <div className="evaluation-progress-heading">
          <h2>Results</h2>
          <button className="secondary-button" onClick={downloadReport}
            disabled={!!progress || !canDownloadReport(evaluations)}>Download evaluation report</button>
        </div>
        <p className="muted">Local Graph RAG includes Standard fallback. Source Recall uses expected documents. Each metric shows the number of questions measured. A dash indicates missing or unavailable data.</p>
        {(["auto", "auto-cost"] as const).map(mode => {
          const run = evaluations[mode];
          const routing = routingSummary(run?.results ?? [], run?.routing_summary);
          return routing && <p key={mode} className="muted"><strong>{evaluationNames[mode]} routing.</strong> {routing}</p>;
        })}
        {Object.values(evaluations).map(run => (
          run.observability && run.observability !== "disabled" && <p key={run.system} className="muted">
            {evaluationNames[run.system]} · Langfuse {run.observability === "pending-confirmation"
              ? "submitted, Cloud visibility pending" : run.observability}
          </p>
        ))}
        {Object.keys(evaluations).length > 0 && <>
          <label htmlFor="evaluation-category">Question type</label>
          <select id="evaluation-category" value={category} onChange={event => setCategory(event.target.value)}>
            {Object.entries(categories).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
          {summaries.length ? <>
            <MetricTable group="Retrieval" rows={summaries} />
            <MetricTable group="Generation" rows={summaries} />
            <h3>Performance</h3>
            <div className="evaluation-table"><table>
              <thead><tr><th scope="col">Mode</th><th scope="col">Finished</th><th scope="col">Avg. answer time</th>
                <th scope="col">Search and answer</th><th scope="col">DeepEval judge</th><th scope="col">Reranking</th></tr></thead>
              <tbody>{summaries.map(({ mode, summary }) => <tr key={mode}>
                <th scope="row">{evaluationNames[mode]}</th><td>{summary.successful} / {summary.total}
                  {summary.incomplete > 0 && <small className="evaluation-count">{summary.incomplete} with incomplete evidence</small>}
                </td><td>{seconds(summary.average_response_time_seconds)}</td>
                <td>{work(summary.calls)}
                  <small className="evaluation-count">{tokenPair(summary.token_usage)} input/output · {dollars(summary.cost_usd)}</small>
                  {summary.embedding_calls != null && <small className="evaluation-count">
                    {summary.embedding_calls} embedding calls · {summary.embedding_tokens ?? "—"} tokens
                  </small>}
                </td>
                <td>{summary.judge_calls ?? "—"} calls · {seconds(summary.judge_seconds)}
                  <small className="evaluation-count">{tokenPair(summary.judge_token_usage)} input/output · {dollars(summary.judge_cost_usd)}</small></td>
                <td>{seconds(summary.rerank_seconds)}
                  {summary.rerank_load_seconds != null && <small className="evaluation-count">Model load {seconds(summary.rerank_load_seconds)}</small>}</td>
              </tr>)}</tbody>
            </table></div>
          </> : <p className="muted">No results for this question type.</p>}
        </>}
      </section>
      <section className="panel evaluation-results">
        <h2>Question details</h2>
        <div className="evaluation-tiles">
          {questions.filter(question => category === "Overall" || question.type === category).map(question => {
            const count = availableModes.filter(mode => evaluations[mode]?.results.some(result => result.id === question.id)).length;
            return <button className="evaluation-tile" key={question.id} onClick={() => openQuestion(question)}>
              <strong>{question.id}</strong>
              <small>{categories[question.type] ?? question.type}</small>
              <small>{count ? `${count} evaluated` : "Awaiting results"}</small>
            </button>;
          })}
        </div>
      </section>
      <dialog className="evaluation-dialog" ref={dialog} onClose={() => setSelectedQuestion(null)}
        aria-labelledby="evaluation-question-title">
        <div className="evaluation-progress-heading evaluation-dialog-heading">
          <h2 id="evaluation-question-title">{selectedQuestion?.id} · {selectedQuestion && categories[selectedQuestion.type]}</h2>
          <button className="secondary-button" autoFocus onClick={() => dialog.current?.close()}>Close</button>
        </div>
        {selectedQuestion && <>
          {availableModes.length > 0 && <div className="evaluation-mode">
            <label htmlFor="question-mode">Search mode</label>
            <select id="question-mode" value={selectedMode} onChange={event => setSelectedMode(event.target.value as EvaluationMode)}>
              {availableModes.map(mode => <option key={mode} value={mode}>{evaluationNames[mode]}</option>)}
            </select>
          </div>}
          <div className="evaluation-answers">
            <h3>Question</h3>
            <p>{selectedQuestion.question}</p>
            <h3>Expected answer</h3>
            <p className="evaluation-answer">{selectedQuestion.expected_answer}</p>
          </div>
          <QuestionAnswer result={evaluations[selectedMode]?.results.find(result => result.id === selectedQuestion.id)}
            question={selectedQuestion} mode={selectedMode} />
        </>}
      </dialog>
    </main>
  );
}

function MetricTable({ group, rows }: { group: MetricGroup; rows: EvaluationSummary[] }) {
  const { description, metrics } = metricGroups[group];
  return <>
    <h3>{group}</h3>
    <p className="muted evaluation-metric-description">{description}</p>
    <details className="evaluation-metric-guide">
      <summary>{group} metric guide</summary>
      <dl>{Object.values(metrics).map(metric => <div key={metric.label}>
        <dt>{metric.label}</dt>
        <dd>{metric.description} <small>{metric.method}</small></dd>
      </div>)}</dl>
    </details>
    <div className="evaluation-table"><table>
      <thead><tr><th scope="col">Mode</th>
        {Object.entries(metrics).map(([key, metric]) => <th key={key} scope="col">{metric.label}</th>)}
      </tr></thead>
      <tbody>{rows.map(({ mode, summary }) => <tr key={mode}>
        <th scope="row">{evaluationNames[mode]}</th>
        {Object.keys(metrics).map(key => {
          const metric = metricMean(summary, key);
          return <td key={key}>{coverage(metric.mean)}<small className="evaluation-count">{metric.measured} / {summary.total}</small></td>;
        })}
      </tr>)}</tbody>
    </table></div>
  </>;
}

function QuestionMetrics({ result, mode, group }: { result: Result; mode: EvaluationMode; group: MetricGroup }) {
  const { description, metrics } = metricGroups[group];
  const reasons = [];
  for (const [key, { label }] of Object.entries(metrics)) {
    const { reason, error } = metricScore(result, key);
    if (reason || error) reasons.push(<div key={key}>
      <dt>{label}</dt>
      {reason && <dd>{reason}</dd>}
      {error && <dd className="evaluation-error">{error}</dd>}
    </div>);
  }
  return <details className="evaluation-section">
    <summary>{group} metrics</summary>
    <p className="muted evaluation-metric-description">{description}</p>
    <div className="evaluation-table evaluation-detail-table evaluation-score-table"><table>
      <thead><tr><th scope="col">Metric</th><th scope="col">Method</th><th scope="col">Score</th></tr></thead>
      <tbody>{Object.entries(metrics).map(([key, metric]) => <tr key={key}>
        <th scope="row">{metric.label}<small className="evaluation-count">{metric.description}</small></th>
        <td>{metric.method}</td><td>{scoreLabel(result, key, mode)}</td>
      </tr>)}</tbody>
    </table></div>
    {reasons.length > 0 && <details className="evaluation-subsection">
      <summary>Detailed judge reasons</summary>
      <dl className="evaluation-judge-reasons">{reasons}</dl>
    </details>}
  </details>;
}

function QuestionSources({ result, expected }: { result?: Result; expected: string[] }) {
  const documents = result ? retrievedDocuments(result) : null;
  const required = Array.from(new Set(expected));
  const found = required.filter(name => documents?.has(name)).length;
  const citations = result?.cited_references;
  return <details className="evaluation-section">
    <summary>Sources and evidence</summary>
    <h4>Expected documents</h4>
    {required.length > 0 ? <>
      <p className="muted">Expected documents retrieved: {documents ? `${found} / ${required.length}` : "Not measured"}</p>
      <div className="evaluation-table evaluation-detail-table"><table>
        <thead><tr><th scope="col">Document</th><th scope="col">Status</th></tr></thead>
        <tbody>{required.map(name => <tr key={name}>
          <th scope="row">{name}</th>
          <td>{documents ? documents.has(name) ? "Found" : "Missing" : "Not measured"}</td>
        </tr>)}</tbody>
      </table></div>
    </> : <p className="muted">None specified.</p>}
    <h4>Retrieved documents</h4>
    {documents?.size ? <div className="evaluation-table evaluation-detail-table"><table>
      <thead><tr><th scope="col">Document</th><th scope="col">Returned chunks</th></tr></thead>
      <tbody>{Array.from(documents, ([name, chunks]) => <tr key={name}>
        <th scope="row">{name}</th><td>{Array.from(chunks, chunk => `#${chunk}`).join(", ") || "—"}</td>
      </tr>)}</tbody>
    </table></div> : <p className="muted">{documents ? "None" : "Not measured"}</p>}
    <h4>Answer citations</h4>
    {citations?.length ? <ul>{citations.map(reference => <li key={reference}>{reference}</li>)}</ul>
      : <p className="muted">{citations ? "None" : "Not measured"}</p>}
    {result && result.sources.length > 0 && <details className="evaluation-subsection">
      <summary>Source excerpts</summary>
      <p className="muted">Short previews of the returned sources.</p>
      <SourceList sources={result.sources} />
    </details>}
    <UsedGraph subgraph={result?.subgraph} retrieval={result?.retrieval} />
  </details>;
}

function QuestionPerformance({ result }: { result: Result }) {
  const global = result.global_retrieval;
  const totalCost = totalApiCost(result);
  const operations = [
    ["Query embedding", result.embedding_calls], ["Vector search", result.calls?.vector_searches],
    ["Graph query", result.calls?.graph_queries], ["Application LLM", result.calls?.llm],
    ["DeepEval judge", result.judge_calls],
  ];
  const globalCalls = [["Selector", global?.selection_calls], ["Map", global?.map_calls], ["Reduce", global?.reduce_calls]];
  const usage = [
    ["Input tokens", result.token_usage?.input_tokens, result.judge_token_usage?.input_tokens],
    ["Output tokens", result.token_usage?.output_tokens, result.judge_token_usage?.output_tokens],
    ["Total model tokens", result.token_usage?.total_tokens, result.judge_token_usage?.total_tokens],
    ["Time", seconds(result.response_time_seconds), seconds(result.judge_seconds)],
    ["Estimated API cost", dollars(result.cost_usd), dollars(result.judge_cost_usd)],
  ];
  return <details className="evaluation-section">
    <summary>Performance and cost</summary>
    <div className="evaluation-usage">
      <div className="evaluation-table evaluation-detail-table"><table>
        <thead><tr><th scope="col">Operation</th><th scope="col">Calls</th></tr></thead>
        <tbody>{operations.map(([label, count]) => <tr key={label}>
          <th scope="row">{label}</th><td>{count ?? "—"}</td>
        </tr>)}</tbody>
      </table></div>
      <div className="evaluation-table evaluation-detail-table"><table>
        <thead><tr><th scope="col">Usage</th><th scope="col">Application</th><th scope="col">DeepEval judge</th></tr></thead>
        <tbody>{usage.map(([label, application, judge]) => <tr key={label}>
          <th scope="row">{label}</th><td>{application ?? "—"}</td><td>{judge ?? "—"}</td>
        </tr>)}</tbody>
      </table></div>
    </div>
    <p className="muted">Embedding usage: {result.embedding_tokens == null ? "—" : `${result.embedding_tokens} tokens`}</p>
    <p><strong>Total estimated API cost</strong> · {totalCost == null ? "Unavailable" : dollars(totalCost)}</p>
    {global && <>
      <h4>Global report processing</h4>
      <p className="muted">
        {global.selection && <>Selection: {global.selection} · </>}
        Reports available: {global.reports_available} · {global.reports_considered != null && <>Considered by selector: {global.reports_considered} · </>}
        Selected: {global.reports_selected}
      </p>
      <p className="muted">
        {globalCalls.map(([label, count]) => count != null && <span className="evaluation-global-call" key={label}>{label}: {count}</span>)}
        Useful parts: {global.positive_answers} · Used in Reduce: {global.used_answers} · Context: {global.context_tokens} tokens
      </p>
      {globalCalls.some(([, count]) => count != null) && <p className="muted">Selector, Map, and Reduce calls are included in Application LLM.</p>}
    </>}
    <ModernSearchDetails result={result} />
    {result.routing && <p className="muted">Routing: {result.routing.calls} of the application model calls · {seconds(result.routing.seconds)}
      {result.routing.usage && <> · {tokens(result.routing.usage)}</>}</p>}
    {(result.rerank_seconds != null || result.rerank_load_seconds != null) && <p className="muted">
      Reranking: {seconds(result.rerank_seconds)} · Model load: {seconds(result.rerank_load_seconds)}
    </p>}
    {result.measurement_source && result.measurement_source !== "fresh" && <p className="muted">Measurement source · {result.measurement_source}</p>}
  </details>;
}

function QuestionAnswer({ result, question, mode }: { result?: Result; question: Question; mode: EvaluationMode }) {
  const route = result && routeDetails({ routed_mode: result.routed_mode, fallback: result.fallback, acceptable_modes: result.acceptable_modes });
  return <>
    <div className="evaluation-answers">
      <h3>Generated answer</h3>
      {route && <p className="muted">{route}</p>}
      <p className="evaluation-answer">{result?.answer ?? (result ? "No answer was returned." : "No evaluation result yet.")}</p>
      {result?.error && <p className="evaluation-error" role="alert">{result.error}</p>}
      {result && !result.error && (result.status !== "complete" || result.note) && <p className="muted">
        {result.note || evidenceStatus(result.status, result.routed_mode ?? mode)}
      </p>}
    </div>
    {result && <>
      <dl className="evaluation-key-metrics">
        <div><dt>{generationMetrics.answer_correctness.label}</dt><dd>{scoreLabel(result, "answer_correctness", mode)}</dd></div>
        <div><dt>{generationMetrics.faithfulness.label}</dt><dd>{scoreLabel(result, "faithfulness", mode)}</dd></div>
        <div><dt>{retrievalMetrics.source_recall.label}</dt><dd>{scoreLabel(result, "source_recall", mode)}</dd></div>
        <div><dt>Response time</dt><dd>{seconds(result.response_time_seconds)}</dd></div>
      </dl>
      <QuestionMetrics result={result} mode={mode} group="Retrieval" />
      <QuestionMetrics result={result} mode={mode} group="Generation" />
    </>}
    <QuestionSources result={result} expected={result?.required_sources ?? question.required_sources} />
    {result && <QuestionPerformance result={result} />}
  </>;
}
