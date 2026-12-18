"""A sample mapping loop: spec -> CEDS -> spec through EDUcore, checked against EDUcore's raw spec records,
with SSSOM rows added until every field passes.

Each round:
  1. Route. For every property of the source classes, take the best spec -> CEDS -> spec path in the EDUcore
     graph (hub cards with hubName CEDS only). A curated SSSOM row for that property replaces the route.
  2. Verify, without a model, against the raw specification each standard was forged from (the description,
     datatype or range, cardinality and owning class EDUcore keeps on every DmeProperty):
       - the target property exists in the target standard;
       - it belongs to the target class that corresponds to the source class;
       - the source and target datatypes are compatible;
       - no two source properties of one class write the same target property;
       - sssom:NoTermFound is not accepted while the target class has a required property that nothing writes
         and that this property's datatype fits (until the proposer has looked at it and declined);
       - the values in a sample document fit the target datatype once translated.
  3. Propose. Each failure goes to a proposer, which returns one SSSOM row: a property of the target class, or
     sssom:NoTermFound. It sees the raw spec text of the source property and of every candidate, and why its
     earlier proposals were rejected. The proposers are Claude (structured output, ids limited to real
     candidates) or an offline lexical heuristic.
  4. Write the SSSOM file and go again, until nothing fails or --max-rounds is reached.

The verifier never trusts the proposer: a proposed row is checked like a graph route in the next round, and a
row that fails is replaced. Rows the loop writes are marked for review (mapping_justification
semapv:UnspecifiedMatching or semapv:LexicalMatching, with mapping_tool naming the proposer); routes the graph
already gets right are written as semapv:MappingChaining rows, so the file ends as the whole crosswalk.

Usage (from the repo root, with NEO4J_URL / NEO4J_USER / NEO4J_PASSWORD set):
  python mapping_loop/sssom_loop.py --target ieee_scd --proposer heuristic
  python mapping_loop/sssom_loop.py --target asn_ctdl --proposer claude      # needs Anthropic credentials
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
import educore_translator as et  # noqa: E402

HUB = "CEDS"
NO_TERM = "sssom:NoTermFound"
CHAINED = "semapv:MappingChaining"
PREDICATES = ["skos:exactMatch", "skos:closeMatch", "skos:narrowMatch", "skos:broadMatch", "skos:relatedMatch"]
PREDICATE_OF_HOP = {"EXACT_MATCH": "skos:exactMatch", "CLOSE_MATCH": "skos:closeMatch", "NARROW_MATCH": "skos:narrowMatch",
                    "BROAD_MATCH": "skos:broadMatch", "RELATED_MATCH": "skos:relatedMatch"}

# Which target class each CASE class corresponds to. None: the target has no such class.
CLASS_MAP = {
    "SCD": {"case:CFDocumentDType": "scd:CompetencyFramework", "case:CFItemDType": "scd:CompetencyDefinition",
            "case:CFAssociationDType": "scd:ResourceAssociation", "case:CFRubricDType": "scd:Rubric",
            "case:CFRubricCriterionDType": "scd:RubricCriterion", "case:CFRubricCriterionLevelDType": "scd:RubricCriterionLevel"},
    "CTDLASN": {"case:CFDocumentDType": "ceasn:CompetencyFramework", "case:CFItemDType": "ceasn:Competency",
                "case:CFAssociationDType": None, "case:CFRubricDType": "ceasn:Rubric",
                "case:CFRubricCriterionDType": "ceasn:RubricCriterion", "case:CFRubricCriterionLevelDType": "ceasn:CriterionLevel"},
}
CURIE_MAP = {
    "case": "https://purl.imsglobal.org/spec/case/v1p1/schema/json/",
    "scd": "https://purl.ieee.org/sa/scd/",
    "ceasn": "https://purl.org/ctdlasn/terms/",
    "asn": "http://purl.org/ASN/schema/core/",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "semapv": "https://w3id.org/semapv/vocab/",
    "sssom": "https://w3id.org/sssom/",
}
COLUMNS = ["subject_id", "subject_label", "predicate_id", "object_id", "object_label", "mapping_justification",
           "confidence", "mapping_tool", "subject_source_version", "object_source_version", "comment"]

RAW_SPEC_QUERY = """
MATCH (c:ForgedNode {role:'DmeClass'})-[:HAS_PROPERTY]->(p:ForgedNode {role:'DmeProperty'})
WHERE c._source IN $standards
OPTIONAL MATCH (p)-[:REFERENCES]->(t:ForgedNode {role:'DmeClass'})
RETURN p.stableId AS id, c.stableId AS classId, p._source AS standard, p.name AS name,
       coalesce(p.termDescription, p.description) AS termDescription, p.description AS description,
       p.dataType AS dataType, p.rangeIncludes AS rangeIncludes, p.cardinality AS cardinality,
       p.isRequired AS isRequired, p.clauseRef AS clauseRef, collect(DISTINCT t.name) AS refs
"""
CARD_QUERY = "MATCH (h:HubReference) WHERE h.stableId IN $cards RETURN h.stableId AS id, h.canonicalKey AS key, h.name AS name, h.rangeDatatype AS range"
VERSION_QUERY = "MATCH (r:ForgedNode {role:'DmeStandardRoot'}) WHERE r._source IN $standards RETURN r._source AS standard, r.version AS version"


# ======================================================================================================
# raw specification records
# ======================================================================================================
class RawSpec:
    """Every property of the three standards as EDUcore forged it from the source specification."""

    def __init__(self, driver, standards: List[str]):
        rows, _, _ = driver.execute_query(RAW_SPEC_QUERY, standards=standards)
        self.props: Dict[str, Dict[str, Any]] = {}
        self.by_class: Dict[str, List[str]] = defaultdict(list)
        for row in (r.data() for r in rows):
            prop = self.props.setdefault(row["id"], {**row, "classes": set()})
            prop["classes"].add(row["classId"])
            self.by_class[row["classId"]].append(row["id"])
        rows, _, _ = driver.execute_query(VERSION_QUERY, standards=standards)
        self.version = {r["standard"]: r["version"] for r in rows}

    def family(self, prop_id: str) -> Optional[str]:
        """The datatype family the raw spec gives: text, uri, number, date, ref, or None when it gives none."""
        prop = self.props.get(prop_id)
        if not prop:
            return None
        primitive = re.search(r"Model Primitive Datatype\s*=\s*([A-Za-z]+)", prop.get("description") or "")
        if primitive:  # CASE states the primitive in its description
            p = primitive.group(1).lower()
            if p in ("datetime", "date"):
                return "date"
            if p in ("anyuri", "uri", "url"):
                return "uri"
            if p in ("uuid", "identifier"):
                return "uuid"
            if p in ("integer", "float", "decimal", "double", "number"):
                return "number"
            return "text"
        if prop.get("refs"):
            return "ref"
        rng = (prop.get("rangeIncludes") or prop.get("dataType") or "").lower()
        if not rng:
            return None
        if "decimal" in rng or "integer" in rng or rng in ("number", "integer"):
            return "number"
        if "datetime" in rng or "xsd:date" in rng:
            return "date"
        if "uri" in rng or "iri" in rng:
            return "uri"
        if "langstring" in rng or "literal" in rng or rng == "string":
            return "text"
        if rng == "array":
            return "ref"
        return "ref"  # a class name, Agent, skos:Concept, rdfs:Resource


COMPATIBLE = {("text", "text"), ("uri", "uri"), ("uri", "ref"), ("ref", "uri"), ("ref", "ref"), ("number", "number"),
              ("date", "date"), ("number", "text"), ("date", "text"), ("uuid", "uuid"), ("uuid", "text")}
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ][\d:.]+(Z|[+-]\d{2}:?\d{2})?)?$")
URI_LIKE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*:|_:)")


def value_fits(family: Optional[str], value: Any) -> bool:
    items = value if isinstance(value, list) else [value]
    for item in items:
        if family == "number" and not (isinstance(item, (int, float)) or re.fullmatch(r"-?\d+(\.\d+)?", str(item))):
            return False
        if family == "date" and not ISO_DATE.match(str(item)):
            return False
        if family in ("uri", "ref") and not URI_LIKE.match(str(item)):
            return False
    return True


# ======================================================================================================
# SSSOM file
# ======================================================================================================
def read_sssom(path: Path) -> Dict[str, Dict[str, str]]:
    if not path.exists():
        return {}
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
    return {row["subject_id"]: row for row in csv.DictReader(lines, delimiter="\t")}


def write_sssom(path: Path, rows: Dict[str, Dict[str, str]], source: str, target: str, spec: RawSpec) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    header = ["# curie_map:"] + [f"#   {k}: {v}" for k, v in CURIE_MAP.items()] + [
        f"# mapping_set_id: https://github.com/fibonacciskills/skills_api_translation/mappings/{path.name}",
        f"# mapping_set_version: \"{today}\"",
        f"# mapping_set_title: {source} to {target} through CEDS, checked against EDUcore's raw specification records",
        "# mapping_set_description: >-",
        "#   Written by mapping_loop/sssom_loop.py. Subject and object ids are EDUcore graph stableIds.",
        "#   semapv:MappingChaining rows are spec -> CEDS -> spec routes in the EDUcore graph that passed the checks;",
        "#   the comment names the CEDS element. Other rows were proposed by the loop where a route was missing or",
        "#   failed, and they replace the route. They need review before anyone relies on them.",
        f"# subject_source_version: \"{spec.version.get(source, '')}\"",
        f"# object_source_version: \"{spec.version.get(target, '')}\"",
        f"# mapping_date: \"{today}\"",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write("\n".join(header) + "\n")
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for subject in sorted(rows):
            writer.writerow(rows[subject])


# ======================================================================================================
# route and verify
# ======================================================================================================
@dataclass
class Result:
    subject: str
    source_class: str
    target_class: Optional[str]
    object: Optional[str] = None          # target property id, NO_TERM, or None when nothing maps it
    via: str = ""                          # "CEDS P000690 ..." or "SSSOM"
    score: float = 0.0
    predicate: str = ""
    failures: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


def route(model, spec: RawSpec, curated: Dict[str, Dict[str, str]], target_std: str, source_classes, min_score, cards) -> List[Result]:
    results = []
    for source_class in source_classes:
        target_class = CLASS_MAP[target_std].get(source_class)
        for subject in sorted(set(spec.by_class.get(source_class, []))):
            res = Result(subject, source_class, target_class)
            row = curated.get(subject)
            if row and row.get("mapping_justification") != CHAINED:
                res.object, res.via, res.predicate = row["object_id"], "SSSOM", row["predicate_id"]
                res.score = float(row.get("confidence") or 0)
            else:
                paths = [p for p in model.paths.get((subject, target_std), []) if p["hub"] == HUB and p["score"] >= min_score]
                if paths:
                    best = paths[0]
                    card = cards.get(best["card"], {})
                    res.object, res.score = best["target"], best["score"]
                    res.via = f"CEDS {card.get('key') or ''} {card.get('name') or best['cardName']}".strip()
                    res.predicate = PREDICATE_OF_HOP.get(best["hop1"] if best["score"] < 1 else "EXACT_MATCH", "skos:closeMatch")
                    weaker = [h for h in (best["hop1"], best["hop2"]) if h != "EXACT_MATCH"]
                    if weaker:
                        res.predicate = PREDICATE_OF_HOP.get(weaker[0], "skos:relatedMatch")
            results.append(res)
    return results


def is_required(prop: Dict[str, Any]) -> bool:
    return bool(prop.get("isRequired")) or str(prop.get("cardinality") or "").startswith("1")


def required_gaps(results: List[Result], spec: RawSpec) -> Dict[str, List[str]]:
    """Per source class: required properties of its target class that no passing mapping writes."""
    written = defaultdict(set)
    for res in results:
        if res.object and res.object != NO_TERM and not res.failures:
            written[res.source_class].add(res.object)
    gaps = {}
    for source_class in {r.source_class for r in results}:
        target_class = next(r.target_class for r in results if r.source_class == source_class)
        required = sorted({p for p in spec.by_class.get(target_class or "", []) if is_required(spec.props[p])})
        gaps[source_class] = [p for p in required if p not in written[source_class]]
    return gaps


def verify(results: List[Result], spec: RawSpec, sample_objects, declined: Dict[str, set]) -> None:
    for res in results:
        if res.object is None:
            res.failures.append(f"no spec -> {HUB} -> spec route and no SSSOM row")
            continue
        if res.object == NO_TERM:
            continue
        target = spec.props.get(res.object)
        if not target:
            res.failures.append(f"{res.object} is not a property in the target standard's raw spec")
            continue
        if res.target_class is None:
            res.failures.append("the target standard has no class for this source class, so only sssom:NoTermFound fits")
            continue
        if res.target_class not in target["classes"]:
            res.failures.append(f"{res.object} belongs to {sorted(target['classes'])}, not {res.target_class}")
            continue
        sf, tf = spec.family(res.subject), spec.family(res.object)
        if sf and tf and (sf, tf) not in COMPATIBLE:
            res.failures.append(f"datatype: source is {sf}, target is {tf}")
        elif not (sf and tf):
            res.notes.append(f"datatype not checked (raw spec gives {sf or 'none'} -> {tf or 'none'})")
        if is_required(target) and not is_required(spec.props[res.subject]):
            res.notes.append("target is required but the source is optional")

    # one target property per source class
    by_target = defaultdict(list)
    for res in results:
        if res.object and res.object != NO_TERM and not res.failures:
            by_target[(res.source_class, res.object)].append(res)
    for (_, target), group in by_target.items():
        if len(group) > 1:
            group.sort(key=lambda r: (r.via != "SSSOM", -r.score))
            for loser in group[1:]:
                loser.failures.append(f"{target} is already written by {group[0].subject}")

    # "no counterpart" while the target still needs a value this property could give
    gaps = required_gaps(results, spec)
    for res in results:
        if res.object != NO_TERM:
            continue
        sf = spec.family(res.subject)
        fits = [g for g in gaps.get(res.source_class, []) if g not in declined.get(res.subject, set())
                and sf and spec.family(g) and (sf, spec.family(g)) in COMPATIBLE]
        if fits:
            res.failures.append(f"sssom:NoTermFound, but {res.target_class} requires {', '.join(fits)}, which nothing "
                                f"writes, and this property's datatype fits")

    # the output: translate the sample's values along each route and check them against the target datatype
    if sample_objects:
        by_subject = {r.subject: r for r in results}
        for obj in sample_objects:
            for fact in obj.facts:
                res = by_subject.get(fact.get("propertyId"))
                if not res or res.failures or res.object in (None, NO_TERM) or fact.get("nested"):
                    continue
                if not value_fits(spec.family(res.object), fact["value"]):
                    res.failures.append(f"sample value {json.dumps(fact['value'])[:60]} from {obj.id} does not fit "
                                        f"{res.object} ({spec.family(res.object)})")


# ======================================================================================================
# proposers
# ======================================================================================================
def words(text: str) -> set:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text or "")
    return {w for w in re.findall(r"[a-z]{3,}", text.lower())} - {"the", "and", "this", "that", "for", "with", "from", "which",
                                                                   "datatype", "model", "primitive", "string", "see", "note"}


def candidates(spec: RawSpec, res: Result, taken: Dict[str, str], gaps: List[str]) -> List[Dict[str, Any]]:
    out = []
    for prop_id in sorted(set(spec.by_class.get(res.target_class or "", []))):
        p = spec.props[prop_id]
        out.append({"id": prop_id, "name": p["name"], "definition": (p.get("termDescription") or "")[:400],
                    "datatype": spec.family(prop_id), "cardinality": p.get("cardinality") or ("1" if p.get("isRequired") else ""),
                    "already_written_by": taken.get(prop_id), "required_and_unwritten": prop_id in gaps})
    return out


class HeuristicProposer:
    """Offline: the candidate whose name and definition share the most words with the source, if it is compatible."""
    tool = "sssom_loop lexical heuristic"
    justification = "semapv:LexicalMatching"

    def propose(self, spec, res, cands, rejected):
        source = spec.props[res.subject]
        sw, sn = words(source.get("description") or ""), words(source["name"])
        best, best_score = None, 0.0
        for cand in cands:
            if cand["id"] in rejected or cand["already_written_by"]:
                continue
            sf, tf = spec.family(res.subject), cand["datatype"]
            if sf and tf and (sf, tf) not in COMPATIBLE:
                continue
            cw, cn = words(cand["definition"]), words(cand["name"])
            name = len(sn & cn) / max(len(sn | cn), 1)
            text = len(sw & cw) / max(len(sw | cw), 1)
            lexical = 0.6 * name + 0.4 * text
            # a required, unwritten slot earns a bonus only when the words already point at it
            score = round(lexical + (0.2 if cand["required_and_unwritten"] and lexical >= 0.12 else 0), 3)
            if score > best_score:
                best, best_score = cand, score
        if best and best_score >= 0.3:
            return {"object_id": best["id"], "predicate_id": "skos:closeMatch" if best_score < 0.8 else "skos:exactMatch",
                    "confidence": best_score, "comment": f"Lexical match on name and definition ({best_score})."}
        return {"object_id": NO_TERM, "predicate_id": "skos:exactMatch", "confidence": 1 - best_score,
                "comment": f"No candidate in {res.target_class} scored 0.3 or more on name and definition."}


class ClaudeProposer:
    """Claude picks one candidate or none, as structured output limited to the real candidate ids."""
    justification = "semapv:UnspecifiedMatching"

    def __init__(self, model: str = "claude-opus-5-5"):
        import anthropic

        self.client = anthropic.Anthropic()
        self.model = model
        self.tool = f"sssom_loop ({model})"

    def propose(self, spec, res, cands, rejected):
        source = spec.props[res.subject]
        ids = [c["id"] for c in cands if c["id"] not in rejected] + [NO_TERM]
        schema = {
            "type": "object",
            "properties": {
                "object_id": {"type": "string", "enum": ids},
                "predicate_id": {"type": "string", "enum": PREDICATES},
                "confidence": {"type": "number"},
                "comment": {"type": "string"},
            },
            "required": ["object_id", "predicate_id", "confidence", "comment"],
            "additionalProperties": False,
        }
        prompt = (
            "You are aligning two education data standards field by field. Choose the one target property that "
            "carries the same information as the source property, or sssom:NoTermFound if none does. Judge from the "
            "definitions, not the names alone. A target property listed as already written by another source "
            "property can still be chosen only if this source property is the better fit; say so in the comment. "
            "required_and_unwritten marks a property the target requires that nothing fills yet: choose it only if "
            "this source property really carries that information.\n\n"
            f"Source property ({res.source_class}):\n{json.dumps(self._describe(spec, source), indent=1)}\n\n"
            f"Target class: {res.target_class}\nCandidates:\n{json.dumps(cands, indent=1)}\n\n"
            f"Rejected earlier, with the verifier's reasons:\n{json.dumps(rejected, indent=1) if rejected else 'none'}\n\n"
            "confidence is 0 to 1. comment is one or two sentences a reviewer can check against the definitions."
        )
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}],
        )
        if response.stop_reason in ("refusal", "max_tokens"):
            raise RuntimeError(f"Claude stopped with {response.stop_reason} on {res.subject}")
        text = next(b.text for b in response.content if b.type == "text")
        return json.loads(text)

    @staticmethod
    def _describe(spec, prop):
        return {"id": prop["id"], "name": prop["name"], "definition": prop.get("description"),
                "datatype": spec.family(prop["id"]), "required": bool(prop.get("isRequired"))}


# ======================================================================================================
# the loop
# ======================================================================================================
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--source", default="case", choices=["case"])
    parser.add_argument("--target", default="ieee_scd", choices=["ieee_scd", "asn_ctdl"])
    parser.add_argument("--classes", default="CFDocumentDType,CFItemDType,CFAssociationDType",
                        help="source classes, comma separated (CASE names without the case: prefix)")
    parser.add_argument("--proposer", default="heuristic", choices=["heuristic", "claude"])
    parser.add_argument("--max-rounds", type=int, default=5)
    parser.add_argument("--min-score", type=float, default=et.DEFAULT_MIN_SCORE)
    parser.add_argument("--sample", default=str(ROOT / "example_case.json"), help="source document whose values are checked")
    parser.add_argument("--sssom", help="SSSOM file to read and write (default mappings/<source>-to-<target>.sssom.tsv)")
    parser.add_argument("--report", help="markdown report (default mapping_loop/reports/<source>-to-<target>.md)")
    args = parser.parse_args()

    source_std, target_std = et.FORMATS[args.source]["standard"], et.FORMATS[args.target]["standard"]
    sssom_path = Path(args.sssom or ROOT / "mappings" / f"{args.source}-to-{args.target}.sssom.tsv")
    report_path = Path(args.report or ROOT / "mapping_loop" / "reports" / f"{args.source}-to-{args.target}.md")

    model = et.load_model()
    if model is None:
        print(f"EDUcore graph not loaded: {et.status().get('error')}")
        return 2
    from neo4j import GraphDatabase

    with GraphDatabase.driver(os.environ["NEO4J_URL"], auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", ""))) as driver:
        spec = RawSpec(driver, [source_std, target_std])
        card_ids = sorted({p["card"] for options in model.paths.values() for p in options if p["hub"] == HUB})
        rows, _, _ = driver.execute_query(CARD_QUERY, cards=card_ids)
        cards = {r["id"]: r.data() for r in rows}

    source_classes = [f"case:{c.strip()}" for c in args.classes.split(",") if c.strip()]
    missing = [c for c in source_classes if c not in spec.by_class]
    if missing:
        print(f"Not classes of {source_std} in the graph: {missing}")
        return 2

    sample_objects = []
    if args.sample and Path(args.sample).exists():
        document = json.loads(Path(args.sample).read_text(encoding="utf-8"))
        sample_objects = [o for o in et.read(model, args.source, document) if o.class_id in source_classes]

    proposer = ClaudeProposer() if args.proposer == "claude" else HeuristicProposer()
    curated = read_sssom(sssom_path)
    rejected: Dict[str, Dict[str, str]] = defaultdict(dict)   # subject -> {object tried: verifier's reason}
    declined: Dict[str, set] = defaultdict(set)               # subject -> required targets the proposer was shown and passed over
    history = []

    for round_no in range(1, args.max_rounds + 1):
        results = route(model, spec, curated, target_std, source_classes, args.min_score, cards)
        verify(results, spec, sample_objects, declined)
        failing = [r for r in results if r.failures]
        history.append({"round": round_no, "fields": len(results), "failing": len(failing),
                        "failures": {r.subject: r.failures for r in failing}})
        print(f"round {round_no}: {len(results) - len(failing)}/{len(results)} pass")
        for res in failing:
            print(f"  FAIL {res.subject} -> {res.object or '-'} ({res.via or 'no route'}): {'; '.join(res.failures)}")
        if not failing:
            break
        if round_no == args.max_rounds:
            break

        taken = {r.object: r.subject for r in results if r.object and r.object != NO_TERM and not r.failures}
        gaps = required_gaps(results, spec)
        for res in failing:
            if res.object and res.object != NO_TERM:
                rejected[res.subject][res.object] = "; ".join(res.failures)
            cands = candidates(spec, res, taken, gaps.get(res.source_class, []))
            proposal = proposer.propose(spec, res, cands, rejected[res.subject])
            obj = proposal["object_id"]
            if obj == NO_TERM:
                declined[res.subject] |= {c["id"] for c in cands if c["required_and_unwritten"]}
            curated[res.subject] = {
                "subject_id": res.subject, "subject_label": spec.props[res.subject]["name"],
                "predicate_id": proposal["predicate_id"], "object_id": obj,
                "object_label": spec.props.get(obj, {}).get("name", "") if obj != NO_TERM else "",
                "mapping_justification": proposer.justification, "confidence": f"{float(proposal['confidence']):.2f}",
                "mapping_tool": proposer.tool, "comment": f"Round {round_no}. {proposal['comment']} "
                                                          f"Replaces: {res.object or 'no route'} ({'; '.join(res.failures)}).",
            }
            print(f"  propose {res.subject} -> {obj}")

    # write the whole crosswalk: passing routes as chained rows, the loop's rows as they stand
    out = {s: r for s, r in curated.items() if r.get("mapping_justification") != CHAINED}
    for res in results:
        if res.via.startswith(HUB) and not res.failures:
            out[res.subject] = {
                "subject_id": res.subject, "subject_label": spec.props[res.subject]["name"], "predicate_id": res.predicate,
                "object_id": res.object, "object_label": spec.props[res.object]["name"], "mapping_justification": CHAINED,
                "confidence": f"{res.score:.2f}", "mapping_tool": "EDUcore graph", "comment": f"Via {res.via}.",
            }
    for row in out.values():
        row["subject_source_version"], row["object_source_version"] = spec.version.get(source_std, ""), spec.version.get(target_std, "")
    write_sssom(sssom_path, out, source_std, target_std, spec)
    write_report(report_path, args, results, history, spec, sssom_path, proposer, required_gaps(results, spec))
    passed = not any(r.failures for r in results)
    print(f"{'PASS' if passed else 'NOT PASSING'} after {len(history)} round(s). SSSOM: {sssom_path}  report: {report_path}")
    return 0 if passed else 1


def write_report(path: Path, args, results, history, spec, sssom_path, proposer, gaps) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = defaultdict(int)
    for r in results:
        counts["failing" if r.failures else "no counterpart" if r.object == NO_TERM else "via CEDS" if r.via.startswith(HUB) else "SSSOM row"] += 1
    lines = [f"# {args.source} -> CEDS -> {args.target}: mapping loop report", "",
             f"Run {dt.datetime.now().isoformat(timespec='seconds')} with the {proposer.tool} proposer, "
             f"source classes {args.classes}, minimum path score {args.min_score}.", "",
             "| Round | Fields | Failing |", "|---|---|---|"]
    lines += [f"| {h['round']} | {h['fields']} | {h['failing']} |" for h in history]
    lines += ["", "Final state: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())) + ".", "",
              f"SSSOM file: `{sssom_path.relative_to(ROOT) if sssom_path.is_relative_to(ROOT) else sssom_path}`", "",
              "| Source property | Target property | Via | Score | Checks |", "|---|---|---|---|---|"]
    for r in results:
        checks = "; ".join(r.failures) if r.failures else "pass" + (f" ({'; '.join(r.notes)})" if r.notes else "")
        lines.append(f"| {r.subject} | {r.object or '-'} | {r.via or '-'} | {r.score:.2f} | {checks} |")
    open_gaps = [(c, g) for c, gs in sorted(gaps.items()) for g in gs]
    if open_gaps:
        lines += ["", "## Required target properties nothing writes", "",
                  "The target's raw spec requires these, and no source property in scope fits them. They are findings "
                  "about the two standards, not failures of the loop.", ""]
        lines += [f"- {g} (from {c})" for c, g in open_gaps]
    first = history[0]["failures"] if history else {}
    if first:
        lines += ["", "## What failed in round 1", ""] + [f"- `{s}`: {'; '.join(f)}" for s, f in sorted(first.items())]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
