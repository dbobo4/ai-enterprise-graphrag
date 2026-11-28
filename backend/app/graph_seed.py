"""Reviewed HelioWorks facts. Sync: docker compose exec backend python -m app.graph_seed"""

from dataclasses import dataclass, field
from typing import NamedTuple

from langchain_core.documents import Document
from neo4j import ManagedTransaction, Session

from app.rag import seed_chunks

DATASET = "helioworks-seed-v1"
UPLOAD_DATASET = "uploads"
LABELS = {"Company", "Department", "Person", "Project", "Vendor", "Incident", "Policy"}
RELATION_TYPES = {
    "HAS_DEPARTMENT": ("Company", "Department"), "WORKS_IN": ("Person", "Department"),
    "LEADS": ("Person", "Project"), "SUPPLIES": ("Vendor", "Project"), "AFFECTS": ("Incident", "Project"),
    "APPROVES": ("Department", "Policy"), "OWNS_CONTRACT": ("Department", "Vendor"),
}

class Evidence(NamedTuple):
    source: str
    quote: str
    chunk_id: str


@dataclass
class Node:
    label: str
    attributes: dict[str, str | int]
    evidence: list[Evidence] = field(default_factory=list)

    def properties(self, identity: str, dataset: str) -> dict[str, str | int | list[str]]:
        return {**self.attributes, "id": identity, "dataset": dataset, **proof_properties(self.evidence)}


# Keys are the identities used by MERGE. Structural links need no properties.
Nodes = dict[str, Node]
Link = tuple[str, str, str]
Edges = dict[Link, list[Evidence]]


# id, label, source, properties. Quotes identify actual supporting chunks, not whole documents.
NODES: list[tuple[str, str, str, dict[str, str | int]]] = [
    ("company:helioworks", "Company", "company.md", {"name": "HelioWorks Kft.", "quote": "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."}),
    ("department:it", "Department", "company.md", {"name": "IT", "quote": "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."}),
    ("department:hr", "Department", "company.md", {"name": "HR", "quote": "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."}),
    ("department:procurement", "Department", "company.md", {"name": "Procurement", "quote": "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."}),
    ("department:finance", "Department", "company.md", {"name": "Finance", "quote": "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."}),
    ("department:operations", "Department", "company.md", {"name": "Operations", "quote": "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."}),
    ("person:nora-varga", "Person", "people/roles.md", {"name": "Nóra Varga", "role": "systems engineering lead", "quote": "Nóra Varga works in IT as a systems engineering lead."}),
    ("person:tamas-fekete", "Person", "people/roles.md", {"name": "Tamás Fekete", "role": "onboarding process owner", "quote": "Tamás Fekete works in HR as an onboarding process owner."}),
    ("person:reka-kiss", "Person", "people/roles.md", {"name": "Réka Kiss", "role": "supplier coordination lead", "quote": "Réka Kiss works in Procurement as a supplier coordination lead."}),
    ("person:bence-molnar", "Person", "people/roles.md", {"name": "Bence Molnár", "role": "cost reporting owner", "quote": "Bence Molnár works in Finance as a cost reporting owner."}),
    ("person:nora-varadi", "Person", "people/roles.md", {"name": "Nóra Váradi", "role": "records migration owner", "quote": "Nóra Váradi works in Operations as a records migration owner."}),
    ("person:peter-varga", "Person", "people/roles.md", {"name": "Péter Varga", "role": "financial controls analyst", "quote": "Péter Varga works in Finance as a financial controls analyst."}),
    ("person:miklos-fekete", "Person", "people/roles.md", {"name": "Miklós Fekete", "role": "warehouse process owner", "quote": "Miklós Fekete works in Operations as a warehouse process owner."}),
    ("project:atlas", "Project", "projects/atlas.md", {"name": "Project Atlas", "purpose": "internal support ticketing platform", "go_live": "2026-11-15", "quote": "Nóra Varga leads Project Atlas, the internal support ticketing platform, with a target go-live of 2026-11-15."}),
    ("project:beacon", "Project", "projects/beacon.md", {"name": "Project Beacon", "purpose": "office network renewal", "go_live": "2027-01-20", "quote": "Réka Kiss leads Project Beacon, the office network renewal, with a target go-live of 2027-01-20."}),
    ("project:bridge", "Project", "projects/bridge.md", {"name": "Project Bridge", "purpose": "employee onboarding service", "go_live": "2026-12-01", "quote": "Tamás Fekete leads Project Bridge, the employee onboarding service, with a target go-live of 2026-12-01."}),
    ("project:atlas-archive", "Project", "projects/atlas-archive.md", {"name": "Project Atlas Archive", "purpose": "records migration programme", "go_live": "2027-02-12", "quote": "Nóra Váradi leads Project Atlas Archive, the records migration programme, with a target go-live of 2027-02-12."}),
    ("project:bridge-north", "Project", "projects/bridge-north.md", {"name": "Project Bridge North", "purpose": "warehouse onboarding programme", "go_live": "2027-01-11", "quote": "Miklós Fekete leads Project Bridge North, the warehouse onboarding programme, with a target go-live of 2027-01-11."}),
    ("project:beacon-lab", "Project", "projects/beacon-lab.md", {"name": "Project Beacon Lab", "purpose": "finance network sandbox", "go_live": "2026-12-15", "quote": "Péter Varga leads Project Beacon Lab, the finance network sandbox, with a target go-live of 2026-12-15."}),
    ("vendor:novacloud", "Vendor", "vendors/novacloud.md", {"name": "NovaCloud Ltd.", "service": "managed API gateway hosting", "renewal_date": "2027-03-01", "quote": "NovaCloud Ltd. supplies managed API gateway hosting for Project Atlas. The agreement renews on 2027-03-01 and Procurement owns the contract."}),
    ("vendor:greenwire", "Vendor", "vendors/greenwire.md", {"name": "GreenWire Zrt.", "service": "network switches and equipment maintenance", "renewal_date": "2027-06-30", "quote": "GreenWire Zrt. supplies network switches and equipment maintenance for Project Beacon and Project Bridge North. The framework renews on 2027-06-30."}),
    ("vendor:clearid", "Vendor", "vendors/clearid.md", {"name": "ClearID Kft.", "service": "identity and document verification", "expiry_date": "2027-01-31", "quote": "ClearID Kft. provides identity and document verification for Project Bridge. The agreement expires on 2027-01-31."}),
    ("vendor:dataloom", "Vendor", "vendors/dataloom.md", {"name": "DataLoom Zrt.", "service": "managed archive storage", "renewal_date": "2027-04-30", "quote": "DataLoom Zrt. supplies managed archive storage for Project Atlas Archive. The agreement renews on 2027-04-30."}),
    ("vendor:safedesk", "Vendor", "vendors/safedesk.md", {"name": "SafeDesk Kft.", "service": "alert monitoring", "renewal_date": "2027-05-31", "quote": "SafeDesk Kft. supplies alert monitoring for Project Atlas and Project Beacon Lab. The agreement renews on 2027-05-31."}),
    ("vendor:clearid-audit", "Vendor", "vendors/clearid-audit.md", {"name": "ClearID Audit Kft.", "service": "terminal access audits", "expiry_date": "2027-02-28", "quote": "ClearID Audit Kft. supplies terminal access audits for Project Bridge North. The agreement expires on 2027-02-28."}),
    ("incident:atlas", "Incident", "incidents/atlas.md", {"name": "September 2026 API outage", "date": "2026-09-18", "duration_minutes": 42, "root_cause": "incorrect gateway routing rule introduced during deployment", "status": "closed", "quote": "On 2026-09-18, Project Atlas suffered an API outage lasting 42 minutes. The root cause was an incorrect gateway routing rule introduced during deployment. The incident is closed."}),
    ("incident:beacon", "Incident", "incidents/beacon.md", {"name": "August 2026 switch interruption", "date": "2026-08-25", "root_cause": "faulty firmware on a replacement network switch", "status": "closed", "quote": "On 2026-08-25, Project Beacon recorded intermittent office network disconnections. The root cause was faulty firmware on a replacement network switch. The incident is closed."}),
    ("incident:bridge", "Incident", "incidents/bridge.md", {"name": "October 2026 onboarding delays", "date": "2026-10-09", "affected_applications": 18, "root_cause": "repeated timeouts in the external identity verification service", "status": "closed", "quote": "On 2026-10-09, Project Bridge experienced onboarding delays affecting 18 applications. The root cause was repeated timeouts in the external identity verification service. The incident is closed."}),
    ("incident:atlas-archive", "Incident", "incidents/atlas-archive.md", {"name": "October 2026 manifest rejection", "date": "2026-10-27", "root_cause": "incompatible date format in the batch manifest", "status": "closed", "quote": "On 2026-10-27, Project Atlas Archive rejected a pilot document batch. The root cause was an incompatible date format in the batch manifest. The incident is closed."}),
    ("incident:bridge-north", "Incident", "incidents/bridge-north.md", {"name": "September 2026 training print queue", "date": "2026-09-30", "root_cause": "exhausted local print queue quota", "status": "closed", "quote": "On 2026-09-30, Project Bridge North could not print its training handover packs. The root cause was an exhausted local print queue quota. The incident is closed."}),
    ("incident:beacon-lab", "Incident", "incidents/beacon-lab.md", {"name": "October 2026 sandbox alert loop", "date": "2026-10-16", "root_cause": "duplicate alert subscription left enabled after a training exercise", "status": "closed", "quote": "On 2026-10-16, Project Beacon Lab generated repeated sandbox alerts. The root cause was a duplicate alert subscription left enabled after a training exercise. The incident is closed."}),
    ("policy:access", "Policy", "policies/access.md", {"name": "Temporary accounts", "max_initial_days": 30, "renewal_notice_days": 5, "quote": "IT approves the Temporary accounts policy. Temporary third-party accounts have a maximum initial validity of 30 days. Renewal requests must arrive 5 days before expiry."}),
    ("policy:data", "Policy", "policies/data.md", {"name": "Data retention", "confidential_retention_months": 24, "training_retention_months": 12, "quote": "Finance approves the Data retention policy. Confidential project files are retained for 24 months after project closure. Public training materials are kept for 12 months after withdrawal."}),
    ("policy:vendors", "Policy", "policies/vendors.md", {"name": "Supplier management", "risk_review": "once per year", "performance_review": "quarterly", "quote": "Procurement approves the Supplier management policy. Supplier risk is reviewed once per year and service performance is reviewed quarterly."}),
    ("person:nora-varga", "Person", "emails/atlas-window.md", {"name": "Nóra Varga", "role": "systems engineering lead", "quote": "From: Nóra Varga, IT."}),
]

# start, relationship, end, source, exact quote
RELATIONSHIPS: list[tuple[str, str, str, str, str]] = [
    ("company:helioworks", "HAS_DEPARTMENT", "department:it", "company.md", "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."),
    ("company:helioworks", "HAS_DEPARTMENT", "department:hr", "company.md", "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."),
    ("company:helioworks", "HAS_DEPARTMENT", "department:procurement", "company.md", "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."),
    ("company:helioworks", "HAS_DEPARTMENT", "department:finance", "company.md", "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."),
    ("company:helioworks", "HAS_DEPARTMENT", "department:operations", "company.md", "HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations."),
    ("person:nora-varga", "WORKS_IN", "department:it", "people/roles.md", "Nóra Varga works in IT as a systems engineering lead."),
    ("person:tamas-fekete", "WORKS_IN", "department:hr", "people/roles.md", "Tamás Fekete works in HR as an onboarding process owner."),
    ("person:reka-kiss", "WORKS_IN", "department:procurement", "people/roles.md", "Réka Kiss works in Procurement as a supplier coordination lead."),
    ("person:bence-molnar", "WORKS_IN", "department:finance", "people/roles.md", "Bence Molnár works in Finance as a cost reporting owner."),
    ("person:nora-varadi", "WORKS_IN", "department:operations", "people/roles.md", "Nóra Váradi works in Operations as a records migration owner."),
    ("person:peter-varga", "WORKS_IN", "department:finance", "people/roles.md", "Péter Varga works in Finance as a financial controls analyst."),
    ("person:miklos-fekete", "WORKS_IN", "department:operations", "people/roles.md", "Miklós Fekete works in Operations as a warehouse process owner."),
    ("person:nora-varga", "LEADS", "project:atlas", "projects/atlas.md", "Nóra Varga leads Project Atlas, the internal support ticketing platform, with a target go-live of 2026-11-15."),
    ("person:reka-kiss", "LEADS", "project:beacon", "projects/beacon.md", "Réka Kiss leads Project Beacon, the office network renewal, with a target go-live of 2027-01-20."),
    ("person:tamas-fekete", "LEADS", "project:bridge", "projects/bridge.md", "Tamás Fekete leads Project Bridge, the employee onboarding service, with a target go-live of 2026-12-01."),
    ("person:nora-varadi", "LEADS", "project:atlas-archive", "projects/atlas-archive.md", "Nóra Váradi leads Project Atlas Archive, the records migration programme, with a target go-live of 2027-02-12."),
    ("person:peter-varga", "LEADS", "project:beacon-lab", "projects/beacon-lab.md", "Péter Varga leads Project Beacon Lab, the finance network sandbox, with a target go-live of 2026-12-15."),
    ("person:miklos-fekete", "LEADS", "project:bridge-north", "projects/bridge-north.md", "Miklós Fekete leads Project Bridge North, the warehouse onboarding programme, with a target go-live of 2027-01-11."),
    ("vendor:novacloud", "SUPPLIES", "project:atlas", "vendors/novacloud.md", "NovaCloud Ltd. supplies managed API gateway hosting for Project Atlas."),
    ("vendor:greenwire", "SUPPLIES", "project:beacon", "vendors/greenwire.md", "GreenWire Zrt. supplies network switches and equipment maintenance for Project Beacon and Project Bridge North."),
    ("vendor:greenwire", "SUPPLIES", "project:bridge-north", "vendors/greenwire.md", "GreenWire Zrt. supplies network switches and equipment maintenance for Project Beacon and Project Bridge North."),
    ("vendor:clearid", "SUPPLIES", "project:bridge", "vendors/clearid.md", "ClearID Kft. provides identity and document verification for Project Bridge."),
    ("vendor:dataloom", "SUPPLIES", "project:atlas-archive", "vendors/dataloom.md", "DataLoom Zrt. supplies managed archive storage for Project Atlas Archive."),
    ("vendor:safedesk", "SUPPLIES", "project:atlas", "vendors/safedesk.md", "SafeDesk Kft. supplies alert monitoring for Project Atlas and Project Beacon Lab."),
    ("vendor:safedesk", "SUPPLIES", "project:beacon-lab", "vendors/safedesk.md", "SafeDesk Kft. supplies alert monitoring for Project Atlas and Project Beacon Lab."),
    ("vendor:clearid-audit", "SUPPLIES", "project:bridge-north", "vendors/clearid-audit.md", "ClearID Audit Kft. supplies terminal access audits for Project Bridge North."),
    ("incident:atlas", "AFFECTS", "project:atlas", "incidents/atlas.md", "On 2026-09-18, Project Atlas suffered an API outage lasting 42 minutes."),
    ("incident:beacon", "AFFECTS", "project:beacon", "incidents/beacon.md", "On 2026-08-25, Project Beacon recorded intermittent office network disconnections."),
    ("incident:bridge", "AFFECTS", "project:bridge", "incidents/bridge.md", "On 2026-10-09, Project Bridge experienced onboarding delays affecting 18 applications."),
    ("incident:atlas-archive", "AFFECTS", "project:atlas-archive", "incidents/atlas-archive.md", "On 2026-10-27, Project Atlas Archive rejected a pilot document batch."),
    ("incident:bridge-north", "AFFECTS", "project:bridge-north", "incidents/bridge-north.md", "On 2026-09-30, Project Bridge North could not print its training handover packs."),
    ("incident:beacon-lab", "AFFECTS", "project:beacon-lab", "incidents/beacon-lab.md", "On 2026-10-16, Project Beacon Lab generated repeated sandbox alerts."),
    ("department:it", "APPROVES", "policy:access", "policies/access.md", "IT approves the Temporary accounts policy."),
    ("department:finance", "APPROVES", "policy:data", "policies/data.md", "Finance approves the Data retention policy."),
    ("department:procurement", "APPROVES", "policy:vendors", "policies/vendors.md", "Procurement approves the Supplier management policy."),
    ("department:procurement", "OWNS_CONTRACT", "vendor:novacloud", "vendors/novacloud.md", "NovaCloud Ltd. supplies managed API gateway hosting for Project Atlas. The agreement renews on 2027-03-01 and Procurement owns the contract."),
    ("person:nora-varga", "WORKS_IN", "department:it", "emails/atlas-window.md", "From: Nóra Varga, IT."),
]


def document_graph(documents: list[Document], chunk_ids: list[str], dataset: str = DATASET) -> tuple[Nodes, Edges]:
    nodes: Nodes = {}
    edges: Edges = {}
    sequences: dict[str, list[tuple[int, str]]] = {}
    for document, chunk_id in zip(documents, chunk_ids, strict=True):
        metadata = document.metadata
        source, index = metadata["source"], metadata["chunk"]
        doc_id = "document:" + (f'upload:{metadata["document_id"]}' if dataset == UPLOAD_DATASET else source)
        if doc_id not in nodes:
            attributes = {"source": source, "document_id": metadata["document_id"]}
            for key in ("filename", "title", "total_pages", "author", "subject", "creator", "producer",
                        "creationdate", "moddate", "keywords", "format", "trapped"):
                if isinstance(metadata.get(key), (str, int)):
                    attributes[key] = metadata[key]
            nodes[doc_id] = Node("Document", attributes)
        if not chunk_id or ":" in chunk_id or chunk_id in nodes or not isinstance(index, int) or index < 0 or not document.page_content.strip():
            raise ValueError("Invalid or duplicate chunk.")
        attributes = {"chunk": index, "text": document.page_content}
        for key in ("page", "page_label", "section", "sheet"):
            if isinstance(metadata.get(key), (str, int)):
                attributes[key] = metadata[key]
        nodes[chunk_id] = Node("Chunk", attributes)
        edges[doc_id, "CONTAINS", chunk_id] = []
        sequences.setdefault(doc_id, []).append((index, chunk_id))
    for chunks in sequences.values():
        previous = None
        for position, (index, chunk_id) in enumerate(sorted(chunks)):
            if index != position:
                raise ValueError("Chunk numbers must start at zero and be consecutive.")
            if previous is not None:
                edges[previous, "NEXT_CHUNK", chunk_id] = []
            previous = chunk_id
    return nodes, edges


def add_evidence(evidence: list[Evidence], source: str, quote: str, chunks: dict[str, list[tuple[str, str]]]) -> None:
    found = False
    for text, chunk_id in chunks.get(source, []):
        if quote.strip() and quote in text:
            found = True
            item = Evidence(source, quote, chunk_id)
            if item not in evidence:
                evidence.append(item)
    if not found:
        raise ValueError(f"No exact supporting chunk in {source}: {quote}")


def seed_graph() -> tuple[Nodes, Edges]:
    documents, ids = seed_chunks()
    nodes, edges = document_graph(documents, ids)
    chunks: dict[str, list[tuple[str, str]]] = {}
    for doc, chunk_id in zip(documents, ids):
        chunks.setdefault(doc.metadata["source"], []).append((doc.page_content, chunk_id))

    for identity, label, source, declared in NODES:
        if label not in LABELS or not identity.startswith(label.lower() + ":"):
            raise ValueError(f"Invalid label or ID for {identity}.")
        node = nodes.setdefault(identity, Node(label, {}))
        for key, value in declared.items():
            if key in ("description", "quote"):
                continue
            if key in node.attributes and node.attributes[key] != value:
                raise ValueError(f"Conflicting {key} for {identity}.")
            node.attributes[key] = value
        name = declared["name"]
        detail = declared.get("purpose") or declared.get("role") or declared.get("service") or declared.get("root_cause")
        description = str(declared.get("description", f"{name}: {detail}" if detail else f"{name} ({label.lower()})"))
        existing = str(node.attributes.get("description", ""))
        if description != existing and description not in existing.split("; "):
            node.attributes["description"] = f"{existing}; {description}" if existing else description
        add_evidence(node.evidence, source, str(declared["quote"]), chunks)
        edges[identity, "SUPPORTED_BY", "document:" + source] = []

    for start, kind, end, source, quote in RELATIONSHIPS:
        if start not in nodes or end not in nodes or RELATION_TYPES.get(kind) != (nodes[start].label, nodes[end].label):
            raise ValueError(f"Invalid business relationship: {start} {kind} {end}.")
        add_evidence(edges.setdefault((start, kind, end), []), source, quote, chunks)
    return nodes, edges


def proof_properties(evidence: list[Evidence]) -> dict[str, list[str]]:
    # Neo4j can store lists of strings as properties, but not lists of records.
    if not evidence:
        return {}
    return {"evidence_sources": [item.source for item in evidence], "quotes": [item.quote for item in evidence],
            "chunk_ids": [item.chunk_id for item in evidence]}


def write_graph(tx: ManagedTransaction, nodes: Nodes, edges: Edges, dataset: str) -> int:
    node_batches: dict[str, list[dict]] = {}
    link_batches: dict[tuple[str, str, str], list[dict]] = {}
    for identity, node in nodes.items():
        if node.label not in LABELS and node.label not in ("Document", "Chunk"):
            raise ValueError(f"Unknown node label: {node.label}.")
        node_batches.setdefault(node.label, []).append(node.properties(identity, dataset))
    for (start, kind, end), evidence in edges.items():
        endpoints = nodes[start].label, nodes[end].label
        if kind == "SUPPORTED_BY":
            valid = endpoints[0] in LABELS and endpoints[1] == "Document"
        elif kind == "CONTAINS":
            valid = endpoints == ("Document", "Chunk")
        elif kind == "NEXT_CHUNK":
            valid = endpoints == ("Chunk", "Chunk")
        else:
            valid = endpoints == RELATION_TYPES.get(kind) and bool(evidence)
        if not valid:
            raise ValueError(f"Invalid relationship: {start} {kind} {end}.")
        row = {"start": start, "end": end, "proof": proof_properties(evidence)}
        link_batches.setdefault((endpoints[0], kind, endpoints[1]), []).append(row)

    created = 0
    # document_graph inserts the owner first. Its write lock serializes uploads of the same file.
    for label, rows in node_batches.items():
        query = f"UNWIND $rows AS row MERGE (n:{label} {{id: row.id, dataset: $dataset}}) SET n = row"
        created += tx.run(query, rows=rows, dataset=dataset).consume().counters.nodes_created
    for (start_label, kind, end_label), rows in link_batches.items():
        query = (f"UNWIND $rows AS row MATCH (a:{start_label} {{id: row.start, dataset: $dataset}}), "
                 f"(b:{end_label} {{id: row.end, dataset: $dataset}}) "
                 f"MERGE (a)-[r:{kind} {{dataset: $dataset}}]->(b) SET r = row.proof SET r.dataset = $dataset")
        created += tx.run(query, rows=rows, dataset=dataset).consume().counters.relationships_created
    return created


def write_seed(tx: ManagedTransaction, nodes: Nodes, edges: Edges) -> None:
    write_graph(tx, nodes, edges, DATASET)
    tx.run("MATCH (a)-[r {dataset: $dataset}]->(b) WHERE NOT [a.id, type(r), b.id] IN $links DELETE r",
           dataset=DATASET, links=list(edges)).consume()
    tx.run("MATCH (n {dataset: $dataset}) WHERE n.id IS NULL OR NOT n.id IN $ids DETACH DELETE n", dataset=DATASET, ids=list(nodes)).consume()
    # Existing seed nodes already have their concrete label. Keep their identity and connections.
    tx.run("MATCH (n:Entity {dataset: $dataset}) REMOVE n:Entity", dataset=DATASET).consume()


def ensure_constraints(session: Session, dataset: str) -> None:
    labels = ["Document", "Chunk"]
    if dataset == DATASET:
        labels.extend(sorted(LABELS))
    for label in labels:
        session.run(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE").consume()


def write_upload(tx: ManagedTransaction, nodes: Nodes, edges: Edges, doc_id: str, ids: list[str]) -> bool:
    created = write_graph(tx, nodes, edges, UPLOAD_DATASET)
    obsolete = tx.run(
        "MATCH (d:Document {id: $id, dataset: $dataset})-[:CONTAINS]->(c:Chunk {dataset: $dataset}) "
        "WHERE NOT c.id IN $ids DETACH DELETE c",
        id=doc_id, dataset=UPLOAD_DATASET, ids=ids,
    ).consume().counters.nodes_deleted
    return bool(created or obsolete)


def sync_upload(documents: list[Document], ids: list[str]) -> bool:
    from app.graph import graph_driver, graph_session

    nodes, edges = document_graph(documents, ids, UPLOAD_DATASET)
    doc_ids = [key for key, node in nodes.items() if node.label == "Document"]
    if len(doc_ids) != 1:
        raise ValueError("An upload must contain chunks from one document.")
    with graph_driver() as driver, graph_session(driver) as session:
        ensure_constraints(session, UPLOAD_DATASET)
        return session.execute_write(write_upload, nodes, edges, doc_ids[0], ids)


def sync_seed() -> dict[str, int]:
    from app.graph import graph_driver, graph_session

    nodes, edges = seed_graph()
    with graph_driver() as driver, graph_session(driver) as session:
        ensure_constraints(session, DATASET)
        session.execute_write(write_seed, nodes, edges)
    counts = {"entities": 0, "documents": 0, "chunks": 0, "relationships": len(edges)}
    for node in nodes.values():
        key = {"Document": "documents", "Chunk": "chunks"}.get(node.label, "entities")
        counts[key] += 1
    return counts


if __name__ == "__main__":
    try:
        counts = sync_seed()
    except Exception:
        raise SystemExit("Graph sync failed. Check Neo4j availability, seed evidence and configuration.") from None
    print(f'Graph synced: {counts["entities"]} entities, {counts["documents"]} documents, {counts["chunks"]} chunks, {counts["relationships"]} relationships.')
