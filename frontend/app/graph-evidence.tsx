import type { GraphEvidence, GraphNode, SearchDetails, Source } from "./chat-stream";
import { evaluationNames, retrievalSummary, type EvaluationMode } from "./evaluation-report";

export function SourceList({ sources }: { sources: Source[] }) {
  return <ul>{sources.map(source => <li key={source.reference}>
    <strong>{source.reference}</strong><p className="muted">{source.snippet}</p>
  </li>)}</ul>;
}

function Node({ node }: { node: GraphNode }) {
  return <span className="evidence-node"><strong>{node.name}</strong><small>{node.label}</small></span>;
}

export function UsedGraph({ subgraph, retrieval, expanded = false }: GraphEvidence & { expanded?: boolean }) {
  if (!subgraph?.nodes.length && !retrieval) return null;
  const nodes = new Map(subgraph?.nodes.map(node => [node.id, node]));
  const connected = new Set<string>();
  const links = [];
  for (const edge of subgraph?.edges ?? []) {
    const start = nodes.get(edge.start), end = nodes.get(edge.end);
    if (!start || !end) continue;
    connected.add(start.id);
    connected.add(end.id);
    links.push(<li className="evidence-link" key={JSON.stringify([start.id, edge.kind, end.id])}>
      <Node node={start} />
      <span className="evidence-relation">{edge.kind.replaceAll("_", " ")} <span aria-hidden="true">→</span></span>
      <Node node={end} />
    </li>);
  }
  const standalone = subgraph?.nodes.filter(node => !connected.has(node.id)) ?? [];
  return <details className="used-graph" open={expanded}>
    <summary>Subgraph sent to the model</summary>
    {retrieval && <p className="muted">{retrievalSummary(retrieval)}</p>}
    {links.length > 0 && <ul aria-label="Directed relationships">{links}</ul>}
    {standalone.length > 0 && <ul className="evidence-standalone" aria-label="Entities shown without relationships">
      {standalone.map(node => <li key={node.id}><Node node={node} /></li>)}
    </ul>}
    {nodes.size === 0 && <p className="muted">No graph evidence was included.</p>}
  </details>;
}

export function ModernSearchDetails({ result }: { result: SearchDetails }) {
  const drift = result.drift_retrieval;
  const ppr = result.ppr_retrieval;
  return <>
    {drift && <details className="evaluation-subsection">
      <summary>DRIFT exploration</summary>
      <p className="muted">Exploration {drift.exploration === false ? "off" : "on"} · {drift.context_tokens} final context tokens
        {drift.exploration !== false && <> · {drift.reports_selected} reports admitted to the primer</>}</p>
      <p className="muted">Application calls · Selector {drift.selection_calls} · Primer {drift.primer_calls} ·
        Refinement {drift.refinement_calls} · Final {drift.final_calls}</p>
      <ol>{drift.steps.map(step => <li key={step.question}>
        {step.question}
        {step.vector_fallback && <p className="muted">Standard evidence search</p>}
        {step.quote && <blockquote>{step.quote}<br /><cite>{step.reference}</cite></blockquote>}
      </li>)}</ol>
      <p className="muted">Stopped · {drift.stop_reason}</p>
    </details>}
    {ppr && <p className="muted">Personalized PageRank · Damping {ppr.damping} · {ppr.ranked_entities} ranked entities ·
      Projection {(ppr.projection_seconds * 1000).toFixed(1)} ms · Ranking {(ppr.pagerank_seconds * 1000).toFixed(1)} ms</p>}
    {result.hybrid_modes && <p className="muted">
      Retrieval branches · {result.hybrid_modes.map(mode => evaluationNames[mode as EvaluationMode] ?? mode).join(" and ")}
    </p>}
  </>;
}
