"""
CASE documents as publishers send them: publisher as a string, subject as a list of strings, alternativeLabel as a
string (CASE 1.0 and 1.1 both type them so). Runs against api/main.py with the static mapping; no graph needed.
"""
import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent / "api"))


@pytest.fixture(scope="module")
def client():
    # api/main.py under its own name: test_translator.py imports the repository-root main.py as 'main'.
    spec = importlib.util.spec_from_file_location("translator_api_main_shapes", Path(__file__).parent / "api" / "main.py")
    api_main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api_main)
    return TestClient(api_main.app)


DOCUMENT = {
    "CFDocument": {
        "identifier": "4404c099-1ec2-4a49-bd6c-96cf52027eaf",
        "uri": "https://casestandards.example.org/ims/case/v1p0/CFDocuments/4404c099-1ec2-4a49-bd6c-96cf52027eaf",
        "title": "Media & AI Literacy",
        "publisher": "Example School District",
        "subject": ["Media Literacy", "AI Literacy"],
        "creator": "Example School District",
        "language": "en",
        "adoptionStatus": "Draft",
    },
    "CFItems": [
        {
            "identifier": "c3074243-46ed-46ef-ba73-5a112efe9de9",
            "uri": "https://casestandards.example.org/ims/case/v1p0/CFItems/c3074243-46ed-46ef-ba73-5a112efe9de9",
            "fullStatement": "Equitable and Accessible",
            "alternativeLabel": "Equity",
            "CFItemType": "Principle",
            "CFItemTypeURI": {"title": "Principle", "identifier": "79b3b81b", "uri": "https://casestandards.example.org/CFItemTypes/79b3b81b"},
            "humanCodingScheme": "AI.P.EA",
            "language": "en",
        }
    ],
    "CFAssociations": [],
}


@pytest.mark.parametrize("target", ["asn_ctdl", "ieee_scd"])
def test_string_publisher_and_subject_translate(client, target):
    response = client.post(f"/translate/convert?source_format=case&target_format={target}&mapping=static", json=DOCUMENT)
    assert response.status_code == 200, response.text
    framework = response.json()["@graph"][0]
    if target == "asn_ctdl":
        assert framework["ceasn:publisher"] == "Example School District"
    else:  # IEEE SCD has no publisher property (mappings/case-to-ieee_scd.ceds-review.csv)
        assert "scd:publisher" not in framework


@pytest.mark.parametrize(
    "target, filename, media_type",
    [
        ("case", "media-ai-literacy.json", "application/json"),
        ("ieee_scd", "media-ai-literacy.jsonld", "application/ld+json"),
        ("asn_ctdl", "media-ai-literacy.jsonld", "application/ld+json"),
    ],
)
def test_export_saves_a_file_in_the_target_format(client, target, filename, media_type):
    response = client.post(f"/translate/convert?source_format=case&target_format={target}&mapping=static&download=true", json=DOCUMENT)
    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"] == f'attachment; filename="{filename}"'
    assert response.headers["x-export-filename"] == filename
    assert response.headers["content-type"].startswith(media_type)
    assert response.text.startswith("{\n  ")  # indented for a person to read
    exported = json.loads(response.text)
    plain = client.post(f"/translate/convert?source_format=case&target_format={target}&mapping=static", json=DOCUMENT).json()
    assert exported == plain  # the file holds exactly the translation shown


def test_export_keeps_non_ascii_text(client):
    document = copy.deepcopy(DOCUMENT)
    document["CFDocument"]["title"] = "Compétences numériques"
    response = client.post("/translate/convert?source_format=case&target_format=asn_ctdl&mapping=static&download=true", json=document)
    assert response.headers["x-export-filename"] == "comp-tences-num-riques.jsonld"
    assert "Compétences numériques" in response.content.decode("utf-8")


# Every property the static translator may write on an SCD node, as IEEE SCD defines them
# (the EDUcore graph's SCD record; mappings/case-to-ieee_scd.ceds-review.csv).
SCD_PROPERTIES = {
    "scd:CompetencyFramework": {"scd:name", "scd:description", "scd:version", "scd:authoritativeSource", "scd:startDate", "scd:endDate"},
    "scd:CompetencyDefinition": {"scd:competencyStatement", "scd:name", "scd:referenceCode", "scd:typeLabel", "scd:type",
                                 "scd:startDate", "scd:endDate", "scd:hasCompetencyFramework"},
    "scd:ResourceAssociation": {"scd:associationType", "scd:source", "scd:destination", "scd:hasCompetencyFramework"},
}


def test_static_scd_writes_only_scd_properties(client):
    doc = copy.deepcopy(DOCUMENT)
    doc["CFDocument"]["statusStartDate"] = "2024-08-01"
    doc["CFItems"][0]["abbreviatedStatement"] = "Equitable"
    doc["CFItems"].append({"identifier": "child-1", "uri": "https://casestandards.example.org/child-1", "fullStatement": "Child"})
    doc["CFAssociations"] = [{
        "identifier": "assoc-1", "associationType": "isChildOf",
        "originNodeURI": {"identifier": "child-1", "uri": "https://casestandards.example.org/child-1"},
        "destinationNodeURI": {"identifier": "c3074243-46ed-46ef-ba73-5a112efe9de9", "uri": doc["CFItems"][0]["uri"]},
    }]
    response = client.post("/translate/convert?source_format=case&target_format=ieee_scd&mapping=static", json=doc)
    assert response.status_code == 200, response.text
    graph = response.json()["@graph"]
    for node in graph:
        written = {k for k in node if not k.startswith("@")}
        assert written <= SCD_PROPERTIES[node["@type"]], (node["@type"], written - SCD_PROPERTIES[node["@type"]])

    framework, item = graph[0], graph[1]
    assert framework["scd:startDate"] == "2024-08-01"
    assert item["scd:competencyStatement"] == {"@value": "Equitable and Accessible", "@language": "en"}  # language -> tag
    assert item["scd:name"] == {"@value": "Equitable", "@language": "en"}
    assert item["scd:referenceCode"] == "AI.P.EA"
    assert item["scd:typeLabel"] == {"@value": "Principle", "@language": "en"}
    assert item["scd:type"] == {"@id": "https://casestandards.example.org/CFItemTypes/79b3b81b"}
    assoc = next(n for n in graph if n["@type"] == "scd:ResourceAssociation")
    assert assoc["scd:associationType"] == "hasPart"
    assert assoc["scd:source"] == {"@id": "https://casestandards.example.org/child-1"}

    # ... and SCD -> CASE reads it back.
    back = client.post("/translate/convert?source_format=ieee_scd&target_format=case&mapping=static", json=response.json())
    assert back.status_code == 200, back.text
    case_item = back.json()["CFItems"][0]
    assert case_item["fullStatement"] == "Equitable and Accessible"
    assert case_item["abbreviatedStatement"] == "Equitable"
    assert case_item["humanCodingScheme"] == "AI.P.EA"
    assert case_item["CFItemType"] == "Principle"
    assert case_item["language"] == "en"
    assert back.json()["CFAssociations"][0]["associationType"] == "isChildOf"


def test_scd_reader_still_accepts_the_old_property_names(client):
    old = {"@context": {"scd": "https://w3id.org/skill-credential/"}, "@graph": [
        {"@id": "https://example.org/fw", "@type": "scd:CompetencyFramework", "scd:name": "FW", "scd:url": "https://example.org/src"},
        {"@id": "https://example.org/c1", "@type": "scd:CompetencyDefinition", "scd:statement": "Old statement",
         "scd:humanCodingScheme": "A.1", "scd:competencyCategory": "Standard"},
    ]}
    back = client.post("/translate/convert?source_format=ieee_scd&target_format=case&mapping=static", json=old)
    assert back.status_code == 200, back.text
    assert back.json()["CFDocument"]["officialSourceURL"] == "https://example.org/src"
    item = back.json()["CFItems"][0]
    assert (item["fullStatement"], item["humanCodingScheme"], item["CFItemType"]) == ("Old statement", "A.1", "Standard")
