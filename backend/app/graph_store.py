"""Neo4j storage for source documents and extracted business facts."""

from dataclasses import dataclass, field
from typing import NamedTuple, TYPE_CHECKING

from langchain_core.documents import Document
from neo4j import Driver, GraphDatabase, ManagedTransaction, READ_ACCESS, Record, Session

from app.config import EMBEDDING_SIZE, get_settings
from app.contracts import Source

if TYPE_CHECKING:
    from app.communities import Community, CommunityReport as DraftReport
    from app.contracts import CommunityReport


SEED_DATASET = "helioworks-seed-v1"
UPLOAD_DATASET = "uploads"
EXTRACTED_SEED = "extracted-seed"
EXTRACTED_UPLOADS = "extracted-uploads"
DOCUMENT_DATASETS = {EXTRACTED_SEED: SEED_DATASET, EXTRACTED_UPLOADS: UPLOAD_DATASET}
VECTOR_FIELDS = {EXTRACTED_SEED: "seed_embedding", EXTRACTED_UPLOADS: "upload_embedding"}
INDEXES = {dataset: f"local_entity_{field}" for dataset, field in VECTOR_FIELDS.items()}


class ReportSource(Source):
    text: str


class Evidence(NamedTuple):
    source: str
    quote: str
    chunk_id: str


@dataclass
class EntityNode:
    label: str
    name: str
    descriptions: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    embedding: list[float] | None = None

    def add_observation(self, description: str, evidence: Evidence) -> None:
        description = description.strip()
        if description not in self.descriptions:
            self.descriptions.append(description)
        if evidence not in self.evidence:
            self.evidence.append(evidence)

    @property
    def description(self) -> str:
        return "\n".join(self.descriptions)


EntityNodes = dict[str, EntityNode]
Link = tuple[str, str, str]
Edges = dict[Link, list[Evidence]]


def graph_driver() -> Driver:
    settings = get_settings()
    return GraphDatabase.driver(
        settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password.get_secret_value()),
        connection_timeout=5, max_transaction_retry_time=0,
    )


def graph_session(driver: Driver, read: bool = False) -> Session:
    database = get_settings().neo4j_database
    if read:
        return driver.session(database=database, default_access_mode=READ_ACCESS)
    return driver.session(database=database)


def document_rows(documents: list[Document], upload: bool = False) -> list[dict]:
    """Group chunks under their owner and verify every ordinal occurs exactly once."""
    owners = {}
    chunk_ids = set()
    for document in documents:
        chunk_id = document.id
        metadata = document.metadata
        source, index = metadata["source"], metadata["chunk"]
        if not chunk_id or ":" in chunk_id or chunk_id in chunk_ids or not document.page_content.strip():
            raise ValueError("Invalid or duplicate chunk.")
        if type(index) is not int:
            raise ValueError("Invalid chunk number.")
        chunk_ids.add(chunk_id)
        doc_id = f'document:upload:{metadata["document_id"]}' if upload else f"document:{source}"
        if doc_id not in owners:
            owner = {"id": doc_id, "source": source, "document_id": metadata["document_id"]}
            for key in ("filename", "title", "total_pages", "author", "subject", "creator", "producer",
                        "creationdate", "moddate", "keywords", "format", "trapped"):
                if isinstance(metadata.get(key), (str, int)):
                    owner[key] = metadata[key]
            owners[doc_id] = {"properties": owner, "chunks": []}
        row = {"id": chunk_id, "chunk": index, "text": document.page_content}
        for key in ("page", "page_label", "section", "sheet", "reference"):
            if isinstance(metadata.get(key), (str, int)):
                row[key] = metadata[key]
        owners[doc_id]["chunks"].append(row)
    if upload and len(owners) != 1:
        raise ValueError("An upload must contain chunks from one document.")
    for owner in owners.values():
        chunks = owner["chunks"]
        chunks.sort(key=lambda chunk: chunk["chunk"])
        for index, chunk in enumerate(chunks):
            if chunk["chunk"] != index:
                raise ValueError("Chunk numbers must start at zero and be consecutive.")
    return list(owners.values())


def proof_properties(evidence: list[Evidence]) -> dict[str, list[str]]:
    # Neo4j properties can store lists of strings, not lists of records.
    if not evidence:
        return {}
    return {"evidence_sources": [item.source for item in evidence], "quotes": [item.quote for item in evidence],
            "chunk_ids": [item.chunk_id for item in evidence]}


def ensure_constraints(session: Session, extraction: bool = False) -> None:
    existing = {row["name"] for row in session.run("SHOW CONSTRAINTS YIELD name")}
    labels = ["Document", "Chunk"]
    if extraction:
        labels.append("Entity")
        labels.append("ExtractionRun")
    for label in labels:
        name = "extraction_run_id" if label == "ExtractionRun" else f"{label.lower()}_id"
        if name not in existing:
            session.run(f"CREATE CONSTRAINT {name} IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE").consume()


def ensure_vector_indexes(session: Session, dataset: str) -> list[str]:
    states = {row["name"]: row["state"] for row in session.run("SHOW VECTOR INDEXES YIELD name, state")}
    name = INDEXES[dataset]
    if name not in states:
        field = VECTOR_FIELDS[dataset]
        session.run(f"""
            CREATE VECTOR INDEX {name} IF NOT EXISTS FOR (n:Entity) ON (n.{field})
            OPTIONS {{indexConfig: {{`vector.dimensions`: {EMBEDDING_SIZE}, `vector.similarity_function`: 'cosine'}}}}
        """).consume()
    return [] if states.get(name) == "ONLINE" else [name]


def migrate_knowledge_graph() -> dict[str, int]:
    """Convert active legacy facts in one transaction, retaining IDs, proofs and memberships."""
    from app.extraction import LABELS, RELATION_TYPES

    def convert(tx: ManagedTransaction) -> dict[str, int]:
        params = {"datasets": list(VECTOR_FIELDS), "labels": sorted(LABELS), "kinds": sorted(RELATION_TYPES)}
        nodes = tx.run("""
            MATCH (n)
            WHERE n.dataset IN $datasets AND NOT n:Entity
            RETURN n.id AS id, [label IN labels(n) WHERE label IN $labels] AS types
        """, datasets=params["datasets"], labels=params["labels"]).data()
        for node in nodes:
            if not node["id"] or len(node["types"]) != 1:
                raise ValueError("An active legacy entity has no unambiguous ID or type.")
        expected = tx.run("""
            MATCH (a)-[r]->(b)
            WHERE r.dataset IN $datasets AND type(r) IN $kinds
            WITH a, b, r,
                 r.dataset = $seed OR (a.upload_document_id IS NOT NULL AND a.upload_document_id = b.upload_document_id) AS same_owner,
                 EXISTS { (a)-[:RELATES_TO {dataset:r.dataset, kind:type(r)}]->(b) } AS already_converted
            RETURN a.id AS start, b.id AS end, r.dataset AS scope, type(r) AS kind, count(*) AS copies,
                   collect(DISTINCT a.dataset) AS start_scopes, collect(DISTINCT b.dataset) AS end_scopes, same_owner, already_converted
        """, datasets=params["datasets"], kinds=params["kinds"], seed=EXTRACTED_SEED).data()
        for link in expected:
            if (link["copies"] != 1 or link["start_scopes"] != [link["scope"]]
                    or link["end_scopes"] != [link["scope"]] or not link["same_owner"] or link["already_converted"]):
                raise ValueError("A legacy relationship has duplicate or inconsistent ownership.")

        updated = tx.run("""
            MATCH (n)
            WHERE n.dataset IN $datasets AND NOT n:Entity
            WITH n, [label IN labels(n) WHERE label IN $labels] AS old_labels
            SET n:Entity, n.type = old_labels[0]
            REMOVE n:$(old_labels)
            RETURN count(n) AS total
        """, datasets=params["datasets"], labels=params["labels"]).single(strict=True)["total"]
        converted = tx.run("""
            MATCH (a:Entity)-[old]->(b:Entity)
            WHERE old.dataset IN $datasets AND type(old) IN $kinds
            CREATE (a)-[r:RELATES_TO]->(b)
            SET r = properties(old), r.kind = type(old)
            DELETE old
            RETURN count(r) AS total
        """, datasets=params["datasets"], kinds=params["kinds"]).single(strict=True)["total"]
        if updated != len(nodes) or converted != len(expected):
            raise ValueError("Legacy graph conversion did not account for every active fact.")
        return {"entities": updated, "relationships": converted}

    with graph_driver() as driver, graph_session(driver) as session:
        ensure_constraints(session, extraction=True)
        pending = []
        for dataset in VECTOR_FIELDS:
            pending.extend(ensure_vector_indexes(session, dataset))
        migrated = session.execute_write(convert)
        for name in pending:
            session.run("CALL db.awaitIndex($name, 60)", name=name).consume()
        for field in VECTOR_FIELDS.values():
            for label in sorted(LABELS):
                session.run(f"DROP INDEX local_{field}_{label.lower()} IF EXISTS").consume()
        return migrated


def write_documents(tx: ManagedTransaction, owners: list[dict], upload: bool = False) -> bool:
    if not owners:
        raise ValueError("Document synchronization requires at least one owner.")
    dataset = UPLOAD_DATASET if upload else SEED_DATASET
    previous = {}
    for owner in owners:
        last_id = None
        for chunk in owner["chunks"]:
            previous[chunk["id"]] = last_id
            last_id = chunk["id"]
    # Lock the document before changing its contents. Older uploads can share chunks.
    stored = tx.run("""
        UNWIND $owners AS owner
        MERGE (d:Document {id:owner.properties.id, dataset:$dataset})
        SET d = owner.properties, d.dataset = $dataset
        WITH d, owner
        UNWIND owner.chunks AS row
        MERGE (c:Chunk {id:row.id, dataset:$dataset})
        SET c = row, c.dataset = $dataset
        MERGE (d)-[r:CONTAINS {dataset:$dataset}]->(c)
        SET r = {dataset:$dataset}
        WITH d, c
        OPTIONAL MATCH (other:Document {dataset:$dataset})-[bad:CONTAINS {dataset:$dataset}]->(c)
        WHERE NOT $upload AND other <> d
        DELETE bad
    """, owners=owners, dataset=dataset, upload=upload).consume().counters
    ordered = tx.run("""
        UNWIND keys($previous) AS id
        MATCH (c:Chunk {id:id, dataset:$dataset})
        WITH c, $previous[id] AS previous_id
        OPTIONAL MATCH (other:Chunk {dataset:$dataset})-[old:NEXT_CHUNK {dataset:$dataset}]->(c)
        WHERE (previous_id IS NULL OR other.id <> previous_id) AND (NOT $upload OR other.id IN keys($previous))
        DELETE old
        WITH DISTINCT c, previous_id WHERE previous_id IS NOT NULL
        MATCH (p:Chunk {id:previous_id, dataset:$dataset})
        MERGE (p)-[r:NEXT_CHUNK {dataset:$dataset}]->(c)
        SET r = {dataset:$dataset}
    """, previous=previous, dataset=dataset, upload=upload).consume().counters
    if upload:
        owner = owners[0]
        removed = tx.run("""
            MATCH (:Document {id:$id, dataset:$dataset})-[r:CONTAINS]->(c:Chunk {dataset:$dataset})
            WHERE NOT c.id IN $ids
            DELETE r
            WITH DISTINCT c WHERE NOT EXISTS { (:Document)-[:CONTAINS]->(c) }
            DETACH DELETE c
        """, id=owner["properties"]["id"], dataset=dataset, ids=list(previous)).consume().counters
    else:
        retained = list(previous)
        retained.extend(owner["properties"]["id"] for owner in owners)
        removed = tx.run("""
            MATCH (n:Document|Chunk {dataset:$dataset})
            WHERE n.id IS NULL OR NOT n.id IN $ids
            DETACH DELETE n
        """, dataset=dataset, ids=retained).consume().counters
    return bool(stored.nodes_created or stored.relationships_created or stored.relationships_deleted
                or ordered.relationships_created or ordered.relationships_deleted
                or removed.nodes_deleted or removed.relationships_deleted)


def sync_upload(documents: list[Document]) -> bool:
    owners = document_rows(documents, upload=True)
    owner = owners[0]["properties"]

    def sync(tx: ManagedTransaction) -> bool:
        # A plain retry must preserve the evidence chunks of an already published upload.
        locked = tx.run("""
            MERGE (d:Document {id:$id, dataset:$dataset})
            SET d.document_id = $document_id
            RETURN EXISTS { (:ExtractionRun {id:$marker}) } AS extracted
        """, id=owner["id"], document_id=owner["document_id"], dataset=UPLOAD_DATASET,
                        marker=extraction_marker(owner["document_id"])).single(strict=True)
        if locked["extracted"]:
            return False
        return write_documents(tx, owners, upload=True)

    with graph_driver() as driver, graph_session(driver) as session:
        ensure_constraints(session)
        return session.execute_write(sync)


def write_knowledge_graph(tx: ManagedTransaction, nodes: EntityNodes, edges: Edges, document_id: str | None) -> None:
    dataset = extracted_dataset(document_id)
    rows = []
    for identity, node in nodes.items():
        if not node.label or node.embedding is None:
            raise ValueError(f"Missing entity type or embedding for {identity}.")
        rows.append({"id": identity, "type": node.label, "name": node.name, "description": node.description,
                     VECTOR_FIELDS[dataset]: node.embedding, **proof_properties(node.evidence)})
    stored = tx.run("""
        UNWIND $rows AS row
        MERGE (n:Entity {id:row.id, dataset:$dataset})
        ON CREATE SET n.upload_document_id = $owner
        WITH n, row
        WHERE ($owner IS NULL AND n.upload_document_id IS NULL) OR n.upload_document_id = $owner
        SET n = row, n.dataset = $dataset, n.upload_document_id = $owner
        RETURN count(n) AS total
    """, rows=rows, dataset=dataset, owner=document_id).single(strict=True)
    if stored["total"] != len(rows):
        raise ValueError("An entity ID already belongs to a different document.")

    links = []
    for (start, kind, end), evidence in edges.items():
        if not kind or not evidence or start not in nodes or end not in nodes:
            raise ValueError(f"Invalid relationship: {start} {kind} {end}.")
        links.append({"start": start, "end": end, "kind": kind, "proof": proof_properties(evidence)})
    tx.run("""
        UNWIND $links AS link
        MATCH (a:Entity {id:link.start, dataset:$dataset}), (b:Entity {id:link.end, dataset:$dataset})
        MERGE (a)-[r:RELATES_TO {dataset:$dataset, kind:link.kind}]->(b)
        SET r += link.proof
    """, links=links, dataset=dataset).consume()


def extracted_dataset(document_id: str | None) -> str:
    return EXTRACTED_SEED if document_id is None else EXTRACTED_UPLOADS


def extraction_marker(document_id: str | None) -> str:
    return EXTRACTED_SEED if document_id is None else f"{EXTRACTED_UPLOADS}:{document_id}"


def load_existing_embeddings(session: Session, nodes: EntityNodes, document_id: str | None) -> None:
    if not nodes:
        return
    dataset = extracted_dataset(document_id)
    rows = session.run(f"""
        MATCH (:ExtractionRun {{id:$marker, embedding_model:$model}})
        MATCH (n:Entity {{dataset:$dataset}})
        WHERE n.id IN $ids
        RETURN n.id AS id, n.name AS name, n.description AS description, n.{VECTOR_FIELDS[dataset]} AS vector
    """, marker=extraction_marker(document_id), model=get_settings().openai_embedding_model, dataset=dataset, ids=list(nodes))
    for row in rows:
        node = nodes[row["id"]]
        if row["vector"] and row["name"] == node.name and row["description"] == node.description:
            node.embedding = row["vector"]


def write_extracted(tx: ManagedTransaction, nodes: EntityNodes, edges: Edges, *, fingerprint: str, snapshot: str,
                    document_id: str | None, documents: list[dict]) -> bool:
    dataset = extracted_dataset(document_id)
    marker = tx.run("""
        MERGE (run:ExtractionRun {id:$id})
        WITH run, coalesce(run.snapshot <> $snapshot OR run.embedding_model <> $model, true) AS changed
        SET run.fingerprint = $fingerprint, run.embedding_model = $model, run.snapshot = $snapshot
        RETURN changed
    """, id=extraction_marker(document_id), fingerprint=fingerprint,
                    model=get_settings().openai_embedding_model, snapshot=snapshot).single(strict=True)
    write_documents(tx, documents, upload=document_id is not None)

    proof = set()
    for node in nodes.values():
        proof.update(node.evidence)
    for evidence in edges.values():
        proof.update(evidence)
    found = tx.run("""
        UNWIND $proofs AS p
        MATCH (d:Document {dataset:$dataset, source:p.source})-[:CONTAINS]->(c:Chunk {id:p.chunk_id, dataset:$dataset})
        WHERE p.quote <> '' AND c.text CONTAINS p.quote AND ($owner IS NULL OR d.document_id = $owner)
        RETURN count(DISTINCT p) AS total
    """, proofs=[item._asdict() for item in proof], dataset=DOCUMENT_DATASETS[dataset], owner=document_id).single(strict=True)
    if found["total"] != len(proof):
        raise ValueError("Automatic graph references a missing chunk or quote.")

    write_knowledge_graph(tx, nodes, edges, document_id)
    tx.run("""
        MATCH (a:Entity {dataset:$dataset})-[r:RELATES_TO {dataset:$dataset}]->(b:Entity {dataset:$dataset})
        WHERE ($owner IS NULL OR a.upload_document_id = $owner AND b.upload_document_id = $owner)
          AND NOT [a.id, r.kind, b.id] IN $links
        DELETE r
    """, dataset=dataset, owner=document_id, links=list(edges)).consume()
    tx.run(f"""
        MATCH (n:Entity {{dataset:$dataset}})
        WHERE ($owner IS NULL OR n.upload_document_id = $owner) AND NOT n.id IN $ids
        DETACH DELETE n
    """, dataset=dataset, owner=document_id, ids=list(nodes)).consume()
    return marker["changed"]


class CommunityIndexUnavailable(ValueError):
    """The requested graph or its current community reports are unavailable."""


def seed_fingerprint() -> str:
    from app.rag import chunk_fingerprint, seed_graph_chunks

    return chunk_fingerprint(seed_graph_chunks())


def _snapshot(session: Session, document_id: str | None) -> str | None:
    row = session.run("""
        MATCH (r:ExtractionRun {id:$scope})
        WHERE $fingerprint IS NULL OR r.fingerprint = $fingerprint
        RETURN r.snapshot AS snapshot
    """, scope=extraction_marker(document_id), fingerprint=seed_fingerprint() if document_id is None else None).single()
    return row["snapshot"] if row else None


def current_extraction_snapshot(document_id: str | None = None) -> str | None:
    with graph_driver() as driver, graph_session(driver, read=True) as session:
        return _snapshot(session, document_id)


def read_community_graph(document_id: str | None = None) -> tuple[str, EntityNodes, Edges, dict[str, ReportSource]]:
    dataset = extracted_dataset(document_id)
    with graph_driver() as driver, graph_session(driver, read=True) as session:
        snapshot = _snapshot(session, document_id)
        if not snapshot:
            raise CommunityIndexUnavailable("Publish the current knowledge graph before indexing communities.")
        scope = {"owner": document_id, "dataset": dataset}
        nodes: EntityNodes = {}
        for row in session.run(f"""
            MATCH (n:Entity {{dataset:$dataset}})
            WHERE $owner IS NULL OR n.upload_document_id = $owner
            RETURN n.id AS id, n.type AS label, n.name AS name, n.description AS description,
                   n.evidence_sources AS sources, n.quotes AS quotes, n.chunk_ids AS ids ORDER BY id
        """, **scope):
            evidence = stored_evidence(row)
            nodes[row["id"]] = EntityNode(row["label"], row["name"], [row["description"]], evidence)
        if not nodes:
            raise CommunityIndexUnavailable("The knowledge graph contains no business entities.")
        edges: Edges = {}
        for row in session.run(f"""
            MATCH (a:Entity {{dataset:$dataset}})-[r:RELATES_TO {{dataset:$dataset}}]->(b:Entity {{dataset:$dataset}})
            WHERE $owner IS NULL OR a.upload_document_id = $owner AND b.upload_document_id = $owner
            RETURN a.id AS start, r.kind AS kind, b.id AS end, r.evidence_sources AS sources,
                   r.quotes AS quotes, r.chunk_ids AS ids ORDER BY start, kind, end
        """, **scope):
            start, kind, end = row["start"], row["kind"], row["end"]
            proofs = edges.setdefault((start, kind, end), [])
            for proof in stored_evidence(row):
                if proof not in proofs:
                    proofs.append(proof)

        # Verify each quote against its own source. Read the text of each cited chunk once.
        groups = [node.evidence for node in nodes.values()] + list(edges.values())
        chunk_ids = set()
        for group in groups:
            chunk_ids.update(proof.chunk_id for proof in group)
        chunks = {}
        for row in session.run("""
            UNWIND $ids AS id
            MATCH (d:Document {dataset:$dataset})-[:CONTAINS]->(c:Chunk {dataset:$dataset, id:id})
            WHERE $owner IS NULL OR d.document_id = $owner
            RETURN DISTINCT id, elementId(d) AS owner, d.source AS source, c.chunk AS chunk, c.text AS text,
                   d.source + '#' + coalesce(last(split(c.reference, '#')), toString(c.chunk)) AS reference
        """, ids=list(chunk_ids), dataset=DOCUMENT_DATASETS[dataset], owner=document_id):
            if row["id"] in chunks:
                raise ValueError(f"Ambiguous community source chunk: {row['id']}.")
            chunks[row["id"]] = row
        sources = {}
        for group in groups:
            verified = []
            for proof in group:
                row = chunks.get(proof.chunk_id)
                if row and row["source"] == proof.source and proof.quote and proof.quote in row["text"]:
                    verified.append(proof)
                    if proof.chunk_id not in sources:
                        sources[proof.chunk_id] = {"source": proof.source, "chunk": row["chunk"],
                                                   "reference": row["reference"], "snippet": row["text"][:210], "text": row["text"]}
            group[:] = verified
        return snapshot, nodes, edges, sources


def stored_evidence(row: Record) -> list[Evidence]:
    sources = row["sources"] or []
    quotes = row["quotes"] or []
    ids = row["ids"] or []
    evidence = []
    for source, quote, chunk_id in zip(sources, quotes, ids, strict=True):
        evidence.append(Evidence(source, quote, chunk_id))
    return evidence


def publish_community_index(snapshot: str, config_key: str, communities: list["Community"],
                            reports: dict[str, "DraftReport"], *, proven_sources: dict[str, Source],
                            document_id: str | None = None) -> None:
    scope = extraction_marker(document_id)
    dataset = extracted_dataset(document_id)
    doc_dataset = DOCUMENT_DATASETS[dataset]
    fingerprint = seed_fingerprint() if document_id is None else None
    source_ids = {}
    for chunk_id, source in proven_sources.items():
        reference = source["reference"]
        if reference in source_ids:
            raise ValueError(f"Ambiguous community report source: {reference}.")
        source_ids[reference] = chunk_id
    requested_ids = set()
    rows = []
    for community in communities:
        report = reports[community.id]
        chunk_ids = [source_ids[reference] for reference in report.sources]
        requested_ids.update(chunk_ids)
        rows.append({"id": community.id, "level": community.level, "isolated": community.isolated,
                     "parent": community.parent, "members": list(community.members),
                     "title": report.title, "summary": report.summary,
                     "chunk_ids": chunk_ids})

    def publish(tx: ManagedTransaction) -> None:
        # Acquire the same Neo4j lock as extraction before checking its snapshot.
        current = tx.run("""
            MATCH (r:ExtractionRun {id:$scope})
            SET r.snapshot = r.snapshot
            RETURN r.snapshot AS snapshot, r.fingerprint AS fingerprint
        """, scope=scope).single()
        if not current or current["snapshot"] != snapshot or (fingerprint and current["fingerprint"] != fingerprint):
            raise CommunityIndexUnavailable("The knowledge graph changed during report generation. Run community indexing again.")
        for row in tx.run("""
            UNWIND $ids AS id
            OPTIONAL MATCH (d:Document {dataset:$dataset})-[:CONTAINS]->(c:Chunk {dataset:$dataset, id:id})
            WHERE $owner IS NULL OR d.document_id = $owner
            RETURN id, count(DISTINCT d) AS matches
        """, ids=list(requested_ids), dataset=doc_dataset, owner=document_id):
            if row["matches"] != 1:
                raise ValueError(f"Invalid community report source chunk: {row['id']}.")
        tx.run("MATCH (c:Community {scope:$scope}) DETACH DELETE c", scope=scope).consume()
        tx.run("""
            MERGE (index:CommunityIndex {scope:$scope})
            SET index.snapshot = $snapshot, index.configuration = $config
            WITH index
            UNWIND $rows AS row
            CREATE (c:Community {id:row.id, scope:$scope, level:row.level, isolated:row.isolated,
                                 title:row.title, summary:row.summary, chunk_ids:row.chunk_ids})
            CREATE (index)-[:HAS_COMMUNITY]->(c)
        """, scope=scope, snapshot=snapshot, config=config_key, rows=rows).consume()
        linked = tx.run(f"""
            UNWIND $rows AS row MATCH (c:Community {{scope:$scope, id:row.id}})
            UNWIND row.members AS id
            MATCH (n:Entity {{id:id, dataset:$dataset}})
            WHERE $owner IS NULL OR n.upload_document_id = $owner
            CREATE (n)-[:MEMBER_OF]->(c)
            RETURN count(*) AS memberships
        """, rows=rows, scope=scope, dataset=dataset, owner=document_id).single(strict=True)
        if linked["memberships"] != sum(len(row["members"]) for row in rows):
            raise ValueError("A community member is absent from the knowledge graph.")
        parents = tx.run("""
            UNWIND $rows AS row
            MATCH (c:Community {id:row.id, scope:$scope}), (p:Community {id:row.parent, scope:$scope})
            WHERE c.level = p.level + 1
            CREATE (c)-[:SUBCOMMUNITY_OF]->(p)
            RETURN count(*) AS parents
        """, rows=rows, scope=scope).single(strict=True)
        if parents["parents"] != sum(row["parent"] is not None for row in rows):
            raise ValueError("A community parent is missing or has the wrong level.")

    if not rows:
        raise ValueError("Cannot publish an empty community index.")
    with graph_driver() as driver, graph_session(driver) as session:
        session.run("CREATE CONSTRAINT community_index_scope IF NOT EXISTS "
                    "FOR (n:CommunityIndex) REQUIRE n.scope IS UNIQUE").consume()
        session.run("CREATE CONSTRAINT community_scope_id IF NOT EXISTS "
                    "FOR (n:Community) REQUIRE (n.scope, n.id) IS UNIQUE").consume()
        session.execute_write(publish)


COMMUNITY_SCOPE_STATE = """
    MATCH (i:CommunityIndex)
    OPTIONAL MATCH (r:ExtractionRun {id:i.scope})
    WITH i, CASE WHEN i.scope = $seed THEN $seed_docs ELSE $upload_docs END AS dataset,
         (i.configuration = $config OR (i.scope <> $seed AND i.configuration = $previous_upload_config))
         AND i.snapshot = r.snapshot
         AND (i.scope <> $seed OR r.fingerprint = $fingerprint) AS current
    CALL (i, dataset, current) {
        MATCH (i)-[:HAS_COMMUNITY]->(c:Community)
        WHERE current
        UNWIND CASE WHEN size(c.chunk_ids) > 0 THEN c.chunk_ids ELSE [null] END AS id
        OPTIONAL MATCH (d:Document {dataset:dataset})-[:CONTAINS]->(:Chunk {dataset:dataset, id:id})
        WHERE i.scope = $seed OR i.scope = $uploads + ':' + d.document_id
        WITH id, count(DISTINCT d) AS owners
        WHERE owners <> 1
        RETURN count(*) AS missing
    }
    WITH i, dataset, coalesce(current, false) AND missing = 0
         AND EXISTS { (i)-[:HAS_COMMUNITY]->(:Community) } AS ready
"""


def community_scope_parameters(config_key: str) -> dict:
    from app.communities import community_config_key

    return {"config": config_key, "previous_upload_config": community_config_key(False), "seed": EXTRACTED_SEED, "uploads": EXTRACTED_UPLOADS, "fingerprint": seed_fingerprint(),
            "seed_docs": SEED_DATASET, "upload_docs": UPLOAD_DATASET}


def community_index_status(config_key: str, *, document_id: str | None = None) -> dict:
    scope = extraction_marker(document_id)
    with graph_driver() as driver, graph_session(driver, read=True) as session:
        states = session.run(COMMUNITY_SCOPE_STATE + """
            CALL (i, dataset, ready) {
                MATCH (i)-[:HAS_COMMUNITY]->(c:Community)
                WHERE ready AND i.scope = $scope
                UNWIND c.chunk_ids AS id
                MATCH (d:Document {dataset:dataset})-[:CONTAINS]->(chunk:Chunk {dataset:dataset, id:id})
                WHERE $owner IS NULL OR d.document_id = $owner
                WITH c, collect(DISTINCT d.source + '#' + coalesce(last(split(chunk.reference, '#')), toString(chunk.chunk))) AS sources
                ORDER BY c.level, c.id
                RETURN collect(c{.id, .level, .isolated, .title, .summary, sources:sources,
                                 expected:size(c.chunk_ids), size:COUNT { (c)<-[:MEMBER_OF]-() }}) AS reports
            }
            RETURN i.scope AS scope, ready, reports
        """, community_scope_parameters(config_key), scope=scope, owner=document_id).data()
    rows = []
    exists = False
    uploads_ready = False
    for state in states:
        if state["scope"] == scope:
            exists = True
            rows = state["reports"]
        if state["scope"] != EXTRACTED_SEED and state["ready"]:
            uploads_ready = True
    if any(len(row["sources"]) != row["expected"] for row in rows):
        rows = []
    sizes_by_level = {}
    reports = []
    isolated = 0
    for row in rows:
        depth = row["level"]
        sizes_by_level.setdefault(depth, []).append(row["size"])
        reports.append({key: row[key] for key in ("id", "level", "title", "summary", "sources")})
        isolated += int(row["isolated"])
    levels = []
    for depth, sizes in sizes_by_level.items():
        sizes.sort()
        levels.append({"level": depth, "communities": len(sizes), "reports": len(sizes),
                       "min_size": sizes[0], "max_size": sizes[-1], "sizes": sizes})
    return {"ready": bool(rows), "stale": exists and not rows, "communities": len(rows),
            "levels": levels, "isolated": isolated, "reports": reports, "uploads_ready": uploads_ready}


def read_community_reports(level: int | None = 0, *, seed_only: bool = False) -> list["CommunityReport"]:
    from app.communities import community_config_key

    with graph_driver() as driver, graph_session(driver, read=True) as session:
        rows = session.run(COMMUNITY_SCOPE_STATE + """
            WHERE ready AND ($seed_only = false OR i.scope = $seed)
            MATCH (i)-[:HAS_COMMUNITY]->(c:Community)
            WHERE $level IS NULL OR (c.level <= $level
              AND (c.level = $level OR NOT EXISTS { MATCH (c)<-[:SUBCOMMUNITY_OF]-(:Community) }))
            UNWIND c.chunk_ids AS id
            MATCH (d:Document {dataset:dataset})-[:CONTAINS]->(chunk:Chunk {dataset:dataset, id:id})
            WHERE i.scope = $seed OR i.scope = $uploads + ':' + d.document_id
            WITH DISTINCT i, c, d.source + '#' + coalesce(last(split(chunk.reference, '#')), toString(chunk.chunk)) AS ref,
                 d.source AS source, chunk.chunk AS ordinal, left(chunk.text, 210) AS snippet
            ORDER BY ref
            WITH i, c, collect({source:source, chunk:ordinal, reference:ref, snippet:snippet}) AS sources
            OPTIONAL MATCH (c)-[:SUBCOMMUNITY_OF]->(p:Community {scope:i.scope})
            RETURN i.scope AS scope, c.id AS id, c.title AS title, c.summary AS summary, sources,
                   size(c.chunk_ids) AS expected, p.id AS parent
            ORDER BY id
        """, community_scope_parameters(community_config_key()), seed_only=seed_only, level=level).data()
    stale = {row["scope"] for row in rows if len(row["sources"]) != row["expected"]}
    reports = [{key: row[key] for key in ("id", "title", "summary", "sources")} for row in rows if row["scope"] not in stale]
    if level is None:
        parents = {row["id"]: row["parent"] for row in rows}
        for report in reports:
            report["parent"] = parents[report["id"]]
    if not reports:
        raise CommunityIndexUnavailable("Build or refresh the community index before using Global Graph RAG.")
    return reports


def read_seed_report_layout(config_key: str) -> tuple[str | None, list[dict]]:
    with graph_driver() as driver, graph_session(driver, read=True) as session:
        rows = session.run("""
            MATCH (run:ExtractionRun {id:$scope})
            MATCH (i:CommunityIndex {scope:$scope, configuration:$config})-[:HAS_COMMUNITY]->(c:Community)
            WHERE i.snapshot = run.snapshot AND run.fingerprint = $fingerprint
            OPTIONAL MATCH (c)-[:SUBCOMMUNITY_OF]->(p:Community {scope:$scope})
            MATCH (n)-[:MEMBER_OF]->(c)
            WHERE n.dataset = $scope
            WITH i, c, p, n ORDER BY n.id
            RETURN i.snapshot AS snapshot, c.id AS id, c.level AS level, c.title AS title, c.summary AS summary,
                   c.chunk_ids AS chunks, c.isolated AS isolated, p.id AS parent, collect(n.id) AS members
            ORDER BY level DESC, id
        """, scope=EXTRACTED_SEED, config=config_key, fingerprint=seed_fingerprint()).data()
    return (rows[0]["snapshot"], rows) if rows else (None, [])
