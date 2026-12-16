"""
A generic translator over an EDUcore graph: any registered standard to any other, with no per-pair code.

The graph says everything about the standards. Each one is a root with classes (HAS_CLASS), each class has properties
(HAS_PROPERTY), and a property may point to another class (REFERENCES). EDUcore maps properties to hub cards
(CEDS and CTDL): a source property and a target property linked to the same card form a path

    source property -[EXACT_MATCH|CLOSE_MATCH|...]-> hub card <-[...]- target property

and a path's score is the product of each hop's strength and confidence.

Translating a document:
  1. read: walk the input with the source standard's own model, giving objects (one per class instance) with facts
     (property, value);
  2. choose, for each object, the target class its facts map to best (for nested JSON targets, only classes the
     target's root can hold);
  3. map each fact to the best-scoring target property of that class, through a hub card;
  4. write the target's JSON or JSON-LD;
  5. report every fact: its path (properties, card, predicates, confidences), or why it was not mapped;
  6. validate (the ODITE payload-translation use case, uc:odite-payload-translation): the input against the source
     standard's required properties, the output against the target's, and that no required ("core") source value
     was lost on the way. What a standard requires comes from the graph too (CASE isRequired, SCD cardinality).

The only per-format code is FORMATS: which standard, JSON or JSON-LD, the root class and the id keys.
"""
import logging
import re
import threading
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

FORMATS: Dict[str, Dict[str, Any]] = {
    "case": {"standard": "CASE", "label": "CASE 1.1", "shape": "json", "rootClass": "case:CFPackageDType", "idKeys": ["uri", "identifier"]},
    "ieee_scd": {"standard": "SCD", "label": "IEEE SCD (1484.20.3)", "shape": "jsonld", "keyStyle": "name"},
    "asn_ctdl": {
        "standard": "CTDLASN", "label": "CTDL-ASN", "shape": "jsonld", "keyStyle": "curie",
        "prefixes": {"ceasn": "https://purl.org/ctdlasn/terms/", "asn": "http://purl.org/ASN/schema/core/",
                     "skos": "http://www.w3.org/2004/02/skos/core#", "ceterms": "https://purl.org/ctdl/terms/"},
    },
}



class TranslationRequestError(ValueError):
    """A request the translator cannot act on at all (ODITE step 2): the HTTP layer answers it with `status`."""

    def __init__(self, message: str, status: int = 400, code: str = "invalid-request", **details):
        super().__init__(message)
        self.status, self.code, self.details = status, code, details


# ---------- choosing the target from an Accept header (ODITE step 1) ----------
# A client names the target standard either with a vendor media type, application/vnd.educore.<format>+json, or with
# a profile parameter on any JSON media type: application/ld+json; profile="asn_ctdl". The profile may be the format
# key, its label ("CASE 1.1") or the standard's graph name ("CTDLASN"). A bare JSON type names no standard.
GENERIC_MEDIA_TYPES = {"*/*", "application/*", "application/json", "application/ld+json", "application/problem+json"}


def _format_key(name: str) -> Optional[str]:
    wanted = _normal(name)
    for key, fmt in FORMATS.items():
        if wanted in (_normal(key), _normal(fmt["label"]), _normal(fmt["standard"])):
            return key
    return None


def target_from_accept(accept: Optional[str]) -> Optional[str]:
    """The format an Accept header asks for, or None if it names none. Raises 406 if it names only unknown ones."""
    if not accept or not accept.strip():
        return None
    unknown = []
    ranges = []
    for position, part in enumerate(accept.split(",")):
        fields = [f.strip() for f in part.split(";")]
        media = fields[0].lower()
        params = {}
        for field in fields[1:]:
            if "=" in field:
                name, value = field.split("=", 1)
                params[name.strip().lower()] = value.strip().strip('"')
        try:
            quality = float(params.get("q", "1"))
        except ValueError:
            quality = 1.0
        ranges.append((quality, position, media, params))
    for quality, _, media, params in sorted(ranges, key=lambda r: (-r[0], r[1])):
        if quality <= 0:
            continue
        named = params.get("profile")
        vendor = re.match(r"^application/vnd\.educore\.([a-z0-9_.-]+)\+(?:ld\+)?json$", media)
        if vendor:
            named = vendor.group(1)
        if named:
            key = _format_key(named)
            if key:
                return key
            unknown.append(named)
        elif media not in GENERIC_MEDIA_TYPES:
            unknown.append(media)
    if unknown:
        raise TranslationRequestError(
            f"The Accept header asks for {', '.join(unknown)}, which this service cannot produce",
            status=406, code="not-acceptable", accepted=media_types())
    return None


def media_types() -> Dict[str, List[str]]:
    """For each format, the Accept values that select it."""
    return {key: [f"application/vnd.educore.{key}+json",
                  f'application/{"ld+json" if fmt["shape"] == "jsonld" else "json"}; profile="{key}"']
            for key, fmt in FORMATS.items()}


def content_type(target_key: str) -> str:
    return "application/ld+json" if FORMATS[target_key]["shape"] == "jsonld" else "application/json"


# How much a hop's predicate keeps of the meaning (SKOS mapping predicates).
PREDICATE_STRENGTH = {"EXACT_MATCH": 1.0, "CLOSE_MATCH": 0.8, "NARROW_MATCH": 0.6, "BROAD_MATCH": 0.6, "RELATED_MATCH": 0.4,
                      # a person's direct-copy rule (a :TranslatorRule, for a pair no hub card links); a fallback rule
                      # applies only when nothing better writes that property
                      "RULE": 1.0, "RULE_FALLBACK": 0.5}
# Classes that only point at something else (CASE LinkURIDType, LinkGenURIDType): their value is the reference itself.
LINK_PROPERTY_NAMES = {"title", "identifier", "uri", "targetType"}
LANGUAGE_TAG = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{1,8})*$")
# Paths scoring below this carry too little of the meaning to write (e.g. two broad matches through a generic
# "Description" card). They are reported, not used. Overridable per request.
DEFAULT_MIN_SCORE = 0.3

MODEL_QUERY_CLASSES = """
MATCH (r:ForgedNode {role:'DmeStandardRoot'})-[:HAS_CLASS]->(c:ForgedNode {role:'DmeClass'})
WHERE r._source IN $standards
RETURN c._source AS standard, c.stableId AS id, c.name AS name, c.termIri AS termIri
"""
MODEL_QUERY_PROPERTIES = """
MATCH (c:ForgedNode {role:'DmeClass'})-[:HAS_PROPERTY]->(p:ForgedNode {role:'DmeProperty'})
WHERE c._source IN $standards
OPTIONAL MATCH (p)-[:REFERENCES]->(t:ForgedNode {role:'DmeClass'})
RETURN c.stableId AS classId, p.stableId AS id, p.name AS name, p.dataType AS dataType, p.termIri AS termIri,
       p.isRequired AS isRequired, p.cardinality AS cardinality, collect(DISTINCT t.stableId) AS refs
"""
MODEL_QUERY_PATHS = """
MATCH (p:ForgedNode {role:'DmeProperty'})-[m1]->(h:HubReference)<-[m2]-(q:ForgedNode {role:'DmeProperty'})
WHERE p._source IN $standards AND q._source IN $standards AND p._source <> q._source
  AND m1.mappingSource IS NOT NULL AND m2.mappingSource IS NOT NULL
RETURN p.stableId AS source, q.stableId AS target, q._source AS targetStandard,
       h.stableId AS card, h.hubName AS hub, coalesce(h.name, h.propertyName) AS cardName, h.domainName AS cardDomain,
       type(m1) AS hop1, m1.mappingSource AS hop1Source, coalesce(m1.mappingConfidence, 1.0) AS hop1Confidence,
       type(m2) AS hop2, m2.mappingSource AS hop2Source, coalesce(m2.mappingConfidence, 1.0) AS hop2Confidence
"""

# Direct-copy rules (ODITE step 3: "transformation rules when applicable"): authored :TranslatorRule nodes, kept apart
# from EDUcore's own mappings, for fields that have no hub card (e.g. CASE lastChangeDateTime <-> ceasn:dateModified).
# A direct copy reads the same both ways, so each rule gives a path in each direction.
MODEL_QUERY_RULES = """
MATCH (t:TranslatorRule {kind:'direct'})-[:READS]->(p:ForgedNode {role:'DmeProperty'}),
      (t)-[:WRITES]->(q:ForgedNode {role:'DmeProperty'})
WHERE p._source IN $standards AND q._source IN $standards AND p._source <> q._source
RETURN DISTINCT p.stableId AS a, p._source AS aStandard, q.stableId AS b, q._source AS bStandard,
       t.ruleId AS rule, t.translator AS translator, coalesce(t.precedence, 'normal') AS precedence, t.note AS note
"""


def _rule_paths(rules) -> List[Dict[str, Any]]:
    paths = []
    for row in rules or []:
        hop = "RULE_FALLBACK" if row["precedence"] == "fallback" else "RULE"
        for source, target, target_standard in ((row["a"], row["b"], row["bStandard"]), (row["b"], row["a"], row["aStandard"])):
            paths.append({"source": source, "target": target, "targetStandard": target_standard,
                          "card": f"rule:{row['translator']}/{row['rule']}", "hub": "TranslatorRule", "cardName": row.get("note") or row["rule"],
                          "cardDomain": None, "hop1": hop, "hop1Source": row["translator"], "hop1Confidence": 1.0,
                          "hop2": "RULE", "hop2Source": row["translator"], "hop2Confidence": 1.0})
    return paths


class GraphModel:
    """The registered standards' classes, properties and hub paths, read once from the graph."""

    def __init__(self, classes, properties, paths, url, rules=None):
        self.url = url
        self.classes: Dict[str, Dict[str, Any]] = {}
        self.properties: Dict[str, Dict[str, Any]] = {}
        self.class_ids_by_standard: Dict[str, List[str]] = defaultdict(list)
        # Properties each class requires, as the graph records it: CASE isRequired, SCD cardinality 1 or 1..*.
        # CTDL-ASN (RDF, open world) records none.
        self.required: Dict[str, set] = defaultdict(set)
        for row in classes:
            self.classes[row["id"]] = {**row, "props": {}, "propIds": set()}
            self.class_ids_by_standard[row["standard"]].append(row["id"])
        for row in properties:
            cls = self.classes.get(row["classId"])
            if not cls:
                continue
            prop = self.properties.setdefault(row["id"], {"id": row["id"], "name": row["name"], "dataType": row["dataType"],
                                                          "termIri": row["termIri"], "classes": set(), "refs": []})
            prop["classes"].add(row["classId"])
            prop["refs"] = sorted(set(prop["refs"]) | set(row["refs"]))
            cls["props"][row["name"]] = row["id"]
            cls["propIds"].add(row["id"])
            if row.get("isRequired") is True or str(row.get("cardinality") or "").startswith("1"):
                self.required[row["classId"]].add(row["id"])
        self.paths: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
        for row in list(paths) + _rule_paths(rules):
            score = (PREDICATE_STRENGTH.get(row["hop1"], 0.3) * row["hop1Confidence"]
                     * PREDICATE_STRENGTH.get(row["hop2"], 0.3) * row["hop2Confidence"])
            self.paths[(row["source"], row["targetStandard"])].append({**row, "score": round(score, 4)})
        for options in self.paths.values():
            options.sort(key=lambda path: -path["score"])

    # ---------- lookups ----------
    def class_in(self, standard: str, ref: Optional[str]) -> Optional[str]:
        """A class of `standard` from a CURIE, a name or an IRI."""
        if not ref:
            return None
        if ref in self.classes and self.classes[ref]["standard"] == standard:
            return ref
        local = re.split(r"[:/#]", ref)[-1]
        for class_id in self.class_ids_by_standard[standard]:
            cls = self.classes[class_id]
            if cls["name"] == local or cls.get("termIri") == ref or class_id.split(":")[-1] == local:
                return class_id
        return None

    def property_of(self, class_id: str, key: str) -> Optional[str]:
        cls = self.classes[class_id]
        if key in cls["propIds"]:
            return key
        local = re.split(r"[:/#]", key)[-1]
        return cls["props"].get(key) or cls["props"].get(local)

    def is_link_class(self, class_id: str) -> bool:
        names = set(self.classes[class_id]["props"])
        return bool(names) and names <= LINK_PROPERTY_NAMES

    def placement(self, fmt: Dict[str, Any]) -> Dict[str, List[str]]:
        """For a nested JSON target: the property path from its root class to every class it can hold."""
        root = fmt["rootClass"]
        paths, queue = {root: []}, [root]
        while queue:
            class_id = queue.pop(0)
            for prop_id in sorted(self.classes[class_id]["propIds"]):
                for ref in self.properties[prop_id]["refs"]:
                    if ref in self.classes and ref not in paths and not self.is_link_class(ref):
                        paths[ref] = paths[class_id] + [prop_id]
                        queue.append(ref)
        return paths

    def pair_counts(self) -> Dict[str, Dict[str, int]]:
        counts: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for (source, target_standard), options in self.paths.items():
            source_standard = next((self.classes[c]["standard"] for c in self.properties.get(source, {}).get("classes", [])), None)
            if source_standard:
                counts[source_standard][target_standard] += 1
        return {s: dict(t) for s, t in counts.items()}


_lock = threading.Lock()
_cache: Dict[str, Any] = {"model": None, "error": None, "loaded": False}


def load_model(force: bool = False) -> Optional[GraphModel]:
    import graph_mappings  # same connection settings (NEO4J_URL, NEO4J_USER, NEO4J_PASSWORD)
    import os

    with _lock:
        if _cache["loaded"] and not force:
            return _cache["model"]
        _cache.update(loaded=True, model=None, error=None)
        url = os.environ.get("NEO4J_URL")
        if not url:
            _cache["error"] = "NEO4J_URL is not set"
            return None
        try:
            from neo4j import GraphDatabase

            standards = [fmt["standard"] for fmt in FORMATS.values()]
            auth = (os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", ""))
            with GraphDatabase.driver(url, auth=auth) as driver:
                rows = {}
                for key, query in (("classes", MODEL_QUERY_CLASSES), ("properties", MODEL_QUERY_PROPERTIES), ("paths", MODEL_QUERY_PATHS), ("rules", MODEL_QUERY_RULES)):
                    records, _, _ = driver.execute_query(query, standards=standards)
                    rows[key] = [r.data() for r in records]
            model = GraphModel(rows["classes"], rows["properties"], rows["paths"], url, rows["rules"])
            missing = [s for s in standards if not model.class_ids_by_standard.get(s)]
            if missing:
                logger.warning(f"Generic translator: no classes in the graph for {missing}")
            _cache["model"] = model
            logger.info(f"Generic translator: {len(model.classes)} classes, {len(model.properties)} properties, "
                        f"{sum(len(v) for v in model.paths.values())} hub paths from {url}")
            return model
        except Exception as error:
            _cache["error"] = f"{type(error).__name__}: {error}"
            logger.warning(f"Generic translator model not loaded: {_cache['error']}")
            return None


def status() -> Dict[str, Any]:
    model = load_model()
    formats = {key: {"label": fmt["label"], "standard": fmt["standard"]} for key, fmt in FORMATS.items()}
    if not model:
        return {"available": False, "reason": _cache["error"], "formats": formats}
    for key, fmt in FORMATS.items():
        formats[key]["classes"] = len(model.class_ids_by_standard.get(fmt["standard"], []))
    counts = model.pair_counts()
    pairs = {s: {t: counts.get(FORMATS[s]["standard"], {}).get(FORMATS[t]["standard"], 0) for t in FORMATS if t != s} for s in FORMATS}
    return {"available": True, "url": model.url, "formats": formats, "mappedPropertiesByPair": pairs}


# ======================================================================================================
# 1. read
# ======================================================================================================
class SourceObject:
    def __init__(self, class_id: str, object_id: str, path: str):
        self.class_id, self.id, self.path = class_id, object_id, path
        self.facts: List[Dict[str, Any]] = []


def detect_format(document: Dict[str, Any]) -> Optional[str]:
    types = document.get("type") or document.get("@type") or []
    types = [types] if isinstance(types, str) else types
    context = str(document.get("@context", ""))
    if "CFDocument" in document or "CFItems" in document:
        return "case"
    if "ctdlasn" in context or any(str(n.get("@type", "")).startswith("ceasn:") for n in document.get("@graph", []) if isinstance(n, dict)):
        return "asn_ctdl"
    if "scd" in context.lower() or "skill-credential" in context:
        return "ieee_scd"
    return None


def _reference_value(value: Any) -> Any:
    if isinstance(value, dict):
        return value.get("uri") or value.get("@id") or value.get("id") or value.get("identifier")
    return value


def read(model: GraphModel, fmt_key: str, document: Dict[str, Any]) -> List[SourceObject]:
    fmt = FORMATS[fmt_key]
    objects: List[SourceObject] = []
    counter = defaultdict(int)

    def new_object(class_id: str, data: Dict[str, Any], path: str) -> SourceObject:
        object_id = next((str(data[k]) for k in fmt.get("idKeys", ["@id", "id"]) if data.get(k)), None)
        if not object_id:
            counter[class_id] += 1
            object_id = f"_:{model.classes[class_id]['name']}{counter[class_id]}"
        obj = SourceObject(class_id, object_id, path)
        objects.append(obj)
        return obj

    def walk_json(data: Dict[str, Any], class_id: str, path: str) -> SourceObject:
        obj = new_object(class_id, data, path)
        for key, value in data.items():
            if value is None or value == [] or value == "":
                continue
            prop_id = model.property_of(class_id, key)
            if not prop_id:
                obj.facts.append({"key": key, "propertyId": None, "value": value})
                continue
            refs = [r for r in model.properties[prop_id]["refs"] if r in model.classes]
            items = value if isinstance(value, list) else [value]
            if refs and all(isinstance(i, dict) for i in items):
                target = refs[0]
                if model.is_link_class(target):
                    refs_out = [_reference_value(i) for i in items]
                    obj.facts.append({"key": key, "propertyId": prop_id, "value": refs_out if isinstance(value, list) else refs_out[0], "isReference": True})
                else:
                    child_ids = [walk_json(i, target, f"{path}.{key}").id for i in items]
                    obj.facts.append({"key": key, "propertyId": prop_id, "value": child_ids if isinstance(value, list) else child_ids[0],
                                      "isReference": True, "nested": True})
            else:
                obj.facts.append({"key": key, "propertyId": prop_id, "value": value})
        return obj

    def walk_jsonld(node: Dict[str, Any], path: str) -> Optional[SourceObject]:
        types = node.get("@type") or node.get("type") or []
        types = [types] if isinstance(types, str) else types
        class_id = next((c for c in (model.class_in(fmt["standard"], t) for t in types) if c), None)
        if not class_id:
            return None
        obj = SourceObject(class_id, str(node.get("@id") or node.get("id") or f"_:{class_id}"), path)
        objects.append(obj)
        for key, value in node.items():
            if key in ("@id", "@type", "@context", "id", "type"):
                continue
            prop_id = model.property_of(class_id, key)
            if not prop_id:
                obj.facts.append({"key": key, "propertyId": None, "value": value})
                continue
            items = value if isinstance(value, list) else [value]
            if all(isinstance(i, dict) and ("@id" in i or "@type" in i) for i in items):
                ids = []
                for item in items:
                    if "@type" in item:
                        child = walk_jsonld(item, f"{path}.{key}")
                        ids.append(child.id if child else item.get("@id"))
                    else:
                        ids.append(item["@id"])
                obj.facts.append({"key": key, "propertyId": prop_id, "value": ids if isinstance(value, list) else ids[0], "isReference": True})
            elif isinstance(value, dict) and value and all(LANGUAGE_TAG.match(k) for k in value):  # a language map, e.g. {"en-US": "..."}
                obj.facts.append({"key": key, "propertyId": prop_id, "value": next(iter(value.values()), None)})
            else:
                obj.facts.append({"key": key, "propertyId": prop_id, "value": value})
        return obj

    if fmt["shape"] == "json":
        walk_json(document, fmt["rootClass"], "$")
    else:
        nodes = document.get("@graph") if isinstance(document.get("@graph"), list) else [document]
        for index, node in enumerate(nodes):
            if isinstance(node, dict):
                walk_jsonld(node, f"$.@graph[{index}]")
    return objects


# ======================================================================================================
# 2-3. choose classes and map facts
# ======================================================================================================
def _normal(text: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


# A path whose hub card belongs to a domain named like the target class (CEDS "Competency Framework" and
# ceasn:CompetencyFramework) is better evidence for that class; it breaks ties between classes that share properties.
DOMAIN_MATCH_BONUS = 1.5


def _choose_class(model, obj, target_standard, allowed_classes, id_keys, min_score) -> Tuple[Optional[str], Dict[str, float]]:
    totals: Dict[str, float] = defaultdict(float)
    for fact in obj.facts:
        if not fact["propertyId"] or fact["key"] in id_keys:  # ids say nothing about which class this is
            continue
        best_per_class: Dict[str, float] = {}
        for path in model.paths.get((fact["propertyId"], target_standard), []):
            if path["score"] < min_score:
                continue
            for class_id in model.properties[path["target"]]["classes"]:
                if allowed_classes is None or class_id in allowed_classes:
                    score = path["score"]
                    if path.get("cardDomain") and _normal(path["cardDomain"]) == _normal(model.classes[class_id]["name"]):
                        score *= DOMAIN_MATCH_BONUS
                    best_per_class[class_id] = max(best_per_class.get(class_id, 0), score)
        for class_id, score in best_per_class.items():
            totals[class_id] += score
    if not totals:
        return None, {}
    chosen = max(totals, key=lambda c: (totals[c], len(model.classes[c]["propIds"])))
    return chosen, {c: round(v, 3) for c, v in sorted(totals.items(), key=lambda kv: -kv[1])[:5]}


def _is_container(obj) -> bool:
    """An object whose only content is other nested objects (a CASE CFPackage): its children are translated instead."""
    known = [f for f in obj.facts if f["propertyId"]]
    return bool(known) and all(f.get("nested") for f in known)


def _path_report(path):
    return {"sourceProperty": path["source"], "hub": path["hub"], "card": path["card"], "cardName": path["cardName"],
            "targetProperty": path["target"], "hops": [
                {"predicate": path["hop1"], "mappingSource": path["hop1Source"], "confidence": path["hop1Confidence"]},
                {"predicate": path["hop2"], "mappingSource": path["hop2Source"], "confidence": path["hop2Confidence"]}],
            "score": path["score"]}


def translate(model: GraphModel, document: Dict[str, Any], source_key: str, target_key: str,
              min_score: float = DEFAULT_MIN_SCORE) -> Dict[str, Any]:
    if not isinstance(document, dict):
        raise TranslationRequestError("The payload must be a JSON object", code="not-an-object")
    if target_key not in FORMATS:
        raise TranslationRequestError(f"Unknown target format '{target_key}'; use one of {list(FORMATS)}", code="unknown-target")
    if source_key == "auto":
        detected = detect_format(document)
        if not detected:
            raise TranslationRequestError(f"Could not tell which standard the payload is in; give source_format, one of {list(FORMATS)}",
                                          code="unknown-source")
        source_key = detected
    if source_key not in FORMATS:
        raise TranslationRequestError(f"Unknown source format '{source_key}'; use one of {list(FORMATS)}", code="unknown-source")
    source, target = FORMATS[source_key], FORMATS[target_key]
    _check_shape(model, source_key, document)
    objects = read(model, source_key, document)
    if not objects:
        raise TranslationRequestError(f"The payload holds no {source['label']} object: no node has a {source['label']} @type",
                                      code="no-source-objects")
    issues: List[Dict[str, Any]] = _validate_source(model, source_key, objects)
    placement = model.placement(target) if target["shape"] == "json" else None
    allowed = set(placement) if placement is not None else None
    source_id_keys = set(source.get("idKeys", ["@id", "id"]))

    translated, report_objects = [], []
    for obj in objects:
        if _is_container(obj):
            report_objects.append({"sourceId": obj.id, "sourceClass": obj.class_id, "sourcePath": obj.path, "targetClass": None,
                                   "status": "container: its nested objects are translated one by one", "fields": []})
            continue
        chosen, candidates = _choose_class(model, obj, target["standard"], allowed, source_id_keys, min_score)
        entry = {"sourceId": obj.id, "sourceClass": obj.class_id, "sourcePath": obj.path, "targetClass": chosen,
                 "classCandidates": candidates, "fields": []}
        report_objects.append(entry)
        if not chosen:
            entry["status"] = "no target class: none of this object's fields reaches the target through a hub card"
            for fact in obj.facts:
                entry["fields"].append({"key": fact["key"], "sourceProperty": fact["propertyId"], "status": "skipped (object not mapped)"})
            issues.append(_issue("error", "object-not-mapped", obj.path, obj.id,
                                 f"No {target['label']} class receives this {model.classes[obj.class_id]['name']}; it is left out"))
            continue
        values: Dict[str, Any] = {}
        for fact in obj.facts:
            field = {"key": fact["key"], "sourceProperty": fact["propertyId"], "value": _preview(fact["value"])}
            entry["fields"].append(field)
            if fact["key"] in source_id_keys:
                field.update(status="identity", note="carried as the target object's id")
                continue
            if not fact["propertyId"]:
                field["status"] = "not in the source standard"
                issues.append(_issue("warning", "unknown-field", obj.path, obj.id,
                                     f"'{fact['key']}' is not a {source['label']} property of {model.classes[obj.class_id]['name']}; it is left out",
                                     key=fact["key"]))
                continue
            all_options = model.paths.get((fact["propertyId"], target["standard"]), [])
            options = [p for p in all_options if p["score"] >= min_score]
            in_class = [p for p in options if chosen in model.properties[p["target"]]["classes"]]
            if not in_class:
                if all_options and not options:
                    field.update(status="below the minimum score", bestScore=all_options[0]["score"],
                                 elsewhere=sorted({p["target"] for p in all_options})[:5])
                else:
                    field["status"] = "no hub path" if not options else "no hub path into the chosen class"
                    if options:
                        field["elsewhere"] = sorted({p["target"] for p in options})[:5]
                if fact["propertyId"] in model.required.get(obj.class_id, ()) and not fact.get("nested"):
                    issues.append(_issue("error", "core-data-lost", obj.path, obj.id,
                                         f"'{fact['key']}' is required by {source['label']} but has no path into {target['label']} "
                                         f"({field['status']}); its value would be lost", key=fact["key"], property=fact["propertyId"]))
                continue
            best = in_class[0]
            field.update(status="mapped", path=_path_report(best), alternatives=len(in_class) - 1)
            target_prop = best["target"]
            value = fact["value"]
            if target_prop in values and values[target_prop] != value:
                existing = values[target_prop] if isinstance(values[target_prop], list) else [values[target_prop]]
                for item in value if isinstance(value, list) else [value]:
                    if item not in existing:
                        existing.append(item)
                values[target_prop] = existing
            else:
                values[target_prop] = value
            if fact.get("isReference"):
                values.setdefault("__references__", set()).add(target_prop)
        translated.append({"id": obj.id, "classId": chosen, "values": values})

    output, write_notes = _write(model, target_key, translated, placement)
    for note in write_notes:
        issues.append(_issue("error", "object-not-written", "$", note.split(":")[0], note))
    issues += _validate_target(model, target_key, translated, output)
    errors = [i for i in issues if i["level"] == "error"]
    warnings = [i for i in issues if i["level"] == "warning"]
    mapped = sum(1 for o in report_objects for f in o["fields"] if f.get("status") == "mapped")
    total = sum(1 for o in report_objects for f in o["fields"] if f.get("status") != "identity")
    containers = sum(1 for o in report_objects if str(o.get("status", "")).startswith("container"))
    return {
        "document": output,
        "report": {
            "source": source_key, "target": target_key, "engine": "educore-generic", "graph": model.url, "minScore": min_score,
            "summary": {"objects": len(objects) - containers, "objectsMapped": len(translated), "fieldsMapped": mapped, "fieldsTotal": total},
            "notes": write_notes, "objects": report_objects,
            "validation": {"valid": not errors, "errors": errors, "warnings": warnings,
                           "checks": "input against the source's required properties; every required source value mapped; "
                                     "output against the target's required properties (requirements as the EDUcore graph records them)"},
        },
    }


# ======================================================================================================
# 6. validate
# ======================================================================================================
def _issue(level: str, code: str, path: str, object_id: str, message: str, **extra) -> Dict[str, Any]:
    return {"level": level, "code": code, "path": path, "objectId": object_id, "message": message, **extra}


def _check_shape(model: GraphModel, source_key: str, document: Dict[str, Any]) -> None:
    """A payload that is plainly not the declared standard is refused before anything is read."""
    fmt = FORMATS[source_key]
    if fmt["shape"] == "json":
        known = [k for k in document if model.property_of(fmt["rootClass"], k)]
        if not known:
            root = model.classes[fmt["rootClass"]]["name"]
            raise TranslationRequestError(
                f"The payload is not a {fmt['label']} {root}: none of its keys ({', '.join(list(document)[:8]) or 'none'}) is a {root} property",
                code="wrong-shape")
    elif not isinstance(document.get("@graph"), list) and not (document.get("@type") or document.get("type")):
        raise TranslationRequestError(f"A {fmt['label']} payload is JSON-LD: it needs an @graph list or a typed node", code="wrong-shape")


def _satisfied_by_id(model: GraphModel, prop_id: str, object_id: str, id_keys) -> bool:
    name = model.properties[prop_id]["name"]
    return (name in id_keys or name in ("id", "@id")) and bool(object_id) and not str(object_id).startswith("_:")


def _validate_source(model: GraphModel, source_key: str, objects: List[SourceObject]) -> List[Dict[str, Any]]:
    fmt = FORMATS[source_key]
    id_keys = set(fmt.get("idKeys", ["@id", "id"]))
    issues = []
    for obj in objects:
        present = {f["propertyId"] for f in obj.facts if f["propertyId"]}
        for prop_id in sorted(model.required.get(obj.class_id, ())):
            if prop_id not in present and not _satisfied_by_id(model, prop_id, obj.id, id_keys):
                name = model.properties[prop_id]["name"]
                issues.append(_issue("error", "source-required-missing", obj.path, obj.id,
                                     f"{fmt['label']} requires '{name}' on {model.classes[obj.class_id]['name']}; the payload has none",
                                     key=name, property=prop_id))
    return issues


def _validate_target(model: GraphModel, target_key: str, translated: List[Dict[str, Any]], output: Dict[str, Any]) -> List[Dict[str, Any]]:
    fmt = FORMATS[target_key]
    id_keys = set(fmt.get("idKeys", ["@id", "id"]))
    issues = []
    for item in translated:
        for prop_id in sorted(model.required.get(item["classId"], ())):
            if prop_id not in item["values"] and not _satisfied_by_id(model, prop_id, item["id"], id_keys):
                name = model.properties[prop_id]["name"]
                issues.append(_issue("error", "target-required-missing", "$", item["id"],
                                     f"{fmt['label']} requires '{name}' on {model.classes[item['classId']]['name']}; nothing in the source maps to it",
                                     key=name, property=prop_id))
    if fmt["shape"] == "json":
        for prop_id in sorted(model.required.get(fmt["rootClass"], ())):
            name = model.properties[prop_id]["name"]
            if name not in output:
                issues.append(_issue("error", "target-required-missing", "$", "(root)",
                                     f"{fmt['label']} requires '{name}' on {model.classes[fmt['rootClass']]['name']}; the output has none",
                                     key=name, property=prop_id))
    return issues


def _preview(value: Any) -> Any:
    text = value if isinstance(value, str) else None
    return (text[:120] + "…") if text and len(text) > 120 else value


# ======================================================================================================
# 4. write
# ======================================================================================================
def _write(model: GraphModel, target_key: str, translated: List[Dict[str, Any]], placement) -> Tuple[Dict[str, Any], List[str]]:
    fmt = FORMATS[target_key]
    notes: List[str] = []
    if fmt["shape"] == "jsonld":
        context: Dict[str, Any] = dict(fmt.get("prefixes", {}))
        graph = []
        for item in translated:
            cls = model.classes[item["classId"]]
            references = item["values"].get("__references__", set())
            if fmt.get("keyStyle") == "name":
                type_key = cls["name"]
                if cls.get("termIri"):
                    context[type_key] = cls["termIri"]
            else:
                type_key = item["classId"]
            node = {"@id": item["id"], "@type": type_key}
            for prop_id, value in item["values"].items():
                if prop_id == "__references__":
                    continue
                prop = model.properties[prop_id]
                if fmt.get("keyStyle") == "name":
                    key = prop["name"]
                    if prop.get("termIri"):
                        context[key] = {"@id": prop["termIri"], "@type": "@id"} if prop_id in references else prop["termIri"]
                else:
                    key = prop_id
                if prop_id in references and fmt.get("keyStyle") != "name":
                    value = [{"@id": v} for v in value] if isinstance(value, list) else {"@id": value}
                node[key] = value
            graph.append(node)
        return {"@context": context, "@graph": graph}, notes

    # nested JSON: place each object at its class's path from the root
    root: Dict[str, Any] = {}
    id_keys = fmt.get("idKeys", ["id"])
    for item in translated:
        path = placement.get(item["classId"], [])
        obj = _json_object(model, item, id_keys)
        if not path:  # the root class itself
            root.update({k: v for k, v in obj.items() if k not in root})
            continue
        container = root
        for prop_id in path[:-1]:
            key = model.properties[prop_id]["name"]
            container = container.setdefault(key, {})
        last = model.properties[path[-1]]
        if last.get("dataType") == "array":
            container.setdefault(last["name"], []).append(obj)
        elif last["name"] in container:
            notes.append(f"{item['id']}: only one {model.classes[item['classId']]['name']} fits at {last['name']}; not written")
        else:
            container[last["name"]] = obj
    return root, notes


def _json_object(model: GraphModel, item: Dict[str, Any], id_keys: List[str]) -> Dict[str, Any]:
    obj: Dict[str, Any] = {}
    object_id = item["id"]
    if not object_id.startswith("_:"):
        for key in id_keys:
            if key == "identifier":
                obj[key] = re.split(r"[/#]", object_id.rstrip("/"))[-1]
            elif key in ("uri", "id") and re.match(r"^[a-z][a-z0-9+.-]*:", object_id):
                obj[key] = object_id
            elif key not in ("uri",):
                obj[key] = object_id
    references = item["values"].get("__references__", set())
    for prop_id, value in item["values"].items():
        if prop_id == "__references__":
            continue
        prop = model.properties[prop_id]
        link = next((r for r in prop["refs"] if r in model.classes and model.is_link_class(r)), None)
        if prop_id in references and link:
            def as_link(v):
                return {"identifier": re.split(r"[/#]", str(v).rstrip("/"))[-1], "uri": v}
            value = [as_link(v) for v in value] if isinstance(value, list) else as_link(value)
        elif prop.get("dataType") == "array" and not isinstance(value, list):
            value = [value]
        elif prop.get("dataType") == "string" and isinstance(value, list):
            value = value[0] if len(value) == 1 else "; ".join(map(str, value))
        obj[prop["name"]] = value
    return obj
