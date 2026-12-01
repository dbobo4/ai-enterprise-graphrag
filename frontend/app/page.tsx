"use client";

import { useEffect, useRef, useState } from "react";
import { readChatStream, requestChat, type GraphEvidence, type SearchDetails, type SearchMode, type Source } from "./chat-stream";
import { evaluationNames, globalSummary, routeDetails, searchModes } from "./evaluation-report";
import { ModernSearchDetails, SourceList, UsedGraph } from "./graph-evidence";

type ChatResult = { answer: string | null; sources: Source[] } & GraphEvidence & SearchDetails;
type CorpusStatus = { documents: number; ready: boolean; seed_ready: boolean };
type UploadResult = { filename: string; document_id: string; unchanged: boolean };
type CommunityIndex = {
  ready: boolean; stale: boolean; communities: number; isolated: number; uploads_ready: boolean;
  levels: { level: number; communities: number; reports: number; min_size: number; max_size: number }[];
  reports: { id: string; level: number; title: string; summary: string; sources: string[] }[];
};

export default function Home() {
  const [corpus, setCorpus] = useState<CorpusStatus | null>();
  const [localReady, setLocalReady] = useState<boolean | null>();
  const [mode, setMode] = useState<SearchMode>("standard");
  const [filename, setFilename] = useState("");
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<ChatResult | null>(null);
  const [message, setMessage] = useState("");
  const [activity, setActivity] = useState<"index" | "reports" | "ask" | "upload" | null>(null);
  const busy = activity !== null;
  const [file, setFile] = useState<File | null>(null);
  const [extractGraph, setExtractGraph] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<{ message: string; error?: boolean } | null>(null);
  const [seedIndex, setSeedIndex] = useState<CommunityIndex | null>();
  const [communityUpload, setCommunityUpload] = useState<UploadResult & { index?: CommunityIndex | null }>();
  const [showUploadIndex, setShowUploadIndex] = useState(false);
  const [communityMessage, setCommunityMessage] = useState("");
  const controller = useRef<AbortController | null>(null);
  const vectorMode = mode === "standard" || mode === "multi-step";
  const graphMode = mode === "local-graph" || mode === "ppr";
  const reportMode = mode === "global-graph" || mode === "drift";
  const knowledgeBaseUnavailable = vectorMode ? corpus === null
    : graphMode ? localReady === null : reportMode && seedIndex === null;
  const ready = vectorMode ? corpus?.ready : graphMode ? localReady
    : reportMode ? seedIndex?.ready || seedIndex?.uploads_ready : true;
  const communityIndex = showUploadIndex ? communityUpload?.index : seedIndex;
  const communityDocument = showUploadIndex ? communityUpload?.document_id : undefined;
  const route = result ? routeDetails(result) : "";
  const uploadMessage = uploadStatus?.message ?? (activity === "upload" && file
    ? `Adding ${file.name}${extractGraph ? " and extracting facts" : ""}…`
    : "");
  let chatStatus = message;
  if (activity === "ask") {
    if (!result) {
      if (mode === "auto") chatStatus = "Choosing a search mode…";
      else if (mode === "drift") chatStatus = "Exploring community reports and follow-ups…";
      else chatStatus = "Retrieving evidence…";
    }
    else chatStatus = result.answer === null ? "Writing answer…" : "";
  }

  async function refreshStatus(endpoint: "corpus" | "local-graph") {
    const status = await fetch(`/api/${endpoint}`)
      .then(response => response.ok ? response.json() : null)
      .catch(() => null);
    if (endpoint === "corpus") setCorpus(status);
    else setLocalReady(status === null ? null : Boolean(status.ready || status.uploads_ready));
  }

  function communityQuery(documentId?: string) {
    return documentId ? `?document_id=${encodeURIComponent(documentId)}` : "";
  }

  async function refreshCommunities(documentId?: string) {
    const index: CommunityIndex | null = await fetch(`/api/communities${communityQuery(documentId)}`)
      .then(response => response.ok ? response.json() : null)
      .catch(() => null);
    if (documentId) setCommunityUpload(previous => previous?.document_id === documentId ? { ...previous, index } : previous);
    else setSeedIndex(index);
  }

  useEffect(() => {
    void refreshStatus("corpus");
    void refreshCommunities();
    return () => { controller.current?.abort(); };
  }, []);

  async function indexCorpus() {
    setActivity("index"); setMessage("Preparing documents...");
    try {
      const response = await fetch("/api/ingest/seed", { method: "POST" });
      if (!response.ok) throw new Error("The request could not be completed.");
      setMessage("Documents are ready.");
      await refreshStatus("corpus");
    } catch (error) { setMessage(String(error)); }
    finally { setActivity(null); }
  }

  async function buildCommunities() {
    setActivity("reports"); setCommunityMessage("Building community reports…");
    try {
      const response = await fetch(`/api/ingest/communities${communityQuery(communityDocument)}`, { method: "POST" });
      if (!response.ok) {
        const error = await response.json().catch(() => null);
        throw new Error(typeof error?.detail === "string" ? error.detail : "Community reports could not be prepared.");
      }
      const index: CommunityIndex = await response.json();
      if (communityDocument) {
        setCommunityUpload(previous => previous?.document_id === communityDocument ? { ...previous, index } : previous);
        setSeedIndex(previous => previous && { ...previous, uploads_ready: index.uploads_ready });
      } else {
        setSeedIndex(index);
      }
      setCommunityMessage(index.ready ? "Community reports are ready." : "The index changed. Refresh the community reports.");
    } catch (error) {
      setCommunityMessage(error instanceof Error ? error.message : "Community reports could not be prepared.");
      if (communityDocument) await refreshCommunities(communityDocument);
      await refreshCommunities();
    } finally {
      setActivity(null);
    }
  }

  async function ask() {
    if (question.trim().length < 3 || controller.current) return;
    const current = new AbortController();
    controller.current = current;
    setActivity("ask"); setMessage(""); setResult(null);
    let failure = "The answer could not be completed. Please try again.";
    try {
      const response = await requestChat(question, mode, current.signal, filename);
      await readChatStream(response, event => {
        if (event.type === "sources") {
          setResult({ ...event, answer: null });
        } else if (event.type === "token") {
          setResult(previous => previous && { ...previous, answer: (previous.answer ?? "") + event.text });
        } else if (event.type === "error") {
          failure = event.message;
        }
      }, current.signal);
    } catch {
      setMessage(current.signal.aborted ? "Response stopped." : failure);
    } finally {
      controller.current = null;
      setActivity(null);
    }
  }

  async function upload() {
    if (!file) return;
    setActivity("upload");
    setUploadStatus(null);
    const fallback = "The document could not be added. Please try again.";
    try {
      const body = new FormData();
      body.append("file", file);
      if (extractGraph) body.append("extract_graph", "true");
      const response = await fetch("/api/ingest/upload", { method: "POST", body });
      if (!response.ok) {
        const error = await response.json().catch(() => null);
        const detail = typeof error?.detail === "string" ? error.detail : fallback;
        setUploadStatus({ message: `${file.name}: ${detail}`, error: true });
        return;
      }
      const result: UploadResult = await response.json();
      if (extractGraph) {
        setCommunityUpload(result);
        if (showUploadIndex) await refreshCommunities(result.document_id);
      }
      setExtractGraph(false);
      setUploadStatus({ message: `${result.filename} ${result.unchanged ? "is already available." : "is ready to search."}` });
      await Promise.all([refreshStatus("corpus"), refreshStatus("local-graph"), refreshCommunities()]);
    } catch {
      setUploadStatus({ message: `${file.name}: ${fallback}`, error: true });
    } finally { setActivity(null); }
  }

  return (
    <main className="container">
      <h1>Knowledge assistant</h1>
      <p className="muted">Search company documents and your uploads, and explore their sources.</p>
      {knowledgeBaseUnavailable && <p role="status">Knowledge base is unavailable.</p>}
      <div className="columns">
        <section className="panel chat-panel">
          <h2>Chat</h2>
          <label htmlFor="search-mode" className="muted">Search mode</label>
          <select id="search-mode" value={mode} disabled={busy} onChange={event => {
            const selected = event.target.value as SearchMode;
            setMode(selected);
            if (selected === "local-graph" || selected === "ppr") void refreshStatus("local-graph");
            if (selected === "global-graph" || selected === "drift") void refreshCommunities();
          }}>
            {searchModes.map(mode => <option key={mode} value={mode}>{evaluationNames[mode]}</option>)}
          </select>
          {vectorMode && <div className="filename-filter">
            <label htmlFor="filename" className="muted">Uploaded filename (optional)</label>
            <input id="filename" type="text" value={filename} maxLength={100} disabled={busy}
              onChange={event => setFilename(event.target.value)} placeholder="e.g. minutes.pdf" aria-describedby="filename-help" />
            <small id="filename-help" className="muted">Enter a saved filename to search matching uploads.</small>
          </div>}
          <label htmlFor="question" className="muted">Your question</label>
          <textarea id="question" value={question} onChange={event => setQuestion(event.target.value)} placeholder="Ki vezeti az Atlas projektet?" />
          <button onClick={ask} disabled={busy || !ready || question.trim().length < 3}>Ask</button>
          {activity === "ask" && <button className="stop" onClick={() => controller.current?.abort()}>Stop</button>}
          {chatStatus && <p className="muted" role="status">{chatStatus}</p>}
          {result && <div className="answer"><h2>Answer</h2>
            {route && <p className="muted">{route}</p>}
            <p>{result.answer}</p>
            {result.global_retrieval && <p className="muted">{globalSummary(result.global_retrieval)}</p>}
            <ModernSearchDetails result={result} />
            <UsedGraph subgraph={result.subgraph} retrieval={result.retrieval} expanded />
            <h2 className="section-title">Sources</h2>
            <SourceList sources={result.sources} />
          </div>}
        </section>
        <section className="panel">
          <h2>Documents</h2>
          {corpus && <p className="muted">{corpus.documents} built-in documents available.</p>}
          {vectorMode && corpus?.ready && <p className="muted">Ready to search.</p>}
          {graphMode && <>
            <p className="muted">{localReady ? "The knowledge graph is ready." : "This mode needs extracted documents."}</p>
            {!localReady && <button onClick={() => refreshStatus("local-graph")} disabled={busy}>Refresh graph status</button>}
          </>}
          {corpus && !corpus.seed_ready && <button onClick={indexCorpus} disabled={busy}>Prepare documents</button>}
          <h2 className="section-title">Upload a document</h2>
          <p className="muted">TXT, MD, PDF, DOCX, HTML or XLSX · Up to 10 MB</p>
          <label htmlFor="document" className="muted">Choose a document</label>
          <input id="document" type="file" accept=".txt,.md,.pdf,.docx,.html,.xlsx" disabled={busy}
            onChange={event => { setFile(event.target.files?.[0] ?? null); setUploadStatus(null); }} />
          <label className="extract-option"><input type="checkbox" checked={extractGraph} disabled={busy}
            onChange={event => setExtractGraph(event.target.checked)} /> Extract knowledge graph facts (uses API credits)</label>
          <button onClick={upload} disabled={busy || !file}>Upload</button>
          {uploadMessage && <p className={uploadStatus?.error ? "evaluation-error" : "muted"}
            role={uploadStatus?.error ? "alert" : "status"}>{uploadMessage}</p>}
          <h2 className="section-title">Community index</h2>
          {communityUpload && <>
            <label htmlFor="community-scope" className="muted">Community scope</label>
            <select id="community-scope" disabled={busy} value={showUploadIndex ? "upload" : "seed"} onChange={event => {
              const upload = event.target.value === "upload";
              setShowUploadIndex(upload);
              setCommunityMessage("");
              void refreshCommunities(upload ? communityUpload.document_id : undefined);
            }}>
              <option value="seed">Built-in documents</option>
              <option value="upload">{communityUpload.filename}</option>
            </select>
          </>}
          {communityIndex && <>
            <p className="muted">{communityIndex.stale ? "Reports need refreshing after a knowledge graph change."
              : communityIndex.ready ? "Ready for Global Graph RAG." : "Prepare community reports from the extracted knowledge graph."}</p>
            <button onClick={buildCommunities} disabled={busy}>
              {communityIndex.ready || communityIndex.stale ? "Refresh community reports" : "Build community reports"}
            </button>
            <p className="muted">Report generation uses API credits. Matching reports are reused.</p>
            <CommunityReports index={communityIndex} />
          </>}
          {communityIndex === null && <>
            <p className="muted">Community index status is unavailable.</p>
            <button onClick={() => refreshCommunities(communityDocument)} disabled={busy}>Check community index</button>
          </>}
          {communityMessage && <p className="muted" role="status">{communityMessage}</p>}
        </section>
      </div>
    </main>
  );
}

function CommunityReports({ index }: { index: CommunityIndex }) {
  if (!index.reports.length) return null;
  return <details className="community-reports">
    <summary>{index.communities} communities · {index.reports.length} reports</summary>
    <p className="muted">{index.isolated} isolated entities</p>
    <ul>{index.levels.map(level => <li key={level.level}>
      Level {level.level} · {level.communities} communities · {level.reports} reports · {level.min_size}–{level.max_size} members
    </li>)}</ul>
    {index.reports.map(report => <details key={report.id}>
      <summary>Level {report.level} · {report.title}</summary>
      <p>{report.summary}</p>
      {report.sources.length > 0 && <ul className="muted">{report.sources.map(source => <li key={source}>{source}</li>)}</ul>}
    </details>)}
  </details>;
}
