"use client";

import { useEffect, useRef, useState } from "react";
import { readEventStream } from "../chat-stream";
import {
  additionalModes, experimentalModes, canDownloadReport, comparisonModes, coverage, dollars, evaluationNames, evaluationReport, evaluationSummaries,
  evidenceStatus, generationMetrics, globalSummary, metricMean, metricScore, retrievalMetrics, routeDetails,
  routingSummary, seconds, supplementaryModes, tokenPair, tokens, work,
  type Evaluation, type EvaluationMode, type EvaluationSummary, type Evaluations, type GoldenSet, type Question, type Result,
} from "../evaluation-report";
import { SourceList, UsedGraph } from "../graph-evidence";

const categories: Record<string, string> = { Overall: "Overall", local: "Fact lookup", "multi-hop": "Multi-hop", global: "Global synthesis" };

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
            <MetricTable title="Retrieval" labels={retrievalMetrics} rows={summaries} />
            <MetricTable title="Generation" labels={generationMetrics} rows={summaries} />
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
        <div className="evaluation-progress-heading">
          <h2 id="evaluation-question-title">{selectedQuestion?.id} · {selectedQuestion && categories[selectedQuestion.type]}</h2>
          <button className="secondary-button" autoFocus onClick={() => dialog.current?.close()}>Close</button>
        </div>
        {selectedQuestion && <>
          <h3>{selectedQuestion.question}</h3>
          <p className="evaluation-answer"><strong>Expected answer</strong><br />{selectedQuestion.expected_answer}</p>
          <p className="muted">Expected sources · {selectedQuestion.required_sources.join(", ")}</p>
          {availableModes.length > 0 ? <>
            <label htmlFor="question-mode">Search mode</label>
            <select id="question-mode" value={selectedMode} onChange={event => setSelectedMode(event.target.value as EvaluationMode)}>
              {availableModes.map(mode => <option key={mode} value={mode}>{evaluationNames[mode]}</option>)}
            </select>
            <QuestionAnswer result={evaluations[selectedMode]?.results.find(result => result.id === selectedQuestion.id)} mode={selectedMode} />
          </> : <p className="muted">Run an evaluation to see answers and scores.</p>}
        </>}
      </dialog>
    </main>
  );
}

function MetricTable({ title, labels, rows }: {
  title: string; labels: Record<string, string>; rows: EvaluationSummary[];
}) {
  return <>
    <h3>{title}</h3>
    <div className="evaluation-table"><table>
      <thead><tr><th scope="col">Mode</th>
        {Object.entries(labels).map(([key, label]) => <th key={key} scope="col">{label}</th>)}
      </tr></thead>
      <tbody>{rows.map(({ mode, summary }) => <tr key={mode}>
        <th scope="row">{evaluationNames[mode]}</th>
        {Object.keys(labels).map(key => {
          const metric = metricMean(summary, key);
          return <td key={key}>{coverage(metric.mean)}<small className="evaluation-count">{metric.measured} / {summary.total}</small></td>;
        })}
      </tr>)}</tbody>
    </table></div>
  </>;
}

function QuestionMetrics({ result }: { result: Result }) {
  return <details className="optional-comparison">
    <summary>Metrics and judge reasons</summary>
    {([["Retrieval", retrievalMetrics], ["Generation", generationMetrics]] as const).map(([title, labels]) => <div key={title}>
      <h4>{title}</h4>
      <ul className="evaluation-metrics">{Object.entries(labels).map(([key, label]) => {
        const metric = metricScore(result, key);
        return <li key={key}>
          <strong>{label}</strong> · {coverage(metric.score)}
          {metric.reason && <span className="muted evaluation-count">{metric.reason}</span>}
          {metric.error && <span className="evaluation-error evaluation-count">{metric.error}</span>}
        </li>;
      })}</ul>
    </div>)}
    <p className="muted">Judge · {result.judge_calls ?? "—"} calls · {seconds(result.judge_seconds)}
      {" · "}{tokenPair(result.judge_token_usage)} input/output · estimated {dollars(result.judge_cost_usd)}</p>
  </details>;
}

function QuestionAnswer({ result: item, mode }: { result?: Result; mode: EvaluationMode }) {
  if (!item) return <p className="muted">No evaluation results for this mode.</p>;
  const route = routeDetails(item);
  return <>
    {item.error && <p className="evaluation-error" role="alert">{item.error}</p>}
    <p className="evaluation-answer">{item.answer ?? "No answer was returned."}</p>
    <dl className="evaluation-key-metrics">
      <div><dt>Answer Correctness</dt><dd>{coverage(metricScore(item, "answer_correctness").score)}</dd></div>
      <div><dt>Faithfulness</dt><dd>{coverage(metricScore(item, "faithfulness").score)}</dd></div>
      <div><dt>Source Recall</dt><dd>{coverage(item.source_coverage)}</dd></div>
      <div><dt>Response time</dt><dd>{seconds(item.response_time_seconds)}</dd></div>
    </dl>
    {route && <p className="muted">{route}</p>}
    {item.metrics && <QuestionMetrics result={item} />}
    <details className="optional-comparison">
      <summary>Sources and search performance</summary>
      <p className="muted">{evidenceStatus(item.status, item.routed_mode ?? mode)} · {work(item.calls)} · {dollars(item.cost_usd)}</p>
      {item.token_usage && <p className="muted">{tokens(item.token_usage)}</p>}
      {item.embedding_calls != null && <p className="muted">{item.embedding_calls} embedding calls · {item.embedding_tokens ?? "—"} tokens</p>}
      {item.rerank_seconds != null && <p className="muted">Reranking {seconds(item.rerank_seconds)}
        {item.rerank_load_seconds != null && <> · Model load {seconds(item.rerank_load_seconds)}</>}</p>}
      {item.global_retrieval && <p className="muted">{globalSummary(item.global_retrieval)}</p>}
      {item.note && <p className="muted">{item.note}</p>}
      {item.measurement_source && item.measurement_source !== "fresh" && <p className="muted">Measurement source · {item.measurement_source}</p>}
      <UsedGraph subgraph={item.subgraph} retrieval={item.retrieval} />
      {item.retrieved_sources && <p className="muted">Retrieved documents · {item.retrieved_sources.join(", ") || "none"}</p>}
      {item.cited_references && <p className="muted">Answer citations · {item.cited_references.join(", ") || "none"}</p>}
      {item.sources.length ? <SourceList sources={item.sources} /> : <p className="muted">No sources were returned.</p>}
    </details>
  </>;
}
