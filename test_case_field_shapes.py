"""
CASE documents as publishers send them: publisher as a string, subject as a list of strings, alternativeLabel as a
string (CASE 1.0 and 1.1 both type them so). Runs against api/main.py with the static mapping; no graph needed.
"""
import importlib.util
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
    publisher = framework.get("ceasn:publisher", framework.get("scd:publisher"))
    assert publisher == "Example School District"
