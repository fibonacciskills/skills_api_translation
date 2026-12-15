"""
Copy the slice of an EDUcore graph the generic translator needs: for each named standard its root, classes,
properties and option sets (no embeddings), their structural edges, the hub cards they are mapped to (CEDS and CTDL),
and those mapping edges.

    # export from an EDUcore Neo4j (e.g. through an SSH tunnel to a DEMO_ graph)
    python educore/subgraph_sync.py export --url bolt://localhost:7688 --user neo4j --password ... \
        --standards CASE,CTDLASN,SCD,OpenBadges --out educore_bundle.json

    # load a bundle into a Neo4j you control (MERGE on stableId; safe to re-run)
    python educore/subgraph_sync.py load --url bolt://localhost:7687 --user neo4j --password ... --bundle educore_bundle.json

Reads never write. Loads write only ForgedNode / HubReference nodes keyed by stableId and the edges between them.
"""
import argparse
import json
import sys

ROLES = ["DmeStandardRoot", "DmeClass", "DmeProperty", "DmeOptionSet", "DmeOptionValue"]
STRUCTURAL = ["HAS_CLASS", "HAS_PROPERTY", "REFERENCES", "HAS_OPTION_SET", "HAS_VALUE", "SUBCLASS_OF", "SUBPROPERTY_OF", "INVERSE_OF"]
SKIPPED_PROPS = ["embedding", "searchText", "embedText", "crossRefs", "foreignTermEntryList"]
MAPPING_TYPES = ["EXACT_MATCH", "CLOSE_MATCH", "NARROW_MATCH", "BROAD_MATCH", "RELATED_MATCH"]

EXPORT_QUERIES = {
    "nodes": """
        MATCH (n:ForgedNode) WHERE n._source IN $standards AND n.role IN $roles
        RETURN n.stableId AS id, labels(n) AS labels, [k IN keys(n) WHERE NOT k IN $skipped | [k, n[k]]] AS props""",
    "structuralEdges": """
        MATCH (a:ForgedNode)-[r]->(b:ForgedNode)
        WHERE a._source IN $standards AND b._source = a._source AND type(r) IN $structural AND b.role IN $roles
        RETURN [a.stableId, type(r), b.stableId] AS edge""",
    "cards": """
        MATCH (n:ForgedNode)-[m]->(h:HubReference) WHERE n._source IN $standards AND m.mappingSource IS NOT NULL
        WITH DISTINCT h
        RETURN h.stableId AS id, labels(h) AS labels, [k IN keys(h) WHERE NOT k IN $skipped | [k, h[k]]] AS props""",
    "mappingEdges": """
        MATCH (n:ForgedNode)-[m]->(h:HubReference) WHERE n._source IN $standards AND m.mappingSource IS NOT NULL
        RETURN {f: n.stableId, r: type(m), c: h.stableId, p: m.predicate, s: m.mappingSource, mc: m.mappingConfidence,
                jc: m.judgePickConfidence, res: m.resolution, a: m.assertionId, rat: m.mappingRationale} AS edge""",
}


def _driver(args):
    from neo4j import GraphDatabase

    return GraphDatabase.driver(args.url, auth=(args.user, args.password))


def export(args):
    params = {"standards": args.standards.split(","), "roles": ROLES, "structural": STRUCTURAL, "skipped": SKIPPED_PROPS}
    bundle = {"exportedFrom": args.url, "standards": params["standards"]}
    with _driver(args) as driver:
        for key, query in EXPORT_QUERIES.items():
            records, _, _ = driver.execute_query(query, **params)
            if key in ("nodes", "cards"):
                bundle[key] = [{"id": r["id"], "labels": r["labels"], "props": dict(r["props"])} for r in records]
            else:
                bundle[key] = [r["edge"] for r in records]
    json.dump(bundle, open(args.out, "w", encoding="utf8"))
    print(_summary(bundle))


def _summary(bundle):
    return (f"{len(bundle['nodes'])} nodes, {len(bundle['structuralEdges'])} structural edges, "
            f"{len(bundle['cards'])} hub cards, {len(bundle['mappingEdges'])} mapping edges")


def _flat(props):
    """Neo4j stores scalars and lists of scalars; anything nested is kept as JSON text."""
    out = {}
    for key, value in props.items():
        if key in SKIPPED_PROPS or value is None:
            continue
        if isinstance(value, dict) or (isinstance(value, list) and any(isinstance(v, (dict, list)) for v in value)):
            value = json.dumps(value)
        out[key] = value
    return out


def load(args):
    bundle = json.load(open(args.bundle, encoding="utf8"))
    with _driver(args) as driver:
        driver.execute_query("CREATE CONSTRAINT forged_stableId IF NOT EXISTS FOR (n:ForgedNode) REQUIRE n.stableId IS UNIQUE")
        for key in ("nodes", "cards"):
            by_labels = {}
            for node in bundle[key]:
                labels = sorted(set(node["labels"]) | {"ForgedNode"})
                by_labels.setdefault(":".join(labels), []).append({"id": node["id"], "props": _flat(node["props"])})
            for labels, rows in by_labels.items():
                label_text = ":".join(f"`{label}`" for label in labels.split(":"))
                driver.execute_query(f"UNWIND $rows AS row MERGE (n:ForgedNode {{stableId: row.id}}) SET n += row.props SET n:{label_text}", rows=rows)
        by_type = {}
        for a, rel, b in bundle["structuralEdges"]:
            by_type.setdefault(rel, []).append({"a": a, "b": b})
        for rel, rows in by_type.items():
            driver.execute_query(f"UNWIND $rows AS row MATCH (a:ForgedNode {{stableId: row.a}}) MATCH (b:ForgedNode {{stableId: row.b}}) MERGE (a)-[:`{rel}`]->(b)", rows=rows)
        missing = 0
        for rel in MAPPING_TYPES:
            rows = [e for e in bundle["mappingEdges"] if e["r"] == rel]
            if not rows:
                continue
            records, _, _ = driver.execute_query(
                f"""UNWIND $rows AS e MATCH (n:ForgedNode {{stableId: e.f}}) MATCH (h:ForgedNode {{stableId: e.c}})
                    MERGE (n)-[m:`{rel}` {{mappingSource: e.s}}]->(h)
                    SET m.predicate = e.p, m.mappingConfidence = e.mc, m.judgePickConfidence = e.jc, m.resolution = e.res,
                        m.assertionId = e.a, m.mappingRationale = e.rat
                    RETURN count(m) AS c""", rows=rows)
            missing += len(rows) - records[0]["c"]
    print(f"loaded {_summary(bundle)}; mapping edges with a missing end: {missing}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("export", "load"):
        p = sub.add_parser(name)
        p.add_argument("--url", required=True)
        p.add_argument("--user", default="neo4j")
        p.add_argument("--password", required=True)
    sub.choices["export"].add_argument("--standards", default="CASE,CTDLASN,SCD,OpenBadges")
    sub.choices["export"].add_argument("--out", required=True)
    sub.choices["load"].add_argument("--bundle", required=True)
    args = parser.parse_args(argv)
    {"export": export, "load": load}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
