"""
Skill Specification Translation: a FastAPI service that translates skill and competency specifications
(CASE 1.1, IEEE SCD, CTDL-ASN) from one standard to another.
"""
from typing import List, Optional, Dict, Any, Union
from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Request, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
import re
import uuid
import logging
import time
import os
import json
from pathlib import Path
import io
import sys
sys.path.insert(0, str(Path(__file__).parent))
from source_formats import SOURCE_FORMATS, detect_source_format, to_case
import graph_mappings  # CASE -> CEDS -> CTDL-ASN mappings from Neo4j when NEO4J_URL is set
import educore_translator  # generic any-pair translation through EDUcore hub cards
try:
    import pandas as pd
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Skill Specification Translation",
    description="Translates skill and competency specifications (CASE 1.1, IEEE SCD, CTDL-ASN) from one standard to another",
    version="1.0.0"
)

# Enable CORS for web UI
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify actual origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Pydantic models for CASE input
class CFDocument(BaseModel):
    # Keep CASE fields the model does not list (statusStartDate, creator, ...) so graph mappings can use them.
    model_config = ConfigDict(extra='allow')
    identifier: str
    uri: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    language: Optional[str] = None
    adoptionStatus: Optional[str] = None
    version: Optional[str] = None
    lastChangeDateTime: Optional[str] = None
    # CASE 1.1 types publisher as a string and subject as a list of strings; objects are still accepted.
    publisher: Optional[Union[str, Dict[str, Any]]] = None
    officialSourceURL: Optional[str] = None
    educationLevel: Optional[List[str]] = None
    subject: Optional[List[Union[str, Dict[str, Any]]]] = None
    rights: Optional[str] = None
    license: Optional[str] = None
    notes: Optional[str] = None


class CFItem(BaseModel):
    model_config = ConfigDict(extra='allow')
    identifier: str
    uri: Optional[str] = None
    fullStatement: Optional[str] = None
    alternativeLabel: Optional[Union[str, List[str]]] = None  # a string in CASE 1.1; a list is still accepted
    CFItemType: Optional[str] = None
    hierarchyCode: Optional[str] = None
    abbreviatedStatement: Optional[str] = None
    conceptKeywords: Optional[List[str]] = None
    conceptKeywordsUri: Optional[List[Dict[str, Any]]] = None
    notes: Optional[str] = None
    language: Optional[str] = None
    educationLevel: Optional[List[str]] = None
    humanCodingScheme: Optional[str] = None


class CFAssociation(BaseModel):
    identifier: str
    uri: Optional[str] = None
    associationType: str
    originNodeURI: Dict[str, str]  # {identifier: "...", uri: "..."}
    destinationNodeURI: Dict[str, str]  # {identifier: "...", uri: "..."}
    CFDocumentURI: Optional[Dict[str, Any]] = None
    sequenceNumber: Optional[int] = None
    lastChangeDateTime: Optional[str] = None


class CASEInput(BaseModel):
    CFDocument: CFDocument
    CFItems: List[CFItem] = []
    CFAssociations: List[CFAssociation] = []


# Association type mappings for IEEE SCD
ASSOCIATION_TYPE_MAP_SCD = {
    "isChildOf": "hasPart",
    "precedes": "precedes",
    "hasSkillLevel": "competencyLevel"
}

# Association type mappings for ASN-CTDL (many map directly)
ASSOCIATION_TYPE_MAP_ASN = {
    "isChildOf": "isChildOf",  # Direct mapping!
    "precedes": "prerequisiteAlignment",  # ASN uses alignment property
    "hasSkillLevel": None  # May need special handling
}

# Profile URIs for Accept/Content-Type headers
PROFILE_URI_IEEE_SCD = "https://opensource.ieee.org/scd/scd/-/blob/main/resources/context.jsonld"
PROFILE_URI_ASN_CTDL = "https://purl.org/ctdlasn/terms/"

# Map profile URIs to target formats
PROFILE_TO_FORMAT = {
    PROFILE_URI_IEEE_SCD: "ieee_scd",
    PROFILE_URI_ASN_CTDL: "asn_ctdl"
}

# Map target formats to profile URIs (reverse lookup)
FORMAT_TO_PROFILE = {
    "ieee_scd": PROFILE_URI_IEEE_SCD,
    "asn_ctdl": PROFILE_URI_ASN_CTDL
}


def get_iri(identifier: str, uri: Optional[str] = None) -> str:
    """Generate IRI from identifier or use provided URI."""
    if uri:
        return uri
    # If no URI provided, create a simple IRI from the identifier
    return f"#{identifier}"


def translate_cf_document(cf_doc: CFDocument, target_format: str = "ieee_scd") -> Dict[str, Any]:
    """Translate CFDocument to target format (ieee_scd or asn_ctdl)."""
    framework_id = get_iri(cf_doc.identifier, cf_doc.uri)
    
    if target_format == "asn_ctdl":
        return translate_cf_document_asn(cf_doc, framework_id)
    else:
        return translate_cf_document_scd(cf_doc, framework_id)


# IEEE SCD (1484.20.3) property names as the EDUcore graph records them; see
# mappings/case-to-ieee_scd.ceds-review.csv (the fact-check) and educore/case_scd_mappings.cypher.
# SCD has no language property: its text values are rdf:langString, so CASE language becomes their @language tag.
# CASE fields SCD has no property for (lastChangeDateTime, publisher, alternativeLabel, conceptKeywords,
# educationLevel, sequenceNumber) are not written.

def _scd_text(value: Any, language: Optional[str]) -> Any:
    """A text value as rdf:langString: tagged with the CASE language when there is one."""
    if language and isinstance(value, str):
        return {"@value": value, "@language": language}
    return value


def _extra(model: BaseModel, name: str) -> Any:
    """A CASE field the model keeps but does not list (statusStartDate, CFItemTypeURI, ...)."""
    return (getattr(model, "model_extra", None) or {}).get(name)


def _link_uri(value: Any) -> Optional[str]:
    """The IRI of a CASE LinkURI ({title, identifier, uri}) or a plain IRI string."""
    if isinstance(value, dict):
        return value.get("uri")
    return value if isinstance(value, str) and value else None


def translate_cf_document_scd(cf_doc: CFDocument, framework_id: str) -> Dict[str, Any]:
    """Translate CFDocument to scd:CompetencyFramework."""
    result = {
        "@id": framework_id,
        "@type": "scd:CompetencyFramework"
    }
    lang = cf_doc.language
    if cf_doc.title:
        result["scd:name"] = _scd_text(cf_doc.title, lang)                    # CEDS P000694
    if cf_doc.description:
        result["scd:description"] = _scd_text(cf_doc.description, lang)      # CEDS P000697
    if cf_doc.version:
        result["scd:version"] = cf_doc.version                               # CEDS P000695
    if cf_doc.officialSourceURL:
        result["scd:authoritativeSource"] = cf_doc.officialSourceURL         # CEDS P001907
    if _extra(cf_doc, "statusStartDate"):
        result["scd:startDate"] = _extra(cf_doc, "statusStartDate")          # CEDS P000700
    if _extra(cf_doc, "statusEndDate"):
        result["scd:endDate"] = _extra(cf_doc, "statusEndDate")              # CEDS P000701
    return result


def translate_cf_document_asn(cf_doc: CFDocument, framework_id: str) -> Dict[str, Any]:
    """Translate CFDocument to ceasn:CompetencyFramework."""
    graph = graph_mappings.current()
    if graph:
        return graph.translate_entity("Document", cf_doc, framework_id, "ceasn:CompetencyFramework")
    result = {
        "@id": framework_id,
        "@type": "ceasn:CompetencyFramework"
    }
    
    if cf_doc.identifier:
        # Use identifier as ceasn:identifier (URI)
        result["ceasn:identifier"] = framework_id
    if cf_doc.title:
        result["ceasn:name"] = cf_doc.title
    if cf_doc.description:
        result["ceasn:description"] = cf_doc.description
    if cf_doc.language:
        result["ceasn:inLanguage"] = cf_doc.language
    if cf_doc.version:
        # ASN doesn't have direct version field, could use codedNotation
        pass
    if cf_doc.lastChangeDateTime:
        result["ceasn:dateModified"] = cf_doc.lastChangeDateTime
    if cf_doc.publisher:
        result["ceasn:publisher"] = cf_doc.publisher
    if cf_doc.officialSourceURL:
        result["ceasn:source"] = cf_doc.officialSourceURL
    if cf_doc.rights:
        result["ceasn:rights"] = cf_doc.rights
    if cf_doc.license:
        result["ceasn:license"] = cf_doc.license
    if cf_doc.adoptionStatus:
        # Map to publicationStatusType if possible
        pass
    
    return result


def translate_cf_item(cf_item: CFItem, base_iri: Optional[str] = None, target_format: str = "ieee_scd") -> Dict[str, Any]:
    """Translate CFItem to target format (ieee_scd or asn_ctdl)."""
    item_id = get_iri(cf_item.identifier, cf_item.uri)
    if base_iri and not cf_item.uri:
        item_id = f"{base_iri}#{cf_item.identifier}"
    
    if target_format == "asn_ctdl":
        return translate_cf_item_asn(cf_item, item_id)
    else:
        return translate_cf_item_scd(cf_item, item_id)


def translate_cf_item_scd(cf_item: CFItem, item_id: str) -> Dict[str, Any]:
    """Translate CFItem to scd:CompetencyDefinition."""
    result = {
        "@id": item_id,
        "@type": "scd:CompetencyDefinition"
    }
    lang = cf_item.language
    if cf_item.fullStatement:
        result["scd:competencyStatement"] = _scd_text(cf_item.fullStatement, lang)  # CEDS P000690; SCD requires it
    if cf_item.abbreviatedStatement:
        result["scd:name"] = _scd_text(cf_item.abbreviatedStatement, lang)          # CEDS P001409
    code = cf_item.humanCodingScheme or cf_item.hierarchyCode  # hierarchyCode: fallback, not a CASE 1.1 CFItem field
    if code:
        result["scd:referenceCode"] = code                                          # CEDS P000692
    if cf_item.CFItemType:
        result["scd:typeLabel"] = _scd_text(cf_item.CFItemType, lang)               # CEDS P000691
    type_uri = _link_uri(_extra(cf_item, "CFItemTypeURI"))
    if type_uri:
        result["scd:type"] = {"@id": type_uri}                                       # CEDS P001757; a skos:Concept
    if _extra(cf_item, "statusStartDate"):
        result["scd:startDate"] = _extra(cf_item, "statusStartDate")                # CEDS P001512
    if _extra(cf_item, "statusEndDate"):
        result["scd:endDate"] = _extra(cf_item, "statusEndDate")                    # CEDS P001511
    framework_uri = _link_uri(_extra(cf_item, "CFDocumentURI"))
    if framework_uri:
        result["scd:hasCompetencyFramework"] = {"@id": framework_uri}               # CEDS P600303
    return result


def translate_cf_item_asn(cf_item: CFItem, item_id: str) -> Dict[str, Any]:
    """Translate CFItem to ceasn:Competency."""
    graph = graph_mappings.current()
    if graph:
        return graph.translate_entity("Item", cf_item, item_id, "ceasn:Competency")
    result = {
        "@id": item_id,
        "@type": "ceasn:Competency"
    }
    
    if cf_item.identifier:
        result["ceasn:identifier"] = item_id
    if cf_item.fullStatement:
        result["ceasn:competencyText"] = cf_item.fullStatement
    if cf_item.abbreviatedStatement:
        result["ceasn:competencyLabel"] = cf_item.abbreviatedStatement
    if cf_item.alternativeLabel:
        # ASN uses skos:altLabel
        result["skos:altLabel"] = cf_item.alternativeLabel
    if cf_item.conceptKeywords:
        result["ceasn:conceptKeyword"] = cf_item.conceptKeywords
    if cf_item.hierarchyCode:
        result["ceasn:codedNotation"] = cf_item.hierarchyCode
    if cf_item.humanCodingScheme:
        result["ceasn:codedNotation"] = cf_item.humanCodingScheme  # Could use altCodedNotation
    if cf_item.CFItemType:
        result["ceasn:competencyCategory"] = cf_item.CFItemType
    if cf_item.language:
        result["ceasn:inLanguage"] = cf_item.language
    if cf_item.educationLevel:
        result["ceasn:educationLevelType"] = cf_item.educationLevel  # Note: ASN expects skos:Concept
    
    return result


def translate_cf_association(
    cf_assoc: CFAssociation,
    base_iri: Optional[str] = None,
    target_format: str = "ieee_scd"
) -> List[Dict[str, Any]]:
    """Translate CFAssociation to target format. Returns list (ASN may create multiple statements)."""
    if target_format == "asn_ctdl":
        return translate_cf_association_asn(cf_assoc, base_iri)
    else:
        return [translate_cf_association_scd(cf_assoc, base_iri)]


def translate_cf_association_scd(cf_assoc: CFAssociation, base_iri: Optional[str] = None) -> Dict[str, Any]:
    """Translate CFAssociation to scd:ResourceAssociation."""
    assoc_id = get_iri(cf_assoc.identifier, cf_assoc.uri)
    if base_iri and not cf_assoc.uri:
        assoc_id = f"{base_iri}#{cf_assoc.identifier}"
    
    # Map association type
    scd_type = ASSOCIATION_TYPE_MAP_SCD.get(cf_assoc.associationType, cf_assoc.associationType)
    
    # Get origin and destination IRIs
    origin_id = get_iri(
        cf_assoc.originNodeURI.get("identifier", ""),
        cf_assoc.originNodeURI.get("uri")
    )
    if base_iri and not cf_assoc.originNodeURI.get("uri"):
        origin_id = f"{base_iri}#{cf_assoc.originNodeURI.get('identifier', '')}"
    
    dest_id = get_iri(
        cf_assoc.destinationNodeURI.get("identifier", ""),
        cf_assoc.destinationNodeURI.get("uri")
    )
    if base_iri and not cf_assoc.destinationNodeURI.get("uri"):
        dest_id = f"{base_iri}#{cf_assoc.destinationNodeURI.get('identifier', '')}"
    
    result = {
        "@id": assoc_id,
        "@type": "scd:ResourceAssociation",
        "scd:associationType": scd_type,          # CEDS P000869; SCD wants a skos:Concept, this is the type's name
        "scd:source": {"@id": origin_id},         # CEDS P001406
        "scd:destination": {"@id": dest_id}       # CEDS P001404
    }
    framework_uri = _link_uri(cf_assoc.CFDocumentURI)
    if framework_uri:
        result["scd:hasCompetencyFramework"] = {"@id": framework_uri}

    return result


def translate_cf_association_asn(cf_assoc: CFAssociation, base_iri: Optional[str] = None) -> List[Dict[str, Any]]:
    """Translate CFAssociation to ASN-CTDL format. May return multiple statements."""
    # Get origin and destination IRIs
    origin_id = get_iri(
        cf_assoc.originNodeURI.get("identifier", ""),
        cf_assoc.originNodeURI.get("uri")
    )
    if base_iri and not cf_assoc.originNodeURI.get("uri"):
        origin_id = f"{base_iri}#{cf_assoc.originNodeURI.get('identifier', '')}"
    
    dest_id = get_iri(
        cf_assoc.destinationNodeURI.get("identifier", ""),
        cf_assoc.destinationNodeURI.get("uri")
    )
    if base_iri and not cf_assoc.destinationNodeURI.get("uri"):
        dest_id = f"{base_iri}#{cf_assoc.destinationNodeURI.get('identifier', '')}"
    
    results = []

    graph = graph_mappings.current()
    rule = graph.association(cf_assoc.associationType) if graph else None
    if rule:
        # The graph's TranslatorRule names the ASN property and which CASE end is its subject.
        ends = {"origin": origin_id, "destination": dest_id}
        return [{"@id": ends[rule["subjectEnd"]], rule["asn"]: {"@id": ends[rule["objectEnd"]]}}]

    # ASN uses direct properties on Competency, not separate association objects
    if cf_assoc.associationType == "isChildOf":
        # Add isChildOf to origin competency (would need to update the competency)
        # For now, we'll create a statement that shows the relationship
        origin_competency = {
            "@id": origin_id,
            "ceasn:isChildOf": {"@id": dest_id}
        }
        results.append(origin_competency)
    elif cf_assoc.associationType == "precedes":
        # origin precedes destination, so the origin is a prerequisite of the destination
        dest_competency = {
            "@id": dest_id,
            "ceasn:prerequisiteAlignment": {"@id": origin_id}
        }
        results.append(dest_competency)
    else:
        # For other types, add as comment/note
        origin_competency = {
            "@id": origin_id,
            "ceasn:comment": f"Association {cf_assoc.associationType} to {dest_id}"
        }
        results.append(origin_competency)
    
    return results


@app.get("/", response_class=HTMLResponse)
async def root():
    """Serve the web UI."""
    # Look for index.html in parent directory (root) for Vercel deployment
    html_path = Path(__file__).parent.parent / "index.html"
    if not html_path.exists():
        # Fallback to same directory
        html_path = Path(__file__).parent / "index.html"
    if html_path.exists():
        return FileResponse(html_path)
    return HTMLResponse(
        content="<h1>Skill Specification Translation</h1><p>index.html not found. API available at <a href='/docs'>/docs</a></p>",
        status_code=404
    )


@app.get("/example_case.json")
async def example_case():
    """Serve the example CASE JSON file."""
    # Look for example_case.json in parent directory (root) for Vercel deployment
    json_path = Path(__file__).parent.parent / "example_case.json"
    if not json_path.exists():
        # Fallback to same directory
        json_path = Path(__file__).parent / "example_case.json"
    if json_path.exists():
        return FileResponse(json_path, media_type="application/json")
    raise HTTPException(status_code=404, detail="example_case.json not found")


@app.get("/field-mapping")
async def get_field_mapping():
    """
    Return comprehensive field mapping between CASE 1.1, IEEE SCD, and ASN-CTDL.
    Shows both mapped fields and unmapped fields for all three formats.
    """
    return {
        "cfDocument": [
            {
                "case_1_1_field": "identifier",
                "ieee_scd_field": "@id",
                "asn_ctdl_field": "ceasn:identifier (@id)",
                "mapped": True,
                "notes": "Used to generate @id IRI (same in both formats)"
            },
            {
                "case_1_1_field": "uri",
                "ieee_scd_field": "@id",
                "asn_ctdl_field": "@id",
                "mapped": True,
                "notes": "Used as @id IRI if provided (same in both formats)"
            },
            {
                "case_1_1_field": "title",
                "ieee_scd_field": "scd:name",
                "asn_ctdl_field": "ceasn:name",
                "mapped": True,
                "notes": "Direct mapping (same concept, different namespace)"
            },
            {
                "case_1_1_field": "description",
                "ieee_scd_field": "scd:description",
                "asn_ctdl_field": "ceasn:description",
                "mapped": True,
                "notes": "Direct mapping (same in both formats)"
            },
            {
                "case_1_1_field": "language",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:inLanguage",
                "mapped": True,
                "notes": "IEEE SCD: no language property; the language becomes the @language tag of the text values; ASN-CTDL: inLanguage"
            },
            {
                "case_1_1_field": "version",
                "ieee_scd_field": "scd:version",
                "asn_ctdl_field": None,
                "mapped": True,
                "notes": "IEEE SCD: version; ASN-CTDL: No direct equivalent"
            },
            {
                "case_1_1_field": "lastChangeDateTime",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:dateModified",
                "mapped": True,
                "notes": "IEEE SCD: no modified-date property; not written; ASN-CTDL: direct mapping (same in both formats)"
            },
            {
                "case_1_1_field": "publisher",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:publisher",
                "mapped": True,
                "notes": "IEEE SCD: no publisher property; not written (ownedBy is an owner, not a publisher); ASN-CTDL: direct mapping (object preserved as-is, same in both)"
            },
            {
                "case_1_1_field": "officialSourceURL",
                "ieee_scd_field": "scd:authoritativeSource",
                "asn_ctdl_field": "ceasn:source",
                "mapped": True,
                "notes": "IEEE SCD: authoritativeSource (CEDS P001907); ASN-CTDL: source"
            },
            {
                "case_1_1_field": "adoptionStatus",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:publicationStatusType",
                "mapped": False,
                "notes": "IEEE SCD: No equivalent; ASN-CTDL: publicationStatusType"
            },
            {
                "case_1_1_field": "educationLevel",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:educationLevelType",
                "mapped": False,
                "notes": "IEEE SCD: No equivalent at framework level; ASN-CTDL: educationLevelType"
            },
            {
                "case_1_1_field": "subject",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:localSubject",
                "mapped": False,
                "notes": "IEEE SCD: No equivalent; ASN-CTDL: localSubject"
            },
            {
                "case_1_1_field": "rights",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:rights",
                "mapped": False,
                "notes": "IEEE SCD: No equivalent; ASN-CTDL: rights"
            },
            {
                "case_1_1_field": "license",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:license",
                "mapped": False,
                "notes": "IEEE SCD: No equivalent; ASN-CTDL: license"
            },
            {
                "case_1_1_field": "notes",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:comment",
                "mapped": False,
                "notes": "IEEE SCD: No equivalent; ASN-CTDL: comment"
            }
        ],
        "cfItem": [
            {
                "case_1_1_field": "identifier",
                "ieee_scd_field": "@id",
                "mapped": True,
                "notes": "Used to generate @id IRI"
            },
            {
                "case_1_1_field": "uri",
                "ieee_scd_field": "@id",
                "mapped": True,
                "notes": "Used as @id IRI if provided"
            },
            {
                "case_1_1_field": "fullStatement",
                "ieee_scd_field": "scd:competencyStatement",
                "asn_ctdl_field": "ceasn:competencyText",
                "mapped": True,
                "notes": "IEEE SCD: competencyStatement, required (CEDS P000690); ASN-CTDL: competencyText"
            },
            {
                "case_1_1_field": "abbreviatedStatement",
                "ieee_scd_field": "scd:name",
                "asn_ctdl_field": "ceasn:competencyLabel",
                "mapped": True,
                "notes": "IEEE SCD: name (CEDS P001409); ASN-CTDL: competencyLabel"
            },
            {
                "case_1_1_field": "alternativeLabel",
                "ieee_scd_field": None,
                "asn_ctdl_field": "skos:altLabel",
                "mapped": True,
                "notes": "IEEE SCD: no alternative-label property; not written; ASN-CTDL: skos:altLabel"
            },
            {
                "case_1_1_field": "conceptKeywords",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:conceptKeyword",
                "mapped": True,
                "notes": "IEEE SCD: no keyword property; not written; ASN-CTDL: direct mapping (same in both formats, array)"
            },
            {
                "case_1_1_field": "hierarchyCode",
                "ieee_scd_field": "scd:referenceCode",
                "asn_ctdl_field": "ceasn:codedNotation",
                "mapped": True,
                "notes": "IEEE SCD: referenceCode, only when humanCodingScheme is absent; ASN-CTDL: codedNotation"
            },
            {
                "case_1_1_field": "humanCodingScheme",
                "ieee_scd_field": "scd:referenceCode",
                "asn_ctdl_field": "ceasn:codedNotation",
                "mapped": True,
                "notes": "IEEE SCD: referenceCode (CEDS P000692); ASN-CTDL: codedNotation (or altCodedNotation)"
            },
            {
                "case_1_1_field": "CFItemType",
                "ieee_scd_field": "scd:typeLabel",
                "asn_ctdl_field": "ceasn:competencyCategory",
                "mapped": True,
                "notes": "IEEE SCD: typeLabel (CEDS P000691); ASN-CTDL: direct mapping (same in both formats)"
            },
            {
                "case_1_1_field": "language",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:inLanguage",
                "mapped": True,
                "notes": "IEEE SCD: no language property; the language becomes the @language tag of the text values; ASN-CTDL: inLanguage"
            },
            {
                "case_1_1_field": "educationLevel",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:educationLevelType",
                "mapped": True,
                "notes": "IEEE SCD: no education-level property; not written; ASN-CTDL: educationLevelType (expects skos:Concept)"
            },
            {
                "case_1_1_field": "conceptKeywordsUri",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:conceptTerm",
                "mapped": False,
                "notes": "IEEE SCD: No equivalent; ASN-CTDL: conceptTerm (skos:Concept)"
            },
            {
                "case_1_1_field": "notes",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:comment",
                "mapped": False,
                "notes": "IEEE SCD: No equivalent; ASN-CTDL: comment"
            }
        ],
        "cfAssociation": [
            {
                "case_1_1_field": "identifier",
                "ieee_scd_field": "@id",
                "mapped": True,
                "notes": "Used to generate @id IRI"
            },
            {
                "case_1_1_field": "uri",
                "ieee_scd_field": "@id",
                "mapped": True,
                "notes": "Used as @id IRI if provided"
            },
            {
                "case_1_1_field": "associationType (isChildOf)",
                "ieee_scd_field": "scd:associationType = hasPart",
                "asn_ctdl_field": "ceasn:isChildOf (property on Competency)",
                "mapped": True,
                "notes": "IEEE SCD: associationType = hasPart (separate ResourceAssociation); ASN-CTDL: isChildOf (direct property)"
            },
            {
                "case_1_1_field": "associationType (precedes)",
                "ieee_scd_field": "scd:associationType = precedes",
                "asn_ctdl_field": "ceasn:prerequisiteAlignment",
                "mapped": True,
                "notes": "IEEE SCD: associationType = precedes; ASN-CTDL: prerequisiteAlignment"
            },
            {
                "case_1_1_field": "associationType (hasSkillLevel)",
                "ieee_scd_field": "scd:associationType = competencyLevel",
                "asn_ctdl_field": "asn:hasProgressionLevel",
                "mapped": True,
                "notes": "IEEE SCD: associationType = competencyLevel; ASN-CTDL: hasProgressionLevel (references progression model)"
            },
            {
                "case_1_1_field": "associationType (other)",
                "ieee_scd_field": "scd:associationType",
                "asn_ctdl_field": "Various alignment properties (alignTo, alignFrom, etc.)",
                "mapped": True,
                "notes": "IEEE SCD: associationType; unmapped types pass through; ASN-CTDL: Various alignment properties available"
            },
            {
                "case_1_1_field": "originNodeURI",
                "ieee_scd_field": "scd:source.@id",
                "asn_ctdl_field": "Property on origin Competency",
                "mapped": True,
                "notes": "IEEE SCD: source in ResourceAssociation (CEDS P001406); ASN-CTDL: Direct property on Competency"
            },
            {
                "case_1_1_field": "destinationNodeURI",
                "ieee_scd_field": "scd:destination.@id",
                "asn_ctdl_field": "Value of property on origin Competency",
                "mapped": True,
                "notes": "IEEE SCD: destination in ResourceAssociation (CEDS P001404); ASN-CTDL: Value of relationship property"
            },
            {
                "case_1_1_field": "sequenceNumber",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:listID",
                "mapped": True,
                "notes": "IEEE SCD: no sequence property; not written; ASN-CTDL: listID (alphanumeric position)"
            },
            {
                "case_1_1_field": "lastChangeDateTime",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:dateModified",
                "mapped": True,
                "notes": "IEEE SCD: no modified-date property; not written; ASN-CTDL: direct mapping (same in both formats)"
            },
            {
                "case_1_1_field": "CFDocumentURI",
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:isPartOf",
                "mapped": False,
                "notes": "IEEE SCD: No equivalent; ASN-CTDL: isPartOf (framework reference)"
            }
        ],
        "format_specific": [
            {
                "case_1_1_field": None,
                "ieee_scd_field": "@type",
                "asn_ctdl_field": "@type",
                "mapped": False,
                "notes": "Both formats add @type: SCD (scd:CompetencyFramework, scd:CompetencyDefinition, scd:ResourceAssociation); ASN (ceasn:CompetencyFramework, ceasn:Competency)"
            },
            {
                "case_1_1_field": None,
                "ieee_scd_field": "@context",
                "asn_ctdl_field": "@context",
                "mapped": False,
                "notes": "Both formats add @context: SCD uses scd namespace; ASN uses ceasn and skos namespaces"
            },
            {
                "case_1_1_field": None,
                "ieee_scd_field": "@graph",
                "asn_ctdl_field": "@graph",
                "mapped": False,
                "notes": "Both formats use @graph to contain all translated entities"
            },
            {
                "case_1_1_field": None,
                "ieee_scd_field": "scd:ResourceAssociation",
                "asn_ctdl_field": None,
                "mapped": False,
                "notes": "IEEE SCD: Separate association objects; ASN-CTDL: Relationships are direct properties on Competency"
            },
            {
                "case_1_1_field": None,
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:hasChild",
                "mapped": False,
                "notes": "ASN-CTDL only: Inverse of isChildOf, indicates child competencies"
            },
            {
                "case_1_1_field": None,
                "ieee_scd_field": None,
                "asn_ctdl_field": "ceasn:alignTo / ceasn:alignFrom",
                "mapped": False,
                "notes": "ASN-CTDL only: Alignment properties for equivalency assertions"
            }
        ]
    }


def detect_file_format(filename: str) -> str:
    """Detect file format based on file extension."""
    filename_lower = filename.lower()
    if filename_lower.endswith(('.json', '.jsonld')):
        return 'json'
    elif filename_lower.endswith(('.csv',)):
        return 'csv'
    elif filename_lower.endswith(('.xlsx', '.xls')):
        return 'excel'
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format. Supported formats: .json, .csv, .xlsx, .xls"
        )


def convert_csv_to_case(content: bytes, filename: str) -> Dict[str, Any]:
    """Convert CSV file to CASE format."""
    if not PANDAS_AVAILABLE:
        raise HTTPException(
            status_code=500,
            detail="CSV support requires pandas library. Please install: pip install pandas"
        )
    
    try:
        # Read CSV into pandas DataFrame
        df = pd.read_csv(io.BytesIO(content))
        
        # Expected CSV columns (flexible - will use what's available):
        # Required: identifier, title (for CFDocument)
        # Optional: fullStatement, abbreviatedStatement, etc. (for CFItems)
        
        # Check if this is a framework document or items list
        if 'CFDocument' in df.columns or all(col in df.columns for col in ['identifier', 'title']):
            # This looks like a framework document row
            doc_row = df.iloc[0] if len(df) > 0 else {}
            cf_document = {
                "identifier": str(doc_row.get('identifier', doc_row.get('CFDocument.identifier', 'framework-001'))),
                "title": str(doc_row.get('title', doc_row.get('CFDocument.title', 'Untitled Framework')))
            }
            
            # Add optional fields if present
            for field in ['description', 'language', 'version', 'lastChangeDateTime', 'officialSourceURL']:
                if field in doc_row and pd.notna(doc_row[field]):
                    cf_document[field] = str(doc_row[field])
        else:
            # Default framework document
            cf_document = {
                "identifier": "csv-import-001",
                "title": filename.replace('.csv', '')
            }
        
        # Convert rows to CFItems
        cf_items = []
        for idx, row in df.iterrows():
            if 'identifier' in row and pd.notna(row.get('identifier')):
                item = {
                    "identifier": str(row['identifier'])
                }
                
                # Map common CSV columns to CFItem fields
                field_mapping = {
                    'fullStatement': 'fullStatement',
                    'statement': 'fullStatement',
                    'abbreviatedStatement': 'abbreviatedStatement',
                    'label': 'abbreviatedStatement',
                    'CFItemType': 'CFItemType',
                    'type': 'CFItemType',
                    'hierarchyCode': 'hierarchyCode',
                    'code': 'hierarchyCode',
                    'description': 'notes',
                    'notes': 'notes'
                }
                
                for csv_col, case_field in field_mapping.items():
                    if csv_col in row and pd.notna(row[csv_col]):
                        item[case_field] = str(row[csv_col])
                
                cf_items.append(item)
        
        return {
            "CFDocument": cf_document,
            "CFItems": cf_items,
            "CFAssociations": []
        }
    except Exception as e:
        logger.error(f"CSV conversion error: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=400,
            detail=f"Error converting CSV to CASE format: {str(e)}"
        )


def convert_excel_to_case(content: bytes, filename: str) -> Dict[str, Any]:
    """Convert Excel file to CASE format."""
    if not PANDAS_AVAILABLE:
        raise HTTPException(
            status_code=500,
            detail="Excel support requires pandas and openpyxl libraries. Please install: pip install pandas openpyxl"
        )
    
    try:
        # Read Excel file - try to read multiple sheets
        excel_file = pd.ExcelFile(io.BytesIO(content))
        
        # Look for sheets named 'CFDocument', 'CFItems', 'CFAssociations' or use first sheet
        cf_document_data = None
        cf_items_data = None
        cf_associations_data = None
        
        for sheet_name in excel_file.sheet_names:
            df = pd.read_excel(excel_file, sheet_name=sheet_name)
            
            if sheet_name.lower() in ['cfdocument', 'document', 'framework']:
                cf_document_data = df
            elif sheet_name.lower() in ['cfitems', 'items', 'competencies', 'skills']:
                cf_items_data = df
            elif sheet_name.lower() in ['cfassociations', 'associations', 'relationships']:
                cf_associations_data = df
        
        # If no named sheets found, use first sheet for items
        if cf_items_data is None and len(excel_file.sheet_names) > 0:
            cf_items_data = pd.read_excel(excel_file, sheet_name=excel_file.sheet_names[0])
        
        # Build CFDocument
        if cf_document_data is not None and len(cf_document_data) > 0:
            doc_row = cf_document_data.iloc[0]
            cf_document = {
                "identifier": str(doc_row.get('identifier', 'excel-import-001')),
                "title": str(doc_row.get('title', filename.replace('.xlsx', '').replace('.xls', '')))
            }
            
            for field in ['description', 'language', 'version', 'lastChangeDateTime', 'officialSourceURL']:
                if field in doc_row and pd.notna(doc_row[field]):
                    cf_document[field] = str(doc_row[field])
        else:
            cf_document = {
                "identifier": "excel-import-001",
                "title": filename.replace('.xlsx', '').replace('.xls', '')
            }
        
        # Build CFItems
        cf_items = []
        if cf_items_data is not None:
            for idx, row in cf_items_data.iterrows():
                if 'identifier' in row and pd.notna(row.get('identifier')):
                    item = {"identifier": str(row['identifier'])}
                    
                    field_mapping = {
                        'fullStatement': 'fullStatement',
                        'statement': 'fullStatement',
                        'abbreviatedStatement': 'abbreviatedStatement',
                        'label': 'abbreviatedStatement',
                        'CFItemType': 'CFItemType',
                        'type': 'CFItemType',
                        'hierarchyCode': 'hierarchyCode',
                        'code': 'hierarchyCode'
                    }
                    
                    for excel_col, case_field in field_mapping.items():
                        if excel_col in row and pd.notna(row[excel_col]):
                            item[case_field] = str(row[excel_col])
                    
                    cf_items.append(item)
        
        # Build CFAssociations
        cf_associations = []
        if cf_associations_data is not None:
            for idx, row in cf_associations_data.iterrows():
                if all(col in row for col in ['identifier', 'associationType', 'originNodeURI', 'destinationNodeURI']):
                    assoc = {
                        "identifier": str(row['identifier']),
                        "associationType": str(row['associationType']),
                        "originNodeURI": {
                            "identifier": str(row.get('originNodeURI', row.get('originIdentifier', '')))
                        },
                        "destinationNodeURI": {
                            "identifier": str(row.get('destinationNodeURI', row.get('destinationIdentifier', '')))
                        }
                    }
                    cf_associations.append(assoc)
        
        return {
            "CFDocument": cf_document,
            "CFItems": cf_items,
            "CFAssociations": cf_associations
        }
    except Exception as e:
        logger.error(f"Excel conversion error: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=400,
            detail=f"Error converting Excel to CASE format: {str(e)}"
        )


def parse_uploaded_file(content: bytes, filename: str, file_format: Optional[str] = None) -> Dict[str, Any]:
    """Parse uploaded file and convert to CASE format."""
    if file_format is None:
        file_format = detect_file_format(filename)
    
    if file_format == 'json':
        try:
            return json.loads(content.decode('utf-8'))
        except json.JSONDecodeError as e:
            raise HTTPException(status_code=400, detail=f"Invalid JSON in file: {str(e)}")
        except UnicodeDecodeError as e:
            raise HTTPException(status_code=400, detail=f"File encoding error: {str(e)}")
    elif file_format == 'csv':
        return convert_csv_to_case(content, filename)
    elif file_format == 'excel':
        return convert_excel_to_case(content, filename)
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format: {file_format}"
        )


def parse_accept_header(accept_header: Optional[str]) -> tuple:
    """
    Parse Accept header to extract target format and profile URI.
    
    Expected format: application/ld+json; profile="[URI]"
    
    Returns:
        tuple: (target_format, profile_uri)
    """
    if not accept_header:
        # Default to IEEE SCD if no Accept header
        return "ieee_scd", PROFILE_URI_IEEE_SCD
    
    # Parse Accept header for profile parameter
    # Pattern: application/ld+json; profile="URI"
    profile_pattern = r'profile="([^"]+)"'
    match = re.search(profile_pattern, accept_header)
    
    if match:
        profile_uri = match.group(1)
        
        # Check if we support this profile (exact match first)
        if profile_uri in PROFILE_TO_FORMAT:
            target_format = PROFILE_TO_FORMAT[profile_uri]
            return target_format, profile_uri
        
        # Try normalized versions (with/without trailing content)
        # Handle GitHub blob URLs - extract base URL
        if 'opensource.ieee.org/scd/scd' in profile_uri:
            return "ieee_scd", PROFILE_URI_IEEE_SCD
        if 'purl.org/ctdlasn/terms' in profile_uri:
            return "asn_ctdl", PROFILE_URI_ASN_CTDL
    
    # If no profile found but Accept header contains application/ld+json, default to IEEE SCD
    if 'application/ld+json' in accept_header.lower():
        return "ieee_scd", PROFILE_URI_IEEE_SCD
    
    # Default fallback
    return "ieee_scd", PROFILE_URI_IEEE_SCD


def get_content_type_header(target_format: str) -> str:
    """Generate Content-Type header with profile for response."""
    profile_uri = FORMAT_TO_PROFILE.get(target_format, PROFILE_URI_IEEE_SCD)
    return f'application/ld+json; profile="{profile_uri}"'


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "Skill Specification Translation"}


@app.middleware("http")
async def mapping_choice_middleware(request: Request, call_next):
    """Let each request pick its CTDL-ASN mapping: ?mapping=educore|static, or the X-Mapping header.
    Translate responses say which one was used in X-Mapping-Source."""
    choice = (request.query_params.get("mapping") or request.headers.get("x-mapping") or "").strip().lower() or None
    if choice and choice not in graph_mappings.MAPPING_CHOICES:
        return JSONResponse(status_code=400, content={"detail": f"mapping must be one of {list(graph_mappings.MAPPING_CHOICES)}, not '{choice}'"})
    if choice == "educore" and graph_mappings.load() is None:
        return JSONResponse(status_code=409, content={"detail": "EDUcore mapping requested, but the graph is not available", "status": graph_mappings.status()})
    graph_mappings.choose(choice)
    response = await call_next(request)
    if request.url.path.startswith("/translate"):
        if "X-Mapping-Source" not in response.headers:  # an endpoint may say for itself (the generic translator does)
            response.headers["X-Mapping-Source"] = graph_mappings.source_in_use()
        exposed = [h.strip() for h in response.headers.get("Access-Control-Expose-Headers", "").split(",") if h.strip()]
        if "X-Mapping-Source" not in exposed:
            exposed.append("X-Mapping-Source")
        response.headers["Access-Control-Expose-Headers"] = ", ".join(exposed)
    return response


@app.get("/graph-mapping")
async def graph_mapping_status():
    """Where CTDL-ASN mappings come from: the Neo4j graph (with every CASE -> CEDS -> ASN chain) or the built-in code."""
    return graph_mappings.status()


@app.post("/graph-mapping/reload")
async def graph_mapping_reload():
    """Re-read the mappings from Neo4j (after re-running educore/case_ctdlasn_mappings.cypher), and the generic
    translator's model of the standards."""
    graph_mappings.load(force=True)
    educore_translator.load_model(force=True)
    return graph_mappings.status()


@app.get("/educore/formats")
async def educore_formats():
    """The generic translator: which formats the graph holds, and for each pair how many source properties reach the
    target through a hub card."""
    return educore_translator.status()


@app.post("/translate/educore")
async def translate_educore(
    document: Dict[str, Any],
    source_format: str = "auto",
    target_format: str = "asn_ctdl",
    download: bool = False,
    min_score: float = educore_translator.DEFAULT_MIN_SCORE,
    strict: bool = False,
):
    """
    Generic translation through EDUcore: any registered format to any other (case, ieee_scd, asn_ctdl),
    with no per-pair code. Each field follows source property -> hub card (CEDS or CTDL) <- target property.

    Returns {"document": <the translation>, "report": <for every field, its path or why it was not mapped>}.
    With download=true returns only the document, as a file named like /translate/convert's exports.
    min_score (0-1, default 0.3): paths scoring lower are reported, not used. A path's score is each hop's predicate
    strength (exact 1, close 0.8, narrow/broad 0.6, related 0.4) times its mapping confidence, multiplied over both hops.
    The report's "validation" checks the input and output against the standards' required properties and lists any
    required source value that was lost. strict=true refuses to return a translation that fails it (422), as
    /v1/translate always does.
    """
    model = educore_translator.load_model()
    if model is None:
        raise HTTPException(status_code=409, detail=f"The EDUcore graph is not available: {educore_translator.status().get('reason')}")
    try:
        result = educore_translator.translate(model, document, source_format, target_format, min_score)
    except educore_translator.TranslationRequestError as error:
        return _problem(error.status, error.code, str(error), **error.details)
    if strict and not result["report"]["validation"]["valid"]:
        return _invalid_translation(result)
    headers = {"X-Mapping-Source": "educore-generic", "X-Source-Format": result["report"]["source"], "X-Target-Format": target_format}
    if download:
        response = _converted_response(result["document"], result["report"]["source"], target_format, download=True)
        response.headers.update(headers)
        return response
    return JSONResponse(content=result, headers=headers)


# ------------------------------------------------------------------------------------------------------
# ODITE real-time payload translation (EDUcore use case uc:odite-payload-translation)
#   1. the caller POSTs a source competency object and names the target standard in the Accept header;
#   2. the service parses and validates it, refusing a bad request with a 4xx and a structured report;
#   3. it maps the fields through the EDUcore hub cards (and the graph's direct-copy rules);
#   4. it writes the target object and checks it against the target's required properties;
#   5. it returns 200 with the target object, or an error, never a partial or invalid object.
# ------------------------------------------------------------------------------------------------------
PROBLEM_TYPE = "https://github.com/fibonacciskills/skills_api_translation/blob/main/docs/odite-translate.md#"


def _problem(status: int, code: str, detail: str, **extra) -> JSONResponse:
    """An RFC 9457 problem document: the structured error report ODITE's failure guarantee asks for."""
    titles = {400: "Bad request", 406: "Not acceptable", 409: "Graph not available", 415: "Unsupported media type",
              422: "Translation would not be valid"}
    body = {"type": PROBLEM_TYPE + code, "title": titles.get(status, "Error"), "status": status, "code": code, "detail": detail, **extra}
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def _invalid_translation(result: Dict[str, Any]) -> JSONResponse:
    report = result["report"]
    validation = report["validation"]
    return _problem(422, "invalid-translation",
                    f"{len(validation['errors'])} problem(s) in translating {report['source']} to {report['target']}; "
                    f"no object was returned. Pass strict=false to get the partial translation with this report.",
                    source=report["source"], target=report["target"], errors=validation["errors"], warnings=validation["warnings"],
                    summary=report["summary"])


@app.post("/v1/translate")
@app.post("/api/v1/translate", include_in_schema=False)
async def odite_translate(
    request: Request,
    source_format: str = "auto",
    target_format: Optional[str] = None,
    min_score: float = educore_translator.DEFAULT_MIN_SCORE,
    strict: bool = True,
    report: bool = False,
):
    """
    ODITE real-time payload translation (EDUcore use case uc:odite-payload-translation).

    POST a source competency object (CASE JSON, CTDL-ASN JSON-LD or IEEE SCD JSON-LD) and name the target in the
    Accept header, either `application/vnd.educore.<format>+json` or a JSON type with `profile="<format>"`
    (format: case, asn_ctdl, ieee_scd). The target_format query parameter, if given, wins over Accept.

    200: the target object itself (Content-Type application/json or application/ld+json); X-Fields-Mapped and
         X-Validation-Warnings summarize the report. With report=true the body is {"document", "report"} instead.
    400: the payload is not JSON, not an object, or not the declared standard.
    406: the Accept header names only standards this service cannot produce, or no target was named.
    422: the translation fails validation (a required value is missing or would be lost); nothing is returned but the
         structured error list. strict=false returns the partial translation instead (as 200, with report=true implied).
    409: the EDUcore graph is not available.
    """
    try:
        target = target_format or educore_translator.target_from_accept(request.headers.get("accept"))
    except educore_translator.TranslationRequestError as error:
        return _problem(error.status, error.code, str(error), **error.details)
    if not target:
        return _problem(406, "no-target", "Name the target standard in the Accept header (or the target_format parameter)",
                        accepted=educore_translator.media_types())
    media = (request.headers.get("content-type") or "application/json").split(";")[0].strip().lower()
    if media not in ("application/json", "application/ld+json") and not media.endswith("+json"):
        return _problem(415, "unsupported-media-type", f"Send the payload as JSON or JSON-LD, not {media}")
    raw = await request.body()
    try:
        document = json.loads(raw.decode("utf-8-sig") if raw else "")
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        return _problem(400, "unparseable", f"The payload is not valid JSON: {error}")
    model = educore_translator.load_model()
    if model is None:
        return _problem(409, "graph-unavailable", f"The EDUcore graph is not available: {educore_translator.status().get('reason')}")
    try:
        result = educore_translator.translate(model, document, source_format, target, min_score)
    except educore_translator.TranslationRequestError as error:
        return _problem(error.status, error.code, str(error), **error.details)
    validation = result["report"]["validation"]
    if strict and not validation["valid"]:
        return _invalid_translation(result)
    summary = result["report"]["summary"]
    headers = {"X-Mapping-Source": "educore-generic", "X-Source-Format": result["report"]["source"], "X-Target-Format": target,
               "X-Fields-Mapped": f"{summary['fieldsMapped']}/{summary['fieldsTotal']}",
               "X-Validation-Errors": str(len(validation["errors"])), "X-Validation-Warnings": str(len(validation["warnings"])),
               "Access-Control-Expose-Headers": "X-Mapping-Source, X-Source-Format, X-Target-Format, X-Fields-Mapped, "
                                                "X-Validation-Errors, X-Validation-Warnings",
               "Vary": "Accept"}
    if report or not validation["valid"]:
        return JSONResponse(content=result, headers=headers)
    return JSONResponse(content=result["document"], headers=headers, media_type=educore_translator.content_type(target))


def translate_case_document(case_input: CASEInput, target_format: str = "ieee_scd"):
    """Common translation logic for both formats."""
    start_time = time.time()
    
    logger.info(f"Starting CASE to {target_format.upper()} translation")
    
    # Extract base IRI from CFDocument if available
    base_iri = case_input.CFDocument.uri or f"#{case_input.CFDocument.identifier}"
    if base_iri.startswith("#"):
        base_iri = base_iri[1:] if len(base_iri) > 1 else None
    
    # Translate CFDocument
    logger.info(f"Translating CFDocument: {case_input.CFDocument.identifier}")
    framework = translate_cf_document(case_input.CFDocument, target_format)
    
    # Translate CFItems
    num_items = len(case_input.CFItems)
    logger.info(f"Translating {num_items} CFItems")
    competencies = [
        translate_cf_item(item, base_iri, target_format) for item in case_input.CFItems
    ]
    logger.info(f"Successfully processed {num_items} CFItems")
    
    # Translate CFAssociations
    num_associations = len(case_input.CFAssociations)
    logger.info(f"Translating {num_associations} CFAssociations")
    association_results = []
    for assoc in case_input.CFAssociations:
        assoc_translations = translate_cf_association(assoc, base_iri, target_format)
        association_results.extend(assoc_translations)
    logger.info(f"Successfully processed {num_associations} CFAssociations")
    
    # Build context based on target format
    if target_format == "asn_ctdl":
        context = {
            "ceasn": "https://purl.org/ctdlasn/terms/",
            "skos": "http://www.w3.org/2004/02/skos/core#",
            "@vocab": "https://purl.org/ctdlasn/terms/"
        }
    else:
        context = {
            "scd": "https://w3id.org/skill-credential/",
            "@vocab": "https://w3id.org/skill-credential/"
        }
    
    # For ASN-CTDL, associations are embedded in competencies, so we need to merge
    if target_format == "asn_ctdl":
        # Create a map of competencies by ID
        competency_map = {comp["@id"]: comp for comp in competencies}
        
        # Merge association data into competencies
        for assoc_data in association_results:
            comp_id = assoc_data["@id"]
            if comp_id in competency_map:
                # Merge properties
                for key, value in assoc_data.items():
                    if key != "@id" and key != "@type":
                        if key in competency_map[comp_id]:
                            # Handle multiple values
                            if not isinstance(competency_map[comp_id][key], list):
                                competency_map[comp_id][key] = [competency_map[comp_id][key]]
                            if isinstance(value, list):
                                competency_map[comp_id][key].extend(value)
                            else:
                                competency_map[comp_id][key].append(value)
                        else:
                            competency_map[comp_id][key] = value
        
        competencies = list(competency_map.values())
        graph = [framework] + competencies
    else:
        graph = [framework] + competencies + association_results
    
    # Build the final JSON-LD document
    result = {
        "@context": context,
        "@graph": graph
    }
    
    elapsed_time = time.time() - start_time
    logger.info(f"Translation completed in {elapsed_time:.3f} seconds")
    logger.info(f"Summary: {num_items} items, {num_associations} associations processed")
    
    return result


@app.post("/translate")
async def translate_case(
    case_input: CASEInput,
    request: Request,
    accept: Optional[str] = Header(None, alias="Accept")
):
    """
    Translate a CASE JSON document to IEEE SCD or ASN-CTDL JSON-LD format.
    
    Uses HTTP Accept header to determine output format:
    - Accept: application/ld+json; profile="https://opensource.ieee.org/scd/scd/-/blob/main/resources/context.jsonld" for IEEE SCD
    - Accept: application/ld+json; profile="https://purl.org/ctdlasn/terms/" for ASN-CTDL
    
    If no Accept header is provided, defaults to IEEE SCD.
    
    Accepts a full CASE document with CFDocument, CFItems, and CFAssociations.
    Returns a JSON-LD document with @context and @graph containing the translated data.
    Content-Type header includes the profile URI of the returned format.
    """
    try:
        # Parse Accept header to determine target format
        target_format, profile_uri = parse_accept_header(accept)
        
        # Translate the document
        result = translate_case_document(case_input, target_format)
        
        # Create response with appropriate Content-Type header
        content_type = get_content_type_header(target_format)
        return JSONResponse(
            content=result,
            headers={"Content-Type": content_type}
        )
    except Exception as e:
        logger.error(f"Translation failed: {str(e)}", exc_info=True)
        raise HTTPException(status_code=400, detail=f"Translation error: {str(e)}")


TARGET_FORMATS = ("case", "ieee_scd", "asn_ctdl")


def case_to_dict(case_input: CASEInput) -> Dict[str, Any]:
    return case_input.model_dump(exclude_none=True)


def convert_document(document: Dict[str, Any], source_format: str = "auto", target_format: str = "ieee_scd"):
    """Translate any supported format to any other, using CASE as the pivot.

    Returns (result, detected_source_format).
    """
    if target_format not in TARGET_FORMATS:
        raise HTTPException(status_code=400, detail=f"target_format must be one of {', '.join(TARGET_FORMATS)}")
    try:
        if not source_format or source_format == "auto":
            source_format = detect_source_format(document)
        elif source_format not in SOURCE_FORMATS:
            raise HTTPException(status_code=400, detail=f"source_format must be 'auto' or one of {', '.join(SOURCE_FORMATS)}")
        case_data = to_case(document, source_format)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    try:
        case_input = CASEInput(**case_data)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Input read as {source_format} but is not a valid document: {str(e)}"
        )

    if target_format == "case":
        return case_to_dict(case_input), source_format
    return translate_case_document(case_input, target_format), source_format


# Export: the file extension and media type each target format is saved as.
# CASE is plain JSON (a CFPackage); IEEE SCD and ASN-CTDL are JSON-LD, with the format's profile on the media type.
EXPORT_EXTENSIONS = {"case": "json", "ieee_scd": "jsonld", "asn_ctdl": "jsonld"}


def export_media_type(target_format: str) -> str:
    return "application/json" if target_format == "case" else get_content_type_header(target_format)


def _document_title(result: Dict[str, Any]) -> Optional[str]:
    """The framework's title from a translated document: CFDocument.title, or the name on its JSON-LD framework node."""
    if isinstance(result.get("CFDocument"), dict):
        return result["CFDocument"].get("title")
    for node in result.get("@graph", []):
        if isinstance(node, dict) and str(node.get("@type", "")).endswith("CompetencyFramework"):
            name = node.get("ceasn:name") or node.get("scd:name") or node.get("name")
            if isinstance(name, dict):  # a tagged string {"@value", "@language"}, or a language map {"en-US": "..."}
                name = name["@value"] if "@value" in name else next(iter(name.values()), None)
            return name if isinstance(name, str) else None
    return None


def export_filename(result: Dict[str, Any], target_format: str) -> str:
    """e.g. 'cps-media-ai-literacy.jsonld': the framework title as a slug, then .json (CASE) or .jsonld (IEEE SCD, ASN-CTDL)."""
    slug = re.sub(r"[^a-z0-9]+", "-", (_document_title(result) or "translation").lower()).strip("-")[:80] or "translation"
    return f"{slug}.{EXPORT_EXTENSIONS.get(target_format, 'json')}"


def _converted_response(result: Dict[str, Any], source_format: str, target_format: str, download: bool = False):
    headers = {"Content-Type": export_media_type(target_format), "X-Source-Format": source_format, "X-Target-Format": target_format}
    if not download:
        return JSONResponse(content=result, headers=headers)
    # A file to save: indented, UTF-8 as written (no \u escapes), with a filename in the right format.
    filename = export_filename(result, target_format)
    headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    headers["X-Export-Filename"] = filename
    headers["Access-Control-Expose-Headers"] = "Content-Disposition, X-Export-Filename, X-Source-Format, X-Target-Format, X-Mapping-Source"
    body = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    return Response(content=body.encode("utf-8"), media_type=None, headers=headers)


@app.post("/translate/convert")
async def translate_convert(
    document: Dict[str, Any],
    source_format: str = "auto",
    target_format: str = "ieee_scd",
    download: bool = False,
):
    """
    Translate between any of CASE, IEEE SCD and ASN-CTDL.

    The body is the input document as-is. Query parameters:
    - source_format: auto (default), case, ieee_scd or asn_ctdl
    - target_format: case, ieee_scd (default) or asn_ctdl
    - download: true returns the result as a file to save: indented, with Content-Disposition naming it
      <framework-title>.json (CASE) or .jsonld (IEEE SCD, ASN-CTDL) (also given in X-Export-Filename)
    - mapping: educore or static (ASN-CTDL output; see /graph-mapping)

    Non-CASE input is first read into CASE, then translated to the target.
    The detected source format is returned in the X-Source-Format header.
    """
    try:
        result, detected = convert_document(document, source_format, target_format)
        return _converted_response(result, detected, target_format, download)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Conversion failed: {str(e)}", exc_info=True)
        raise HTTPException(status_code=400, detail=f"Translation error: {str(e)}")


@app.post("/translate/case-to-ieee")
async def translate_case_to_ieee(case_input: CASEInput):
    """
    Translate a CASE JSON document to IEEE SCD JSON-LD format.
    
    DEPRECATED: Use POST /translate with Accept header instead.
    This endpoint is maintained for backward compatibility.
    
    Accepts a full CASE document with CFDocument, CFItems, and CFAssociations.
    Returns a JSON-LD document with @context and @graph containing the translated data.
    """
    try:
        result = translate_case_document(case_input, "ieee_scd")
        content_type = get_content_type_header("ieee_scd")
        return JSONResponse(
            content=result,
            headers={"Content-Type": content_type}
        )
    except Exception as e:
        logger.error(f"Translation failed: {str(e)}", exc_info=True)
        raise HTTPException(status_code=400, detail=f"Translation error: {str(e)}")


@app.post("/translate/case-to-asn")
async def translate_case_to_asn(case_input: CASEInput):
    """
    Translate a CASE JSON document to ASN-CTDL JSON-LD format.
    
    DEPRECATED: Use POST /translate with Accept header instead.
    This endpoint is maintained for backward compatibility.
    
    Accepts a full CASE document with CFDocument, CFItems, and CFAssociations.
    Returns a JSON-LD document with @context and @graph containing the translated data.
    """
    try:
        result = translate_case_document(case_input, "asn_ctdl")
        content_type = get_content_type_header("asn_ctdl")
        return JSONResponse(
            content=result,
            headers={"Content-Type": content_type}
        )
    except Exception as e:
        logger.error(f"Translation failed: {str(e)}", exc_info=True)
        raise HTTPException(status_code=400, detail=f"Translation error: {str(e)}")


@app.post("/translate/upload-file")
async def translate_uploaded_file(
    file: UploadFile = File(..., description="Input file to translate (JSON, CSV, or Excel)"),
    target_format: Optional[str] = Form(None, description="Target format: 'ieee_scd' or 'asn_ctdl' (deprecated: use Accept header)"),
    input_format: Optional[str] = Form(None, description="Input format override: 'json', 'csv', or 'excel' (auto-detected if not specified)"),
    source_format: Optional[str] = Form(None, description="Source standard for JSON files: 'auto' (default), 'case', 'ieee_scd' or 'asn_ctdl'"),
    request: Request = None,
    accept: Optional[str] = Header(None, alias="Accept")
):
    """
    Translate an input file to IEEE SCD or ASN-CTDL JSON-LD format.
    
    Accepts multiple file formats:
    - JSON: CASE 1.1 format (.json)
    - CSV: Tabular data with columns for competencies (.csv)
    - Excel: Multi-sheet workbook with CFDocument, CFItems, CFAssociations sheets (.xlsx, .xls)
    
    Returns a JSON-LD document with @context and @graph containing the translated data.
    """
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="Filename is required")
        
        # Read file content
        content = await file.read()
        
        # Detect or use specified format
        detected_format = input_format or detect_file_format(file.filename)
        
        # Parse file based on format
        try:
            case_data = parse_uploaded_file(content, file.filename, detected_format)
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"File parsing error: {str(e)}", exc_info=True)
            raise HTTPException(
                status_code=400,
                detail=f"Error parsing {detected_format.upper()} file: {str(e)}"
            )
        
        # Determine target format from form parameter or Accept header
        if target_format:
            if target_format not in TARGET_FORMATS:
                raise HTTPException(status_code=400, detail=f"target_format must be one of {', '.join(TARGET_FORMATS)}")
        else:
            target_format, profile_uri = parse_accept_header(accept)

        # CSV/Excel are always converted to CASE; JSON may be any supported standard
        src = (source_format or "auto") if detected_format == "json" else "case"
        result, detected_source = convert_document(case_data, src, target_format)
        return _converted_response(result, detected_source, target_format)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"File translation failed: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Translation error: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

