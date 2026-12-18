"""
The generic EDUcore translator (api/educore_translator.py): any registered format to any other through hub cards.

Needs a graph holding the standards' models and EDUcore's mappings (see educore/subgraph_sync.py). Skipped unless
NEO4J_URL is set.
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "api"))

pytestmark = pytest.mark.skipif(not (os.environ.get("NEO4J_URL") or (Path(__file__).parent / "api" / "educore_snapshot.json").is_file()), reason="no graph (NEO4J_URL) and no api/educore_snapshot.json to translate through")

EXAMPLE = json.loads((Path(__file__).parent / "example_case.json").read_text(encoding="utf8"))


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    import educore_translator

    spec = importlib.util.spec_from_file_location("translator_api_main_generic", Path(__file__).parent / "api" / "main.py")
    api_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api_main)
    educore_translator.load_model(force=True)
    return TestClient(api_main.app)


def _generic(client, document, source, target):
    response = client.post(f"/translate/educore?source_format={source}&target_format={target}", json=document)
    assert response.status_code == 200, response.text
    assert response.headers["X-Mapping-Source"] == "educore-generic"
    return response.json()


def test_formats_and_pairs_come_from_the_graph(client):
    formats = client.get("/educore/formats").json()
    assert formats["available"], formats
    assert set(formats["formats"]) == {"case", "ieee_scd", "asn_ctdl"}
    pairs = formats["mappedPropertiesByPair"]
    assert pairs["case"]["ieee_scd"] > 20 and pairs["case"]["asn_ctdl"] > 20 and pairs["ieee_scd"]["asn_ctdl"] > 5


def test_case_to_ctdl_asn_through_hub_cards(client):
    result = _generic(client, EXAMPLE, "auto", "asn_ctdl")
    graph = {n["@id"]: n for n in result["document"]["@graph"]}
    framework = graph[EXAMPLE["CFDocument"]["uri"]]
    assert framework["@type"] == "ceasn:CompetencyFramework"
    assert framework["ceasn:name"] == EXAMPLE["CFDocument"]["title"]
    item = EXAMPLE["CFItems"][0]
    competency = graph[item["uri"]]
    assert competency["@type"] == "ceasn:Competency"
    assert competency["ceasn:competencyText"] == item["fullStatement"]
    report = result["report"]
    assert report["source"] == "case" and report["summary"]["fieldsMapped"] >= 10
    for obj in report["objects"]:
        for field in obj["fields"]:
            if field.get("status") == "mapped":  # every mapped field names the card (or direct-copy rule) it crossed and both hops
                assert field["path"]["hub"] in ("CEDS", "CTDL", "TranslatorRule") and len(field["path"]["hops"]) == 2


def test_case_to_scd_writes_real_scd_json_ld(client):
    result = _generic(client, EXAMPLE, "case", "ieee_scd")
    document = result["document"]
    context = document["@context"]
    assert context["CompetencyFramework"] == "https://purl.ieee.org/sa/scd/CompetencyFramework"
    assert context["name"] == "http://purl.org/dc/terms/title"
    types = {n["@type"] for n in document["@graph"]}
    assert {"CompetencyFramework", "CompetencyDefinition"} <= types
    assert all(not n["@id"].startswith("_:") for n in document["@graph"])  # the CFPackage wrapper is not an object of its own


@pytest.mark.parametrize("middle", ["asn_ctdl", "ieee_scd"])
def test_round_trip_back_to_case_keeps_the_core_fields(client, middle):
    there = _generic(client, EXAMPLE, "case", middle)["document"]
    back = _generic(client, there, middle, "case")["document"]
    assert back["CFDocument"]["title"] == EXAMPLE["CFDocument"]["title"]
    assert back["CFDocument"]["uri"] == EXAMPLE["CFDocument"]["uri"]
    statements = {i["fullStatement"] for i in back["CFItems"]}
    assert {i["fullStatement"] for i in EXAMPLE["CFItems"]} <= statements


def test_scd_to_ctdl_asn_never_touches_case(client):
    scd = _generic(client, EXAMPLE, "case", "ieee_scd")["document"]
    result = _generic(client, scd, "ieee_scd", "asn_ctdl")
    assert any(n["@type"] == "ceasn:CompetencyFramework" for n in result["document"]["@graph"])
    paths = [f["path"] for o in result["report"]["objects"] for f in o["fields"] if f.get("status") == "mapped"]
    assert paths and all(p["sourceProperty"].startswith("scd:") and p["targetProperty"].split(":")[0] in ("ceasn", "asn", "skos") for p in paths)


def test_fields_that_cannot_cross_are_reported_not_dropped(client):
    document = json.loads(json.dumps(EXAMPLE))
    document["CFItems"][0]["hierarchyCode"] = "1.1"  # not a CFItem field in CASE 1.1
    report = _generic(client, document, "case", "ieee_scd")["report"]
    statuses = {f["key"]: f["status"] for o in report["objects"] for f in o["fields"] if o["sourceId"] == EXAMPLE["CFItems"][0]["uri"]}
    assert statuses["hierarchyCode"] == "not in the source standard"
    assert statuses["fullStatement"] == "mapped"
    assert any(s in ("no hub path", "no hub path into the chosen class", "below the minimum score") for s in statuses.values())


def test_download_and_bad_formats(client):
    response = client.post("/translate/educore?source_format=case&target_format=ieee_scd&download=true", json=EXAMPLE)
    assert response.status_code == 200
    assert response.headers["x-export-filename"] == "example-competency-framework.jsonld"
    assert "@graph" in json.loads(response.text)
    assert client.post("/translate/educore?source_format=case&target_format=pdf", json=EXAMPLE).status_code == 400
