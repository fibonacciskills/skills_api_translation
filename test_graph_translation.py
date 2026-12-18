"""
CASE -> CEDS -> CTDL-ASN translation driven by a Neo4j graph (api/graph_mappings.py).

Needs a graph that holds the CASE and CTDL-ASN forged nodes, the CEDS hub cards, and the edges and rules that
educore/case_ctdlasn_mappings.cypher writes: the live graph when NEO4J_URL is set, e.g.:

    NEO4J_URL=bolt://localhost:7687 NEO4J_USER=neo4j NEO4J_PASSWORD=... python -m pytest test_graph_translation.py -v

Without NEO4J_URL it reads api/educore_snapshot.json (educore/export_snapshot.py), as the Vercel deployment does.
"""
import copy
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "api"))

pytestmark = pytest.mark.skipif(not (os.environ.get("NEO4J_URL") or (Path(__file__).parent / "api" / "educore_snapshot.json").is_file()), reason="no graph (NEO4J_URL) and no api/educore_snapshot.json to read mappings from")


@pytest.fixture(scope="module")
def client():
    import importlib.util
    from fastapi.testclient import TestClient
    import graph_mappings

    # Load api/main.py under its own name: test_translator.py imports the repository-root main.py as 'main'.
    spec = importlib.util.spec_from_file_location("translator_api_main", Path(__file__).parent / "api" / "main.py")
    api_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api_main)
    graph_mappings.load(force=True)
    return TestClient(api_main.app)


@pytest.fixture(scope="module")
def case_document():
    """example_case.json plus fields the mapping script adds and every association type it has a rule for."""
    doc = json.loads((Path(__file__).parent / "example_case.json").read_text(encoding="utf8"))
    doc = copy.deepcopy(doc)
    doc["CFDocument"].update({
        "statusStartDate": "2026-01-01",
        "statusEndDate": "2027-12-31",
        "creator": "Example Standards Office",
        "notes": "Framework-level note",
    })
    first, second = doc["CFItems"][0], doc["CFItems"][1]
    first.update({
        "humanCodingScheme": "EX.1",
        "notes": "Item-level note",
        "statusStartDate": "2026-02-01",
        "listEnumeration": "1",
        "alternativeLabel": ["Alt label"],
        "conceptKeywords": ["keyword one"],
        "lastChangeDateTime": "2026-03-01T00:00:00Z",
        "CFDocumentURI": {"identifier": doc["CFDocument"]["identifier"], "uri": doc["CFDocument"].get("uri", "")},
    })
    origin = {"identifier": first["identifier"], "uri": first.get("uri", "")}
    destination = {"identifier": second["identifier"], "uri": second.get("uri", "")}
    doc["CFAssociations"] = [
        {"identifier": f"assoc-{kind}", "associationType": kind, "originNodeURI": origin, "destinationNodeURI": destination}
        for kind in ["isChildOf", "precedes", "hasSkillLevel", "exactMatchOf", "isRelatedTo"]
    ]
    return doc


def _translate(client, doc):
    response = client.post("/translate/case-to-asn", json=doc)
    assert response.status_code == 200, response.text
    graph = response.json()["@graph"]
    by_type = {}
    for node in graph:
        by_type.setdefault(node.get("@type", "statement"), []).append(node)
    return by_type


def test_mappings_come_from_the_graph(client):
    status = client.get("/graph-mapping").json()
    assert status["source"] == ("neo4j" if os.environ.get("NEO4J_URL") else "snapshot"), status
    assert status["chainCount"] >= 50  # 51 chains: every CASE row and its Pckg twin, less CFPckgItemDType/CFDocumentURI
    assert {"isChildOf", "precedes", "hasSkillLevel"} <= set(status["associations"])
    for chain in status["chains"]:
        assert chain["cedsCard"].startswith("P"), chain  # every hop goes through a CEDS property card


def test_document_fields_cross_through_ceds(client, case_document):
    framework = _translate(client, case_document)["ceasn:CompetencyFramework"][0]
    doc = case_document["CFDocument"]
    assert framework["ceasn:name"] == doc["title"]                 # CEDS P000694 Competency Framework Title
    assert framework["ceasn:description"] == doc["description"]    # P000697
    assert framework["ceasn:inLanguage"] == doc["language"]        # P000880
    assert framework["ceasn:source"] == doc["officialSourceURL"]   # P001907
    assert framework["ceasn:dateValidFrom"] == "2026-01-01"        # P000700, a field the script adds
    assert framework["ceasn:dateValidUntil"] == "2027-12-31"       # P000701
    assert framework["ceasn:creator"] == "Example Standards Office"  # P000696
    assert framework["ceasn:comment"] == "Framework-level note"    # rule doc-notes (no CEDS card)
    assert framework["ceasn:identifier"] == framework["@id"]       # rule doc-identifier


def test_item_fields_cross_through_ceds(client, case_document):
    competencies = {c["@id"]: c for c in _translate(client, case_document)["ceasn:Competency"]}
    item = case_document["CFItems"][0]
    competency = next(c for c in competencies.values() if c.get("ceasn:competencyText") == item["fullStatement"])
    assert competency["ceasn:codedNotation"] == "EX.1"              # humanCodingScheme, P000692
    assert competency["ceasn:comment"] == "Item-level note"         # notes, P001249 (exact) -> ASN close
    assert competency["ceasn:dateValidFrom"] == "2026-02-01"        # statusStartDate, P001512
    assert competency["ceasn:listID"] == "1"                        # listEnumeration, P001570
    assert competency["skos:altLabel"] == ["Alt label"]             # rule item-altlabel, overriding the judge's P001409 link
    assert competency["ceasn:conceptKeyword"] == ["keyword one"]    # P000887
    assert competency["ceasn:dateModified"] == "2026-03-01T00:00:00Z"  # rule item-modified
    assert "ceasn:isPartOf" in competency                           # CFDocumentURI, P600303
    if item.get("abbreviatedStatement"):
        assert competency["ceasn:competencyLabel"] == item["abbreviatedStatement"]  # P001409


def test_associations_follow_the_rules(client, case_document):
    # For CTDL-ASN the app merges each association statement into the competency it is about.
    statements = _translate(client, case_document)["ceasn:Competency"]
    first, second = case_document["CFItems"][0], case_document["CFItems"][1]

    def find(prop):
        return next(s for s in statements if prop in s)

    origin_id = find("ceasn:isChildOf")["@id"]
    destination_id = find("ceasn:isChildOf")["ceasn:isChildOf"]["@id"]
    assert first["identifier"] in origin_id and second["identifier"] in destination_id
    # precedes: the LATER competency (destination) names its prerequisite (origin)
    prerequisite = find("ceasn:prerequisiteAlignment")
    assert prerequisite["@id"] == destination_id and prerequisite["ceasn:prerequisiteAlignment"]["@id"] == origin_id
    assert find("asn:hasProgressionLevel")["@id"] == origin_id
    assert find("ceasn:exactAlignment")["ceasn:exactAlignment"]["@id"] == destination_id
    assert find("skos:related")["@id"] == origin_id


def test_switch_between_educore_and_static(client, case_document):
    educore = client.post("/translate/case-to-asn?mapping=educore", json=case_document)
    static = client.post("/translate/case-to-asn?mapping=static", json=case_document)
    assert educore.headers["X-Mapping-Source"] == "educore"
    assert static.headers["X-Mapping-Source"] == "static"
    framework = {n["@type"]: n for n in static.json()["@graph"] if "@type" in n}["ceasn:CompetencyFramework"]
    assert "ceasn:dateValidFrom" not in framework  # the static mapping does not carry the fields the script adds
    via_header = client.post("/translate/case-to-asn", json=case_document, headers={"X-Mapping": "static"})
    assert via_header.headers["X-Mapping-Source"] == "static"
    converted = client.post("/translate/convert?source_format=case&target_format=asn_ctdl&mapping=educore", json=case_document)
    assert converted.status_code == 200 and converted.headers["X-Mapping-Source"] == "educore"
    assert client.post("/translate/case-to-asn?mapping=bogus", json=case_document).status_code == 400


def test_hierarchy_code_is_a_fallback_for_coded_notation(client):
    doc = json.loads((Path(__file__).parent / "example_case.json").read_text(encoding="utf8"))
    with_both = copy.deepcopy(doc)
    with_both["CFItems"][0]["hierarchyCode"] = "1.1"
    with_both["CFItems"][0]["humanCodingScheme"] = "EX.1"
    only_hierarchy = copy.deepcopy(doc)
    only_hierarchy["CFItems"][0]["hierarchyCode"] = "1.1"
    only_hierarchy["CFItems"][0].pop("humanCodingScheme", None)

    def first_item(d):
        graph = client.post("/translate/case-to-asn?mapping=educore", json=d).json()["@graph"]
        return next(n for n in graph if n.get("ceasn:competencyText") == d["CFItems"][0]["fullStatement"])

    assert first_item(with_both)["ceasn:codedNotation"] == "EX.1"        # humanCodingScheme (exact, CEDS P000692) wins
    assert first_item(only_hierarchy)["ceasn:codedNotation"] == "1.1"     # rule item-hierarchyCode, fallback
