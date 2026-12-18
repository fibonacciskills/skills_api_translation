"""Checks for mapping_loop/sssom_loop.py that need no graph: datatype families and the verifier's rules."""
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "mapping_loop"))
import sssom_loop as loop  # noqa: E402


class FakeSpec(loop.RawSpec):
    def __init__(self, props):
        self.props, self.by_class, self.version = {}, defaultdict(list), {}
        for prop_id, class_id, extra in props:
            self.props[prop_id] = {"id": prop_id, "name": prop_id.split("/")[-1], "refs": [], "classes": {class_id}, **extra}
            self.by_class[class_id].append(prop_id)


SPEC = FakeSpec([
    ("case:CFItemDType/uri", "case:CFItemDType", {"description": "URI. Model Primitive Datatype = AnyURI."}),
    ("case:CFItemDType/identifier", "case:CFItemDType", {"description": "Id. Model Primitive Datatype = UUID."}),
    ("case:CFItemDType/fullStatement", "case:CFItemDType", {"description": "Text. Model Primitive Datatype = String.", "isRequired": True}),
    ("case:CFItemDType/abbreviatedStatement", "case:CFItemDType", {"description": "Short. Model Primitive Datatype = String."}),
    ("case:CFItemDType/lastChangeDateTime", "case:CFItemDType", {"description": "When. Model Primitive Datatype = DateTime."}),
    ("scd:CompetencyDefinition/id", "scd:CompetencyDefinition", {"rangeIncludes": "URI (RFC 3986:2005) or IRI", "cardinality": "1"}),
    ("scd:CompetencyDefinition/name", "scd:CompetencyDefinition", {"rangeIncludes": "rdf:langString", "cardinality": "0..1"}),
    ("scd:CompetencyFramework/id", "scd:CompetencyFramework", {"rangeIncludes": "URI (RFC 3986:2005) or IRI", "cardinality": "1"}),
])


def result(subject, obj, via="CEDS P0", score=0.9):
    return loop.Result(subject, "case:CFItemDType", "scd:CompetencyDefinition", object=obj, via=via, score=score)


def test_families_come_from_the_raw_spec():
    assert SPEC.family("case:CFItemDType/uri") == "uri"
    assert SPEC.family("case:CFItemDType/identifier") == "uuid"
    assert SPEC.family("case:CFItemDType/lastChangeDateTime") == "date"
    assert SPEC.family("scd:CompetencyDefinition/id") == "uri"
    assert SPEC.family("scd:CompetencyDefinition/name") == "text"


def test_wrong_class_and_datatype_fail():
    results = [result("case:CFItemDType/uri", "scd:CompetencyFramework/id"),
               result("case:CFItemDType/fullStatement", "scd:CompetencyDefinition/id")]
    loop.verify(results, SPEC, [], {})
    assert "not scd:CompetencyDefinition" in results[0].failures[0]
    assert "datatype: source is text, target is uri" in results[1].failures[0]


def test_two_sources_cannot_write_one_target():
    results = [result("case:CFItemDType/abbreviatedStatement", "scd:CompetencyDefinition/name", score=0.9),
               result("case:CFItemDType/fullStatement", "scd:CompetencyDefinition/name", score=0.5)]
    loop.verify(results, SPEC, [], {})
    assert not results[0].failures
    assert "already written by case:CFItemDType/abbreviatedStatement" in results[1].failures[0]


def test_no_counterpart_is_reopened_while_a_required_target_fits_until_declined():
    results = [result("case:CFItemDType/uri", loop.NO_TERM, via="SSSOM")]
    loop.verify(results, SPEC, [], {})
    assert "requires scd:CompetencyDefinition/id" in results[0].failures[0]
    results = [result("case:CFItemDType/uri", loop.NO_TERM, via="SSSOM")]
    loop.verify(results, SPEC, [], {"case:CFItemDType/uri": {"scd:CompetencyDefinition/id"}})
    assert not results[0].failures


def test_sample_values_are_checked_against_the_target_datatype():
    obj = type("Obj", (), {"id": "item-1", "facts": [{"propertyId": "case:CFItemDType/uri", "value": "not a uri"}]})()
    results = [result("case:CFItemDType/uri", "scd:CompetencyDefinition/id")]
    loop.verify(results, SPEC, [obj], {})
    assert "does not fit scd:CompetencyDefinition/id" in results[0].failures[0]
    assert loop.value_fits("uri", "https://example.org/x")
    assert loop.value_fits("date", "2026-12-16T09:00:00Z")
    assert not loop.value_fits("number", "ten")
