"use client";

import { useEffect, useRef, useState } from "react";
import { readChatStream, requestChat, type GraphEvidence, type Source, type SearchSystem, type VectorMode } from "./chat-stream";
import { UsedGraph } from "./graph-evidence";

type ChatResult = { answer: string; sources: Source[] } & GraphEvidence;
type CorpusStatus = { documents: number; ready: boolean; seed_ready: boolean };
type GraphStatus = { ready: boolean; uploads_ready: boolean };
type UploadResult = { filename: string; unchanged: boolean };

export default function Home() {
  const [corpus, setCorpus] = useState<CorpusStatus | null>();
  const [graph, setGraph] = useState<GraphStatus | null>();
  const [localGraph, setLocalGraph] = useState<GraphStatus | null>();
  const [system, setSystem] = useState<SearchSystem>("vector");
  const [graphFilename, setGraphFilename] = useState("");
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<ChatResult | null>(null);
  const [message, setMessage] = useState("");
  const [activity, setActivity] = useState<"index" | "ask" | "upload" | null>(null);
  const busy = activity !== null;
  const [file, setFile] = useState<File | null>(null);
  const [extractGraph, setExtractGraph] = useState(false);
  const [uploadMessage, setUploadMessage] = useState("");
  const [uploadError, setUploadError] = useState(false);
  const [mode, setMode] = useState<VectorMode>("standard");
  const controller = useRef<AbortController | null>(null);
  const graphReady = graphFilename.trim() ? graph?.uploads_ready : graph?.ready;
  const localReady = localGraph?.ready || localGraph?.uploads_ready;
  const knowledgeBase = system === "vector" ? corpus : system === "graph" ? graph : localGraph;
  const ready = system === "vector" ? corpus?.ready : system === "graph" ? graphReady : localReady;

  async function refresh() {
    try {
      const response = await fetch("/api/corpus");
      if (!response.ok) throw new Error("Service unavailable");
      setCorpus(await response.json());
    } catch { setCorpus(null); }
  }

  async function refreshGraph() {
    try {
      const response = await fetch("/api/graph");
      if (!response.ok) throw new Error();
      setGraph(await response.json());
    } catch { setGraph(null); }
  }

  async function refreshLocalGraph() {
    try {
      const response = await fetch("/api/local-graph");
      if (!response.ok) throw new Error();
      setLocalGraph(await response.json());
    } catch { setLocalGraph(null); }
  }

  useEffect(() => {
    void refresh();
    void refreshGraph();
    return () => { controller.current?.abort(); };
  }, []);

  async function indexCorpus() {
    setActivity("index"); setMessage("Preparing documents...");
    try {
      const response = await fetch("/api/ingest/seed", { method: "POST" });
      if (!response.ok) throw new Error("The request could not be completed.");
      setMessage("Documents are ready.");
      await refresh();
    } catch (error) { setMessage(String(error)); }
    finally { setActivity(null); }
  }

  async function ask() {
    if (question.trim().length < 3 || controller.current) return;
    const current = new AbortController();
    controller.current = current;
    setActivity("ask"); setMessage("Searching documents…"); setResult(null);
    try {
      const response = await requestChat(question, system, mode, current.signal, graphFilename.trim() || undefined);
      await readChatStream(response, event => {
        if (event.type === "sources") {
          setResult({ answer: "", sources: event.sources, subgraph: event.subgraph, retrieval: event.retrieval });
          setMessage("Writing answer…");
        }
        if (event.type === "token") {
          setResult(previous => previous ? { ...previous, answer: previous.answer + event.text } : previous);
          setMessage("");
        }
      }, current.signal);
      setMessage("");
    } catch {
      setMessage(current.signal.aborted ? "Response stopped." : "The answer could not be completed. Please try again.");
    } finally {
      controller.current = null;
      setActivity(null);
    }
  }

  async function upload() {
    if (!file) return;
    setActivity("upload"); setUploadError(false);
    setUploadMessage(extractGraph ? `Adding ${file.name} and extracting facts…` : `Adding ${file.name}…`);
    let failure = "The document could not be added. Please try again.";
    try {
      const body = new FormData();
      body.append("file", file);
      if (extractGraph) body.append("extract_graph", "true");
      const response = await fetch("/api/ingest/upload", { method: "POST", body });
      if (!response.ok) {
        const error = await response.json();
        if (typeof error.detail === "string") failure = error.detail;
        throw new Error();
      }
      const result: UploadResult = await response.json();
      setExtractGraph(false);
      setUploadMessage(`${result.filename} ${result.unchanged ? "is already available." : "is ready to search."}`);
      await Promise.all([refresh(), refreshGraph(), refreshLocalGraph()]);
    } catch {
      setUploadError(true);
      setUploadMessage(`${file.name}: ${failure}`);
    } finally { setActivity(null); }
  }

  return (
    <main className="container">
      <h1>Knowledge assistant</h1>
      <p className="muted">Search company documents and your uploads, and explore their sources.</p>
      {knowledgeBase === null && <p role="status">Knowledge base is unavailable.</p>}
      <div className="columns">
        <section className={system === "vector" ? "panel" : "panel graph-chat"}>
          <h2>Chat</h2>
          <label htmlFor="search-system" className="muted">Search system</label>
          <select id="search-system" value={system} disabled={busy} onChange={event => {
            const selected = event.target.value as SearchSystem;
            setSystem(selected);
            if (selected === "local-graph") void refreshLocalGraph();
          }}>
            <option value="vector">Vector RAG</option><option value="graph">Graph RAG</option><option value="local-graph">Local Graph RAG</option>
          </select>
          {system === "vector" && <>
          <label htmlFor="search-mode" className="muted">Search mode</label>
          <select id="search-mode" value={mode} disabled={busy} onChange={event => setMode(event.target.value as VectorMode)}>
            <option value="standard">Standard</option><option value="multi-step">Multi-step</option>
          </select>
          </>}
          {system === "graph" && <div className="graph-filename">
            <label htmlFor="graph-filename" className="muted">Uploaded filename (optional)</label>
            <input id="graph-filename" type="text" value={graphFilename} maxLength={100} disabled={busy}
              onChange={event => setGraphFilename(event.target.value)} placeholder="e.g. minutes.pdf" aria-describedby="graph-filename-help" />
            <small id="graph-filename-help" className="muted">Leave blank to search company facts.</small>
          </div>}
          <label htmlFor="question" className="muted">Your question</label>
          <textarea id="question" value={question} onChange={event => setQuestion(event.target.value)} placeholder="Ki vezeti az Atlas projektet?" />
          <button onClick={ask} disabled={busy || !ready || question.trim().length < 3}>Ask</button>
          {activity === "ask" && <button className="stop" onClick={() => controller.current?.abort()}>Stop</button>}
          {message && <p className="muted" role="status">{message}</p>}
          {result && <div className="answer"><h2>Answer</h2><p>{result.answer}</p>
            <UsedGraph subgraph={result.subgraph} retrieval={result.retrieval} expanded />
            <h2 className="section-title">Sources</h2>
            <ul>{result.sources.map(source => <li key={source.reference}><strong>{source.reference}</strong><p className="muted">{source.snippet}</p></li>)}</ul>
          </div>}
        </section>
        <section className="panel">
          <h2>Documents</h2>
          {corpus && <p className="muted">{corpus.documents} built-in documents available.</p>}
          {system === "vector" && corpus?.ready && <p className="muted">Ready to search.</p>}
          {system === "graph" && graph && <p className="muted">{graphReady ? "Graph search is ready." : "Graph search is not ready."}</p>}
          {system === "local-graph" && <>
            <p className="muted">{localReady ? "Local Graph RAG is ready." : "Local Graph RAG needs extracted documents."}</p>
            {!localReady && <button onClick={refreshLocalGraph} disabled={busy}>Refresh graph status</button>}
          </>}
          {system === "vector" && corpus && !corpus.seed_ready && <button onClick={indexCorpus} disabled={busy}>Prepare documents</button>}
          <h2 className="section-title">Upload a document</h2>
          <p className="muted">TXT, MD, PDF, DOCX, HTML or XLSX · Up to 10 MB</p>
          <label htmlFor="document" className="muted">Choose a document</label>
          <input id="document" type="file" accept=".txt,.md,.pdf,.docx,.html,.xlsx" disabled={busy}
            onChange={event => { setFile(event.target.files?.[0] ?? null); setUploadMessage(""); }} />
          <label className="extract-option"><input type="checkbox" checked={extractGraph} disabled={busy}
            onChange={event => setExtractGraph(event.target.checked)} /> Extract facts for Local Graph RAG (uses API credits)</label>
          <button onClick={upload} disabled={busy || !file}>Upload</button>
          {uploadMessage && <p className={uploadError ? "evaluation-error" : "muted"} role={uploadError ? "alert" : "status"}>{uploadMessage}</p>}
        </section>
      </div>
    </main>
  );
}
