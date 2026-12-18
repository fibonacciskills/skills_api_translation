"""
Read IEEE SCD and ASN-CTDL JSON-LD back into a CASE 1.1 document.

CASE is the pivot: any input is first turned into CASE, then the existing
CASE translators produce the target format. Each reader accepts both the
output of this service and typical published documents (prefixed or bare
property names, language maps, plain-string or {"@id"} references).
"""
import re
from typing import Any, Dict, List, Optional

SOURCE_FORMATS = ("case", "ieee_scd", "asn_ctdl")

# Inverse of ASSOCIATION_TYPE_MAP_SCD in main.py
SCD_RELATION_TO_CASE = {
    "hasPart": "isChildOf",
    "precedes": "precedes",
    "competencyLevel": "hasSkillLevel",
}

# ASN relation properties on a Competency -> (CASE associationType, this node is the origin?)
# prerequisiteAlignment on X pointing at Y means Y is a prerequisite of X: Y precedes X.
ASN_RELATIONS = {
    "isChildOf": ("isChildOf", True),
    "hasChild": ("isChildOf", False),
    "prerequisiteAlignment": ("precedes", False),
    "exactAlignment": ("exactMatchOf", True),
    "majorAlignment": ("isRelatedTo", True),
    "minorAlignment": ("isRelatedTo", True),
    "broadAlignment": ("isRelatedTo", True),
    "narrowAlignment": ("isRelatedTo", True),
    "hasProgressionLevel": ("hasSkillLevel", True),
}

_COMMENT_ASSOC = re.compile(r"^Association (\S+) to (\S+)$")


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def _context_text(doc: Dict[str, Any]) -> str:
    ctx = doc.get("@context")
    return str(ctx) if ctx is not None else ""


def _types(node: Dict[str, Any]) -> List[str]:
    t = node.get("@type", [])
    return [t] if isinstance(t, str) else list(t)


def detect_source_format(doc: Any) -> str:
    """Return 'case', 'ieee_scd' or 'asn_ctdl'; raise ValueError if unknown."""
    if not isinstance(doc, dict):
        raise ValueError("Input must be a JSON object")
    if "CFDocument" in doc or "CFItems" in doc:
        return "case"

    nodes = _graph(doc)
    types = " ".join(t for n in nodes for t in _types(n))
    ctx = _context_text(doc)
    keys = " ".join(k for n in nodes for k in n.keys())

    if "ceasn:" in types or "ctdlasn" in ctx or "ceasn:" in keys:
        return "asn_ctdl"
    if "scd:" in types or "skill-credential" in ctx or "opensource.ieee.org/scd" in ctx or "scd:" in keys:
        return "ieee_scd"
    # Bare type names with an @vocab
    if any(t in ("CompetencyDefinition", "ResourceAssociation") for n in nodes for t in _types(n)):
        return "ieee_scd"
    if any(t == "Competency" for n in nodes for t in _types(n)):
        return "asn_ctdl"
    raise ValueError(
        "Could not detect the input format. Expected a CASE document (CFDocument/CFItems), "
        "IEEE SCD JSON-LD (scd: types) or ASN-CTDL JSON-LD (ceasn: types)."
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _graph(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    g = doc.get("@graph")
    if isinstance(g, list):
        return [n for n in g if isinstance(n, dict)]
    return [doc]


def _get(node: Dict[str, Any], name: str, prefixes=("",)) -> Any:
    for p in prefixes:
        key = f"{p}:{name}" if p else name
        if key in node:
            return node[key]
    return None


def _text(value: Any) -> Optional[str]:
    """Collapse a string, language map, @value object or list to one string."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        for v in value:
            t = _text(v)
            if t:
                return t
        return None
    if isinstance(value, dict):
        if "@value" in value:
            return _text(value["@value"])
        if "@id" in value:
            return value["@id"]
        for v in value.values():
            t = _text(v)
            if t:
                return t
    return None


def _texts(value: Any) -> Optional[List[str]]:
    """Collapse to a list of strings (language maps of lists included)."""
    if value is None:
        return None
    out: List[str] = []
    items = value if isinstance(value, list) else [value]
    for v in items:
        if isinstance(v, dict) and "@value" not in v and "@id" not in v:
            for lv in v.values():
                out.extend(_texts(lv) or [])
        else:
            t = _text(v)
            if t:
                out.append(t)
    return out or None


def _refs(value: Any) -> List[str]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    out = []
    for v in items:
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict) and "@id" in v:
            out.append(v["@id"])
    return out


def _identifier_from(iri: str, explicit: Any = None) -> str:
    ident = _text(explicit)
    if ident and not ident.startswith(("http://", "https://", "#")):
        return ident
    tail = re.split(r"[/#]", iri.rstrip("/#"))[-1] if iri else ""
    return tail or iri or "unknown"


def _node_ref(iri: str, ident_by_iri: Dict[str, str]) -> Dict[str, str]:
    return {"identifier": ident_by_iri.get(iri) or _identifier_from(iri), "uri": iri}


def _set(target: Dict[str, Any], key: str, value: Any) -> None:
    if value not in (None, [], ""):
        target[key] = value


def _publisher(value: Any) -> Optional[Dict[str, Any]]:
    if value is None:
        return None
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        if "@id" in value and len(value) == 1:
            return {"uri": value["@id"], "identifier": _identifier_from(value["@id"])}
        return value
    if isinstance(value, str):
        if value.startswith(("http://", "https://")):
            return {"uri": value, "identifier": _identifier_from(value)}
        return {"name": value}
    return None


def _uri(iri: str) -> Optional[str]:
    return None if not iri or iri.startswith("#") else iri


# ---------------------------------------------------------------------------
# IEEE SCD -> CASE
# ---------------------------------------------------------------------------

SCD = ("scd", "")


def _first(node: Dict[str, Any], names, prefixes=SCD) -> Any:
    """The first of several property names the node has: SCD's own name first, then names older exports used."""
    for name in names:
        value = _get(node, name, prefixes)
        if value is not None:
            return value
    return None


def _language_tag(*values: Any) -> Optional[str]:
    """The @language of the first tagged rdf:langString among the values (SCD has no language property)."""
    for value in values:
        for v in value if isinstance(value, list) else [value]:
            if isinstance(v, dict) and v.get("@language"):
                return v["@language"]
    return None


def scd_to_case(doc: Dict[str, Any]) -> Dict[str, Any]:
    nodes = _graph(doc)
    frameworks = [n for n in nodes if any(t.endswith("CompetencyFramework") for t in _types(n))]
    defs = [n for n in nodes if any(t.endswith("CompetencyDefinition") for t in _types(n))]
    assocs = [n for n in nodes if any(t.endswith("ResourceAssociation") for t in _types(n))]
    if not frameworks and not defs:
        raise ValueError("No scd:CompetencyFramework or scd:CompetencyDefinition found in the input")

    fw = frameworks[0] if frameworks else {"@id": "#framework"}
    fw_iri = fw.get("@id", "#framework")
    cf_doc: Dict[str, Any] = {"identifier": _identifier_from(fw_iri, _get(fw, "identifier", SCD))}
    _set(cf_doc, "uri", _uri(fw_iri))
    _set(cf_doc, "title", _text(_get(fw, "name", SCD)))
    _set(cf_doc, "description", _text(_get(fw, "description", SCD)))
    _set(cf_doc, "language", _text(_get(fw, "language", SCD)) or _language_tag(_get(fw, "name", SCD), _get(fw, "description", SCD)))
    _set(cf_doc, "version", _text(_get(fw, "version", SCD)))
    _set(cf_doc, "lastChangeDateTime", _text(_get(fw, "dateModified", SCD)))
    _set(cf_doc, "publisher", _publisher(_get(fw, "publisher", SCD)))
    _set(cf_doc, "officialSourceURL", _text(_first(fw, ("authoritativeSource", "url"))))
    _set(cf_doc, "statusStartDate", _text(_get(fw, "startDate", SCD)))
    _set(cf_doc, "statusEndDate", _text(_get(fw, "endDate", SCD)))

    ident_by_iri: Dict[str, str] = {}
    items = []
    for n in defs:
        iri = n.get("@id", "")
        item: Dict[str, Any] = {"identifier": _identifier_from(iri, _get(n, "identifier", SCD))}
        ident_by_iri[iri] = item["identifier"]
        _set(item, "uri", _uri(iri))
        statement = _first(n, ("competencyStatement", "statement"))
        name = _first(n, ("name", "abbreviatedStatement"))
        _set(item, "fullStatement", _text(statement))
        _set(item, "abbreviatedStatement", _text(name))
        _set(item, "alternativeLabel", _texts(_get(n, "alternativeLabel", SCD)))
        _set(item, "conceptKeywords", _texts(_get(n, "conceptKeyword", SCD)))
        _set(item, "hierarchyCode", _text(_get(n, "hierarchyCode", SCD)))
        _set(item, "humanCodingScheme", _text(_first(n, ("referenceCode", "humanCodingScheme"))))
        _set(item, "CFItemType", _text(_first(n, ("typeLabel", "competencyCategory"))))
        type_iri = _refs(_get(n, "type", SCD))
        if type_iri:
            item["CFItemTypeURI"] = {"identifier": _identifier_from(type_iri[0]), "uri": type_iri[0], "title": item.get("CFItemType", "")}
        _set(item, "statusStartDate", _text(_get(n, "startDate", SCD)))
        _set(item, "statusEndDate", _text(_get(n, "endDate", SCD)))
        _set(item, "language", _text(_get(n, "language", SCD)) or _language_tag(statement, name))
        _set(item, "educationLevel", _texts(_get(n, "educationLevel", SCD)))
        items.append(item)

    associations = []
    for i, a in enumerate(assocs, 1):
        src = _refs(_first(a, ("source", "sourceNode")))
        dst = _refs(_first(a, ("destination", "targetNode")))
        if not src or not dst:
            continue
        rel = _text(_first(a, ("associationType", "relationType"))) or "isRelatedTo"
        iri = a.get("@id", "")
        assoc: Dict[str, Any] = {
            "identifier": _identifier_from(iri) if iri else f"assoc-{i:03d}",
            "associationType": SCD_RELATION_TO_CASE.get(rel, rel),
            "originNodeURI": _node_ref(src[0], ident_by_iri),
            "destinationNodeURI": _node_ref(dst[0], ident_by_iri),
        }
        _set(assoc, "uri", _uri(iri))
        seq = _get(a, "sequenceNumber", SCD)
        if seq is not None:
            try:
                assoc["sequenceNumber"] = int(_text(seq))
            except (TypeError, ValueError):
                pass
        _set(assoc, "lastChangeDateTime", _text(_get(a, "dateModified", SCD)))
        associations.append(assoc)

    return {"CFDocument": cf_doc, "CFItems": items, "CFAssociations": associations}


# ---------------------------------------------------------------------------
# ASN-CTDL -> CASE
# ---------------------------------------------------------------------------

ASN = ("ceasn", "asn", "")


def asn_to_case(doc: Dict[str, Any]) -> Dict[str, Any]:
    nodes = _graph(doc)
    frameworks = [n for n in nodes if any(t.endswith("CompetencyFramework") for t in _types(n))]
    comps = [n for n in nodes if any(t.split(":")[-1] == "Competency" for t in _types(n))]
    # Untyped nodes that only carry relations (e.g. {"@id", "ceasn:isChildOf"}) belong to competencies
    comp_iris = {c.get("@id") for c in comps}
    for n in nodes:
        if not _types(n) and n.get("@id") and n.get("@id") not in comp_iris:
            comps.append(n)
            comp_iris.add(n.get("@id"))
    if not frameworks and not comps:
        raise ValueError("No ceasn:CompetencyFramework or ceasn:Competency found in the input")

    fw = frameworks[0] if frameworks else {"@id": "#framework"}
    fw_iri = fw.get("@id", "#framework")
    cf_doc: Dict[str, Any] = {
        "identifier": _identifier_from(fw_iri, _get(fw, "ctid", ("ceterms",)) or _get(fw, "identifier", ASN))
    }
    _set(cf_doc, "uri", _uri(fw_iri))
    _set(cf_doc, "title", _text(_get(fw, "name", ASN)))
    _set(cf_doc, "description", _text(_get(fw, "description", ASN)))
    _set(cf_doc, "language", _text(_get(fw, "inLanguage", ASN)))
    _set(cf_doc, "version", _text(_get(fw, "versionIdentifier", ASN)))
    _set(cf_doc, "lastChangeDateTime", _text(_get(fw, "dateModified", ASN)))
    _set(cf_doc, "publisher", _publisher(_get(fw, "publisher", ASN)))
    _set(cf_doc, "officialSourceURL", _text(_get(fw, "source", ASN)))
    _set(cf_doc, "rights", _text(_get(fw, "rights", ASN)))
    _set(cf_doc, "license", _text(_get(fw, "license", ASN)))
    _set(cf_doc, "adoptionStatus", _text(_get(fw, "publicationStatusType", ASN)))
    _set(cf_doc, "notes", _text(_get(fw, "comment", ASN)))

    ident_by_iri: Dict[str, str] = {fw_iri: cf_doc["identifier"]}
    for c in comps:
        iri = c.get("@id", "")
        ident_by_iri[iri] = _identifier_from(iri, _get(c, "ctid", ("ceterms",)))

    items = []
    edges = []  # (associationType, origin_iri, dest_iri)
    for c in comps:
        iri = c.get("@id", "")
        if _types(c):
            item: Dict[str, Any] = {"identifier": ident_by_iri[iri]}
            _set(item, "uri", _uri(iri))
            _set(item, "fullStatement", _text(_get(c, "competencyText", ASN)))
            _set(item, "abbreviatedStatement", _text(_get(c, "competencyLabel", ASN)))
            _set(item, "alternativeLabel", _texts(_get(c, "altLabel", ("skos",) + ASN)))
            _set(item, "conceptKeywords", _texts(_get(c, "conceptKeyword", ASN)))
            _set(item, "humanCodingScheme", _text(_get(c, "codedNotation", ASN)))
            _set(item, "hierarchyCode", _text(_get(c, "listID", ASN)))
            _set(item, "CFItemType", _text(_get(c, "competencyCategory", ASN)))
            _set(item, "language", _text(_get(c, "inLanguage", ASN)))
            _set(item, "educationLevel", _texts(_get(c, "educationLevelType", ASN)))
            items.append(item)

        for prop, (assoc_type, this_is_origin) in ASN_RELATIONS.items():
            for target in _refs(_get(c, prop, ASN)):
                edges.append((assoc_type, iri, target) if this_is_origin else (assoc_type, target, iri))
        for target in _refs(_get(c, "related", ("skos",))):
            edges.append(("isRelatedTo", iri, target))
        # Round-trip the fallback comment this service writes for other association types
        for comment in _texts(_get(c, "comment", ASN)) or []:
            m = _COMMENT_ASSOC.match(comment)
            if m:
                edges.append((m.group(1), iri, m.group(2)))

    # Top-level children of the framework
    for target in _refs(_get(fw, "hasTopChild", ASN)):
        edges.append(("isChildOf", target, fw_iri))

    associations = []
    seen = set()
    for assoc_type, origin, dest in edges:
        key = (assoc_type, origin, dest)
        if key in seen:
            continue
        seen.add(key)
        associations.append({
            "identifier": f"assoc-{len(associations) + 1:03d}",
            "associationType": assoc_type,
            "originNodeURI": _node_ref(origin, ident_by_iri),
            "destinationNodeURI": _node_ref(dest, ident_by_iri),
        })

    return {"CFDocument": cf_doc, "CFItems": items, "CFAssociations": associations}


def to_case(doc: Dict[str, Any], source_format: str) -> Dict[str, Any]:
    if source_format == "case":
        return doc
    if source_format == "ieee_scd":
        return scd_to_case(doc)
    if source_format == "asn_ctdl":
        return asn_to_case(doc)
    raise ValueError(f"Unsupported source format: {source_format}")
