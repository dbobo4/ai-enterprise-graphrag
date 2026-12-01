import type { GraphEvidence, GraphNode, Source } from "./chat-stream";
import { retrievalSummary } from "./evaluation-report";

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
