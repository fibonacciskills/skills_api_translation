#!/usr/bin/env python3
"""
Write field_mapping.csv with both translators side by side.

Columns 1-6 are the static translator's table (FIELD_MAPPING_DATA in generate_field_mapping_csv.py, the same data
GET /field-mapping returns). The EDUcore columns after them say what the generic EDUcore translator does with each
CASE field, read from the graph: the IEEE SCD and CTDL-ASN property it writes, the hub element the mapping goes
through (a CEDS or CTDL hub card, or a TranslatorRule), and the path score. A path scoring below the translator's
minimum score (DEFAULT_MIN_SCORE) is listed but marked "not used".

It also adds the CASE fields the static table leaves out (every property of CFDocument, CFItem and CFAssociation,
and the rubric classes CFRubric, CFRubricCriterion and CFRubricCriterionLevel, which carry proficiency scales).

Needs the graph: NEO4J_URL, NEO4J_USER and NEO4J_PASSWORD, as for the translator itself. Without them, run
generate_field_mapping_csv.py, which writes the static columns only.

    python generate_educore_field_mapping.py
"""

import csv
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "api"))
sys.path.insert(0, str(HERE))

import educore_translator as et  # noqa: E402
from generate_field_mapping_csv import FIELD_MAPPING_DATA  # noqa: E402

OUTPUT = HERE / "field_mapping.csv"

# CASE class for each section of the static table, then the extra sections only the graph covers.
SECTIONS = [
    ("cfDocument", "case:CFDocumentDType", "CFDocument → scd:CompetencyFramework / ceasn:CompetencyFramework"),
    ("cfItem", "case:CFItemDType", "CFItem → scd:CompetencyDefinition / ceasn:Competency"),
    ("cfAssociation", "case:CFAssociationDType", "CFAssociation → scd:ResourceAssociation / ceasn:Competency Properties"),
    (None, "case:CFRubricDType", "CFRubric → scd:Rubric / ceasn:Rubric or ProficiencyScale"),
    (None, "case:CFRubricCriterionDType", "CFRubricCriterion → scd:RubricCriterion / ceasn:RubricCriterion"),
    (None, "case:CFRubricCriterionLevelDType", "CFRubricCriterionLevel → scd:RubricCriterionLevel / ceasn:RubricLevel"),
    ("format_specific", None, "Format-Specific Fields (Added by Translator)"),
]

STATIC_COLUMNS = ["Entity Type", "CASE 1.1 Field", "IEEE SCD Field", "ASN-CTDL Field", "Mapped", "Notes"]
EDUCORE_COLUMNS = ["EDUcore → IEEE SCD", "EDUcore SCD via", "EDUcore SCD score",
                   "EDUcore → CTDL-ASN", "EDUcore CTDL-ASN via", "EDUcore CTDL-ASN score",
                   "CASE required", "Static SCD field in SCD draft", "Static vs EDUcore"]

CARD_KEYS = """
MATCH (h:HubReference) WHERE h.stableId IN $cards
RETURN h.stableId AS card, h.canonicalKey AS key
"""


def card_keys(cards):
    from neo4j import GraphDatabase

    auth = (os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", ""))
    with GraphDatabase.driver(os.environ["NEO4J_URL"], auth=auth) as driver:
        records, _, _ = driver.execute_query(CARD_KEYS, cards=sorted(cards))
    return {r["card"]: r["key"] for r in records if isinstance(r["key"], str)}


def local(prop_id):
    """scd:CompetencyFramework/name -> scd:name; ceasn:name stays ceasn:name."""
    if not prop_id:
        return ""
    prefix = prop_id.split(":", 1)[0]
    return f"{prefix}:{prop_id.rsplit('/', 1)[-1]}" if "/" in prop_id else prop_id


def best(model, prop_id, standard):
    options = model.paths.get((prop_id, standard)) or []
    return options[0] if options else None


def describe(path, keys):
    if not path:
        return "", "", ""
    if path["hub"] == "TranslatorRule":
        via = f"TranslatorRule {path['card'].split('/', 1)[-1]}"
    else:
        key = keys.get(path["card"])
        via = " ".join(part for part in (path["hub"], key, path["cardName"]) if part)
    score = path["score"]
    used = score >= et.DEFAULT_MIN_SCORE
    return local(path["target"]), via, f"{score:.2f}" if used else f"{score:.2f} (not used)"


def compare(static_scd, static_asn, scd, asn):
    """How the static translator's targets compare with the graph's."""
    def norm(value):
        return (value or "").split(" ")[0].split("(")[0].strip()

    notes = []
    for label, static, graph in (("SCD", static_scd, scd), ("CTDL-ASN", static_asn, asn)):
        s, g = norm(static), norm(graph)
        if s.startswith("@") or s.startswith("Property") or s.startswith("Value") or s.startswith("Various"):
            continue
        if s and g and s != g:
            notes.append(f"{label} differs")
        elif g and not s:
            notes.append(f"{label} EDUcore only")
        elif s and not g:
            notes.append(f"{label} static only")
    return "; ".join(notes) or ("same" if (scd or asn) else "")


def main():
    model = et.load_model()
    if model is None:
        sys.exit(f"Graph not available: {et.status().get('error') or 'set NEO4J_URL'}")
    keys = card_keys({p["card"] for options in model.paths.values() for p in options if p["hub"] != "TranslatorRule"})
    required = {pid for ids in model.required.values() for pid in ids}
    scd_names = {name for class_id in model.class_ids_by_standard["SCD"] for name in model.classes[class_id]["props"]}

    def in_scd_draft(static_scd):
        """Whether the static translator's scd: property exists in the SCD draft the graph holds."""
        term = static_scd.split(" ")[0].split(".")[0]
        if not term.startswith("scd:") or term in ("scd:ResourceAssociation",):
            return ""
        return "Yes" if term[4:] in scd_names else "No"

    rows = []
    for section, class_id, entity in SECTIONS:
        static_items = FIELD_MAPPING_DATA.get(section, []) if section else []
        seen = set()

        def add(item, field):
            prop_id = model.property_of(class_id, field) if class_id and field else None
            scd = describe(best(model, prop_id, "SCD"), keys) if prop_id else ("", "", "")
            asn = describe(best(model, prop_id, "CTDLASN"), keys) if prop_id else ("", "", "")
            static_scd, static_asn = item.get("ieee_scd_field") or "", item.get("asn_ctdl_field") or ""
            rows.append({
                "Entity Type": entity,
                "CASE 1.1 Field": item.get("case_1_1_field") or "",
                "IEEE SCD Field": static_scd,
                "ASN-CTDL Field": static_asn,
                "Mapped": ("Yes" if item.get("mapped") else "No") if item else "",
                "Notes": item.get("notes") or "",
                "EDUcore → IEEE SCD": scd[0], "EDUcore SCD via": scd[1], "EDUcore SCD score": scd[2],
                "EDUcore → CTDL-ASN": asn[0], "EDUcore CTDL-ASN via": asn[1], "EDUcore CTDL-ASN score": asn[2],
                "CASE required": ("Yes" if prop_id in required else "No") if prop_id else "",
                "Static SCD field in SCD draft": in_scd_draft(static_scd),
                "Static vs EDUcore": compare(static_scd, static_asn, scd[0], asn[0]) if class_id else "",
            })

        for item in static_items:
            field = (item.get("case_1_1_field") or "").split(" ")[0]
            seen.add(field)
            add(item, field)
        if class_id:
            for field in sorted(model.classes[class_id]["props"]):
                if field not in seen and field != "extensions":
                    add({"case_1_1_field": field, "notes": "Not in the static translator's table."}, field)

    with open(OUTPUT, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=STATIC_COLUMNS + EDUCORE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    missing = sorted({r["IEEE SCD Field"].split(" ")[0] for r in rows if r["Static SCD field in SCD draft"] == "No"})
    print(f"Wrote {OUTPUT.name}: {len(rows)} rows from {model.url}")
    print(f"Static scd: fields not in the SCD draft: {', '.join(missing) or 'none'}")


if __name__ == "__main__":
    main()
