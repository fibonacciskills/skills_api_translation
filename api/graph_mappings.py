"""
CASE -> CTDL-ASN field mappings read from a Neo4j graph (EDUcore shape) instead of the code.

The graph holds what educore/case_ctdlasn_mappings.cypher writes:
  * hub edges: a CASE property and a CTDL-ASN property attached to the SAME CEDS hub card,
    each edge tagged mappingSource 'case-asn-translator' (query 3b in that script);
  * :TranslatorRule nodes for what a hub card cannot say: @id identity, fields with no CEDS
    card, and association types (with which end is the subject).

Turned on by NEO4J_URL (e.g. bolt://localhost:7687) with NEO4J_USER and NEO4J_PASSWORD. Without NEO4J_URL,
or if the graph cannot be read, the same rows come from api/educore_snapshot.json (see educore_snapshot.py),
which is how a host that cannot reach the graph, such as Vercel, still gets them. With neither, current()
returns None and the app keeps its built-in mapping.
"""
import logging
import os
import threading
from contextvars import ContextVar
from typing import Any, Dict, List, Optional

import educore_snapshot

logger = logging.getLogger(__name__)

TRANSLATOR_EDGE_SOURCE = "case-asn-translator"

# The translator's own lookup (case_ctdlasn_mappings.cypher, query 3b): CASE field -> CEDS card -> ASN property.
CHAIN_QUERY = """
MATCH (c:ForgedNode {_source:'CASE'})-[m1 {mappingSource:$src}]->(h:HubReference)
      <-[m2 {mappingSource:$src}]-(a:ForgedNode {_source:'CTDLASN'})
RETURN c.caseStableId AS caseField, a.stableId AS asnProperty,
       h.canonicalKey AS cedsCard, h.name AS cedsConcept, h.domainName AS cedsDomain,
       type(m1) AS caseHop, type(m2) AS asnHop, m1.translatorStatus AS status
ORDER BY caseField
"""

# The rules applied on top (query 3c).
RULE_QUERY = """
MATCH (t:TranslatorRule {translator:'case-asn'})
OPTIONAL MATCH (t)-[:READS]->(c)
OPTIONAL MATCH (t)-[:WRITES]->(a)
RETURN t.ruleId AS ruleId, t.kind AS kind, collect(DISTINCT c.caseStableId) AS reads, t.caseIds AS caseIds,
       a.stableId AS writes, t.subjectEnd AS subjectEnd, t.objectEnd AS objectEnd,
       coalesce(t.precedence, 'normal') AS precedence, t.note AS note
ORDER BY kind, ruleId
"""

# When two CASE fields write the same single-valued ASN property, the stronger source wins:
# an exact CEDS match or a normal rule, then a close match, then a fallback rule. List values merge instead.
STRENGTH = {"EXACT_MATCH": 3, "rule:normal": 3, "CLOSE_MATCH": 2, "NARROW_MATCH": 2, "BROAD_MATCH": 2, "rule:fallback": 1}

# CASE schema names that the app's request models spell differently.
FIELD_ALIASES = {"licenseURI": "license"}

_ENTITY_BY_TYPE = {
    "CFDocumentDType": "Document",
    "CFPckgDocumentDType": "Document",
    "CFItemDType": "Item",
    "CFPckgItemDType": "Item",
}


def _split_case_id(case_id: str):
    """'case:CFItemDType/fullStatement' -> ('Item', 'fullStatement'); other types -> (None, field)."""
    body = case_id[len("case:"):] if case_id.startswith("case:") else case_id
    type_name, _, field = body.partition("/")
    return _ENTITY_BY_TYPE.get(type_name), field


class GraphMapping:
    def __init__(self, chains: List[Dict[str, Any]], rules: List[Dict[str, Any]], url: str, source: str = "neo4j", live_error: Optional[str] = None):
        self.url = url
        self.source = source  # 'neo4j' (live graph) or 'snapshot' (api/educore_snapshot.json)
        self.live_error = live_error
        self.chains = chains
        self.rules = rules
        # entity -> [(field, asnProperty, how)] ; one row per field and target, Pckg duplicates folded
        self.fields: Dict[str, List[Dict[str, Any]]] = {"Document": [], "Item": []}
        seen = set()
        for row in chains:
            entity, field = _split_case_id(row["caseField"])
            key = (entity, field, row["asnProperty"])
            if entity and key not in seen:
                seen.add(key)
                self.fields[entity].append({"field": field, "asn": row["asnProperty"], "via": f"CEDS {row['cedsCard']} {row['cedsConcept']}",
                                            "status": row["status"], "strength": STRENGTH.get(row["caseHop"], 2)})
        self.associations: Dict[str, Dict[str, Any]] = {}
        for rule in rules:
            # A rule may name CASE fields that have no node in the forged CASE graph (e.g. a non-1.1 field files still send),
            # so its own caseIds list counts, not only the READS edges it could make.
            for case_id in rule.get("caseIds") or rule["reads"]:
                entity, field = _split_case_id(case_id)
                if rule["kind"] == "direct" and entity and rule["writes"]:
                    key = (entity, field, rule["writes"])
                    if key not in seen:
                        seen.add(key)
                        self.fields[entity].append({"field": field, "asn": rule["writes"], "via": f"rule {rule['ruleId']}",
                                                    "status": rule["note"], "strength": STRENGTH.get(f"rule:{rule['precedence']}", 3)})
                elif rule["kind"] == "association" and rule["writes"]:
                    assoc_type = field.rsplit("/", 1)[-1]  # .../associationType/enum/isChildOf
                    self.associations[assoc_type] = {"asn": rule["writes"], "subjectEnd": rule["subjectEnd"], "objectEnd": rule["objectEnd"], "rule": rule["ruleId"]}

    @staticmethod
    def _value(model, field: str):
        data = model.model_dump(exclude_none=True)
        if field in data:
            return data[field]
        alias = FIELD_ALIASES.get(field)
        if alias and alias in data:
            return data[alias]
        lowered = {k.lower(): k for k in data}
        if field.lower() in lowered:
            return data[lowered[field.lower()]]
        return None

    def translate_entity(self, entity: str, model, node_id: str, node_type: str) -> Dict[str, Any]:
        result: Dict[str, Any] = {"@id": node_id, "@type": node_type}
        strength_by_target: Dict[str, int] = {}
        for row in self.fields[entity]:
            if row["field"] == "identifier":
                if getattr(model, "identifier", None):
                    result[row["asn"]] = node_id  # identity rule: the @id is repeated as ceasn:identifier
                continue
            value = self._value(model, row["field"])
            if value is None or value == [] or value == "":
                continue
            target, strength = row["asn"], row.get("strength", 2)
            if target not in result:
                result[target], strength_by_target[target] = value, strength
            elif isinstance(value, list) or isinstance(result[target], list):
                existing = result[target] if isinstance(result[target], list) else [result[target]]
                for item in value if isinstance(value, list) else [value]:
                    if item not in existing:
                        existing.append(item)
                result[target] = existing
            elif strength > strength_by_target[target]:
                result[target], strength_by_target[target] = value, strength
        return result

    def association(self, association_type: str) -> Optional[Dict[str, Any]]:
        return self.associations.get(association_type)

    def summary(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "url": self.url,
            **({"liveGraph": self.live_error} if self.live_error else {}),
            "chainCount": len(self.chains),
            "ruleCount": len(self.rules),
            "fields": self.fields,
            "associations": self.associations,
            "chains": self.chains,
        }


_lock = threading.Lock()
_cached: Dict[str, Any] = {"loaded": False, "mapping": None, "error": None}


def load(force: bool = False) -> Optional[GraphMapping]:
    """Read the mappings once (or again with force=True): from Neo4j, else from the snapshot."""
    with _lock:
        if _cached["loaded"] and not force:
            return _cached["mapping"]
        _cached.update(loaded=True, mapping=None, error=None)
        try:
            rows, where, live_error = educore_snapshot.fetch(
                "graphMappings", {"chains": CHAIN_QUERY, "rules": RULE_QUERY}, src=TRANSLATOR_EDGE_SOURCE)
            chains, rules = rows["chains"], rows["rules"]
            if not chains:
                raise RuntimeError(f"no '{TRANSLATOR_EDGE_SOURCE}' chains in {where}; run educore/case_ctdlasn_mappings.cypher first")
            mapping = GraphMapping(chains, rules, where, source="snapshot" if live_error else "neo4j", live_error=live_error)
            _cached["mapping"] = mapping
            logger.info(f"Loaded {len(chains)} CASE->CEDS->CTDL-ASN chains and {len(rules)} rules from {where}")
            return mapping
        except Exception as error:  # the app must still translate without the graph
            _cached["error"] = f"{type(error).__name__}: {error}"
            logger.warning(f"Graph mappings not loaded ({_cached['error']}); using the built-in mapping")
            return None


# Per-request choice, set by the app's middleware from ?mapping=educore|static (or the X-Mapping header).
# None means the default: EDUcore when the graph is reachable, else static.
MAPPING_CHOICES = ("educore", "static")
_choice: ContextVar[Optional[str]] = ContextVar("mapping_choice", default=None)


def choose(choice: Optional[str]):
    return _choice.set(choice)


def current() -> Optional[GraphMapping]:
    """The graph mapping to use for this request, or None for the static (built-in) mapping."""
    if _choice.get() == "static":
        return None
    return load()


def source_in_use() -> str:
    return "educore" if current() else "static"


def status() -> Dict[str, Any]:
    mapping = load()
    if mapping:
        return {**mapping.summary(), "available": True, "default": "educore"}
    return {"source": "built-in", "available": False, "default": "static", "reason": _cached["error"]}
