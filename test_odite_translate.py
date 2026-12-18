"""
ODITE real-time payload translation, POST /v1/translate (EDUcore use case uc:odite-payload-translation).

The Accept-header tests need nothing. The rest need a graph holding the standards and the mappings, including
educore/case_ctdlasn_mappings.cypher, whose direct-copy rules carry CASE lastChangeDateTime <-> ceasn:dateModified;
they are skipped unless NEO4J_URL is set.
"""
import copy
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "api"))

import educore_translator  # noqa: E402

needs_graph = pytest.mark.skipif(not (os.environ.get("NEO4J_URL") or (Path(__file__).parent / "api" / "educore_snapshot.json").is_file()), reason="no graph (NEO4J_URL) and no api/educore_snapshot.json to translate through")

# The use case's main path: a CTDL-ASN competency object, translated to CASE.
ASN_FRAMEWORK = {
    "@context": {"ceasn": "https://purl.org/ctdlasn/terms/"},
    "@graph": [
        {"@id": "https://example.org/frameworks/ai-literacy", "@type": "ceasn:CompetencyFramework",
         "ceasn:name": {"en-US": "AI Literacy"}, "ceasn:description": {"en-US": "Competencies for using AI responsibly."},
         "ceasn:creator": ["https://example.org/district"], "ceasn:inLanguage": ["en-US"],
         "ceasn:dateModified": "2026-12-01T00:00:00Z"},
        {"@id": "https://example.org/competencies/ai-1", "@type": "ceasn:Competency",
         "ceasn:competencyText": {"en-US": "Explain how a large language model produces text."},
         "ceasn:competencyLabel": {"en-US": "How LLMs work"}, "ceasn:codedNotation": "AI.1",
         "ceasn:dateModified": "2026-12-01T00:00:00Z"},
    ],
}
CASE_VENDOR = "application/vnd.educore.case+json"


# ---------- Accept header (step 1) ----------
@pytest.mark.parametrize("accept, expected", [
    ("application/vnd.educore.case+json", "case"),
    ("application/vnd.educore.asn_ctdl+ld+json", "asn_ctdl"),
    ('application/ld+json; profile="asn_ctdl"', "asn_ctdl"),
    ('application/json; profile="CASE 1.1"', "case"),
    ('application/ld+json; profile="CTDLASN"', "asn_ctdl"),
    ('application/ld+json; profile="ieee_scd"; q=0.5, application/vnd.educore.case+json', "case"),  # q decides
    ("application/json", None),
    ("*/*", None),
    (None, None),
])
def test_accept_header_names_the_target(accept, expected):
    assert educore_translator.target_from_accept(accept) == expected


def test_accept_header_naming_only_unknown_standards_is_refused():
    with pytest.raises(educore_translator.TranslationRequestError) as error:
        educore_translator.target_from_accept('application/ld+json; profile="open-badges"')
    assert error.value.status == 406 and error.value.code == "not-acceptable"
    assert "case" in error.value.details["accepted"]


# ---------- the endpoint ----------
@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    spec = importlib.util.spec_from_file_location("translator_api_main_odite", Path(__file__).parent / "api" / "main.py")
    api_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api_main)
    educore_translator.load_model(force=True)
    return TestClient(api_main.app)


def _problem(response, status, code):
    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == code and body["status"] == status and body["type"].endswith("#" + code)
    return body


@needs_graph
def test_main_path_ctdl_asn_to_case_returns_the_case_object(client):
    response = client.post("/v1/translate", json=ASN_FRAMEWORK, headers={"Accept": CASE_VENDOR})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["X-Target-Format"] == "case" and response.headers["X-Source-Format"] == "asn_ctdl"
    assert response.headers["X-Validation-Errors"] == "0"
    package = response.json()  # the bare object, not {"document", "report"}
    document, item = package["CFDocument"], package["CFItems"][0]
    assert document["title"] == "AI Literacy" and document["creator"]
    assert document["lastChangeDateTime"] == "2026-12-01T00:00:00Z"  # through the direct-copy rule: no hub card has it
    assert item["fullStatement"].startswith("Explain") and item["humanCodingScheme"] == "AI.1"
    assert item["uri"] == "https://example.org/competencies/ai-1" and item["identifier"] == "ai-1"


@needs_graph
def test_round_trip_back_to_ctdl_asn_is_valid_too(client):
    case = client.post("/v1/translate", json=ASN_FRAMEWORK, headers={"Accept": CASE_VENDOR}).json()
    response = client.post("/v1/translate?report=true", json=case, headers={"Accept": 'application/ld+json; profile="asn_ctdl"'})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["report"]["validation"]["valid"], result["report"]["validation"]
    competency = next(n for n in result["document"]["@graph"] if n["@type"] == "ceasn:Competency")
    assert competency["ceasn:dateModified"] == "2026-12-01T00:00:00Z"


@needs_graph
def test_alias_path_from_the_proposal_works(client):
    assert client.post("/api/v1/translate", json=ASN_FRAMEWORK, headers={"Accept": CASE_VENDOR}).status_code == 200


@needs_graph
def test_a_translation_that_would_lose_required_data_returns_no_object(client):
    framework = copy.deepcopy(ASN_FRAMEWORK)
    del framework["@graph"][1]["ceasn:dateModified"]  # CASE requires lastChangeDateTime on every item
    body = _problem(client.post("/v1/translate", json=framework, headers={"Accept": CASE_VENDOR}), 422, "invalid-translation")
    missing = [e for e in body["errors"] if e["code"] == "target-required-missing"]
    assert [(e["key"], e["objectId"]) for e in missing] == [("lastChangeDateTime", "https://example.org/competencies/ai-1")]
    assert "document" not in body and "CFDocument" not in body


@needs_graph
def test_strict_false_returns_the_partial_translation_with_its_report(client):
    framework = copy.deepcopy(ASN_FRAMEWORK)
    del framework["@graph"][1]["ceasn:dateModified"]
    response = client.post("/v1/translate?strict=false", json=framework, headers={"Accept": CASE_VENDOR})
    assert response.status_code == 200
    result = response.json()
    assert result["document"]["CFItems"] and not result["report"]["validation"]["valid"]
    assert response.headers["X-Validation-Errors"] == "1"


@needs_graph
def test_an_invalid_source_is_reported_before_mapping(client):
    case = json.loads((Path(__file__).parent / "example_case.json").read_text(encoding="utf8"))  # lacks creator, lastChangeDateTime
    body = _problem(client.post("/v1/translate", json=case, headers={"Accept": "application/vnd.educore.asn_ctdl+json"}),
                    422, "invalid-translation")
    codes = {(e["code"], e.get("key")) for e in body["errors"]}
    assert ("source-required-missing", "creator") in codes and ("source-required-missing", "lastChangeDateTime") in codes


@needs_graph
def test_request_errors_are_problem_documents(client):
    _problem(client.post("/v1/translate", content=b"{not json", headers={"Accept": CASE_VENDOR, "Content-Type": "application/json"}),
             400, "unparseable")
    _problem(client.post("/v1/translate", json=[1, 2], headers={"Accept": CASE_VENDOR}), 400, "not-an-object")
    _problem(client.post("/v1/translate?source_format=case", json=ASN_FRAMEWORK, headers={"Accept": "application/vnd.educore.asn_ctdl+json"}),
             400, "wrong-shape")
    _problem(client.post("/v1/translate", json={"title": "?"}, headers={"Accept": CASE_VENDOR}), 400, "unknown-source")
    _problem(client.post("/v1/translate", json=ASN_FRAMEWORK, headers={"Accept": 'application/ld+json; profile="open-badges"'}),
             406, "not-acceptable")
    _problem(client.post("/v1/translate", json=ASN_FRAMEWORK, headers={"Accept": "application/json"}), 406, "no-target")
    _problem(client.post("/v1/translate", content=b"<x/>", headers={"Accept": CASE_VENDOR, "Content-Type": "application/xml"}),
             415, "unsupported-media-type")


@needs_graph
def test_target_format_parameter_wins_over_accept(client):
    response = client.post("/v1/translate?target_format=case", json=ASN_FRAMEWORK,
                           headers={"Accept": 'application/ld+json; profile="ieee_scd"'})
    assert response.status_code == 200 and response.headers["X-Target-Format"] == "case"


@needs_graph
def test_the_existing_endpoint_reports_validation_and_can_be_strict(client):
    case = json.loads((Path(__file__).parent / "example_case.json").read_text(encoding="utf8"))
    lenient = client.post("/translate/educore?source_format=case&target_format=asn_ctdl", json=case)
    assert lenient.status_code == 200 and lenient.json()["report"]["validation"]["valid"] is False
    _problem(client.post("/translate/educore?source_format=case&target_format=asn_ctdl&strict=true", json=case), 422, "invalid-translation")
