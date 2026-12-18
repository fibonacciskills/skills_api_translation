"""
Write api/educore_snapshot.json: the rows the app reads from the EDUcore graph, for hosts that cannot reach it (Vercel).

It runs the app's own queries (graph_mappings: CASE -> CEDS -> CTDL-ASN chains and rules; educore_translator: the
generic translator's classes, properties, hub paths and rules), so the snapshot holds exactly what a live read would.
Reads only; never writes to the graph.

    # with a tunnel to the main graph (see README, "EDUcore graph"):
    $env:NEO4J_URL="bolt://localhost:7687"; $env:NEO4J_USER="neo4j"; $env:NEO4J_PASSWORD="..."
    python educore/export_snapshot.py --graph GOLD_261217

Re-run it after the graph is rebuilt or the mappings change, then commit and redeploy.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api"))

import educore_snapshot  # noqa: E402
import educore_translator  # noqa: E402
import graph_mappings  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--graph", default="", help="name of the graph read, recorded in the snapshot (e.g. GOLD_261217)")
    parser.add_argument("--out", default=str(educore_snapshot.DEFAULT_PATH), help="where to write the snapshot")
    args = parser.parse_args()
    if not os.environ.get("NEO4J_URL"):
        sys.exit("Set NEO4J_URL, NEO4J_USER and NEO4J_PASSWORD to the graph to export from.")

    standards = [fmt["standard"] for fmt in educore_translator.FORMATS.values()]
    snapshot = {
        "about": "Rows the translator reads from the EDUcore graph; written by educore/export_snapshot.py. Do not edit by hand.",
        "graph": args.graph or None,
        "exportedFrom": os.environ["NEO4J_URL"],
        "exportedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "graphMappings": educore_snapshot.run_live(
            {"chains": graph_mappings.CHAIN_QUERY, "rules": graph_mappings.RULE_QUERY}, src=graph_mappings.TRANSLATOR_EDGE_SOURCE),
        "educoreModel": educore_snapshot.run_live(
            {"classes": educore_translator.MODEL_QUERY_CLASSES, "properties": educore_translator.MODEL_QUERY_PROPERTIES,
             "paths": educore_translator.MODEL_QUERY_PATHS, "rules": educore_translator.MODEL_QUERY_RULES},
            standards=standards),
    }
    if not snapshot["graphMappings"]["chains"]:
        sys.exit("The graph has no 'case-asn-translator' chains: run educore/case_ctdlasn_mappings.cypher on it first.")
    Path(args.out).write_text(json.dumps(snapshot, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf8")
    counts = {section: {k: len(v) for k, v in snapshot[section].items()} for section in ("graphMappings", "educoreModel")}
    print(f"Wrote {args.out}: {counts}")


if __name__ == "__main__":
    main()
