// =====================================================================
// CASE 1.1 -> CTDL-ASN mappings for the EDUcore graph
// Source: https://github.com/fibonacciskills/skills_api_translation/blob/main/educore/case_ctdlasn_mappings.cypher
// Read by the translator app: api/graph_mappings.py runs queries 3b and 3c (its "EDUcore (CASE -> CEDS -> CTDL-ASN)" mapping).
//
// Why: EDUcore links CASE properties to CEDS cards, but bridges CTDL-ASN only to
// the CTDL hub, so it has no CASE -> CEDS -> CTDL-ASN path of its own. This script
// supplies the CTDL-ASN half on the same CEDS competency cards.
//
// What this does
//   Part 1  Hub edges. For each field mapping the translator uses, attach the
//           CASE property AND the CTDL-ASN property to the SAME CEDS
//           "Competency Framework / Definition" hub card. EDUcore can then
//           answer "CASE field -> ASN property" through one card, the way it
//           pairs every other standard.
//   Part 2  Translator rules. Things a hub card cannot say: @id identity,
//           association type -> ASN property (with direction), fields that
//           have no CEDS card, and a fallback for a field CASE 1.1 does not
//           define on items. Stored as separate :TranslatorRule nodes so they
//           never pass for EDUcore mappings.
//   Part 3  Check queries: what did not match, and the read queries the
//           translator runs.
//
// Needs: the CASE and CTDLASN forged nodes (caseStableId 'case:<Type>/<field>',
// CTDL-ASN stableId CURIEs such as 'ceasn:competencyText') and the CEDS 14.0.0.0
// property cards in the Competency Framework and Competency Definition domains.
//
// Verified 2026-12-15 against a copy of ed-core.org's graph (manifest
// educore-2026-10-30, CEDS hub 14.0.0.0): 51 chains (3b), 14 rules (3c), and
// one row without a node in 3a, CFPckgItemDType/CFDocumentURI, which is expected.
//
// Every edge written here is tagged mappingSource 'case-asn-translator'.
// MERGE keys on that tag, so the script never touches the judge's own edges
// and can be re-run safely. To undo: see the last block.
//
// Run against a copy of the graph you control. EDUcore is a forged build
// (manifest hash, build attestations): hand writes to a built graph are lost
// on the next build. For the shared graph, send these rows to the EDUcore
// maintainers as a recipe input instead.
//
// How to run
//   Neo4j Browser: turn on "Enable multi statement query editor" in settings,
//     paste the whole file and run it.
//   cypher-shell: it reads a :param only when the whole value is on one line,
//     so join each ":param name => ..." block onto a single line first (drop
//     the // comments inside it), then:
//       cypher-shell -u <user> -p <password> --format plain < case_ctdlasn_mappings.ready.cypher
//     Expected output: the 3a row above, 51 rows from 3b and 14 from 3c.
// =====================================================================


// ---------------------------------------------------------------------
// Part 1. Hub edges
// Each row: CASE entity + field, CTDL-ASN property, CEDS card, and the
// relation for each hop. A field is written for both the plain CASE type
// (CFItemDType) and the package type (CFPckgItemDType); rows whose CASE
// node doesn't exist are skipped (Part 3 lists them).
//   status 'existing' = the static (built-in) mapping already writes this field
//   status 'add'      = a field we agreed to add; only the EDUcore mapping writes it
// The status is stored on each CASE-side edge as translatorStatus.
// ---------------------------------------------------------------------

:param rows => [
  // CFDocument -> ceasn:CompetencyFramework (CEDS domain: Competency Framework)
  {entity:'Document', field:'title',              asn:'ceasn:name',                  ceds:'P000694', cedsDomain:'Competency Framework',  caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Document', field:'description',        asn:'ceasn:description',           ceds:'P000697', cedsDomain:'Competency Framework',  caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Document', field:'language',           asn:'ceasn:inLanguage',            ceds:'P000880', cedsDomain:'Competency Framework',  caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Document', field:'publisher',          asn:'ceasn:publisher',             ceds:'P000884', cedsDomain:'Competency Framework',  caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Document', field:'officialSourceURL',  asn:'ceasn:source',                ceds:'P001907', cedsDomain:'Competency Framework',  caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Document', field:'subject',            asn:'ceasn:localSubject',          ceds:'P000702', cedsDomain:'Competency Framework',  caseRel:'CLOSE_MATCH', asnRel:'CLOSE_MATCH', status:'existing'},
  {entity:'Document', field:'licenseURI',         asn:'ceasn:license',               ceds:'P000882', cedsDomain:'Competency Framework',  caseRel:'CLOSE_MATCH', asnRel:'CLOSE_MATCH', status:'existing'},
  {entity:'Document', field:'adoptionStatus',     asn:'ceasn:publicationStatusType', ceds:'P000698', cedsDomain:'Competency Framework',  caseRel:'CLOSE_MATCH', asnRel:'CLOSE_MATCH', status:'add'},
  {entity:'Document', field:'statusStartDate',    asn:'ceasn:dateValidFrom',         ceds:'P000700', cedsDomain:'Competency Framework',  caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'add'},
  {entity:'Document', field:'statusEndDate',      asn:'ceasn:dateValidUntil',        ceds:'P000701', cedsDomain:'Competency Framework',  caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'add'},
  {entity:'Document', field:'creator',            asn:'ceasn:creator',               ceds:'P000696', cedsDomain:'Competency Framework',  caseRel:'CLOSE_MATCH', asnRel:'CLOSE_MATCH', status:'add'},

  // CFItem -> ceasn:Competency (CEDS domain: Competency Definition)
  {entity:'Item', field:'fullStatement',          asn:'ceasn:competencyText',        ceds:'P000690', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Item', field:'abbreviatedStatement',   asn:'ceasn:competencyLabel',       ceds:'P001409', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Item', field:'conceptKeywords',        asn:'ceasn:conceptKeyword',        ceds:'P000887', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Item', field:'conceptKeywordsURI',     asn:'ceasn:conceptTerm',           ceds:'P000888', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Item', field:'humanCodingScheme',      asn:'ceasn:codedNotation',         ceds:'P000692', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Item', field:'CFItemType',             asn:'ceasn:competencyCategory',    ceds:'P000691', cedsDomain:'Competency Definition', caseRel:'CLOSE_MATCH', asnRel:'CLOSE_MATCH', status:'existing'},
  {entity:'Item', field:'language',               asn:'ceasn:inLanguage',            ceds:'P000881', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'existing'},
  {entity:'Item', field:'educationLevel',         asn:'ceasn:educationLevelType',    ceds:'P000725', cedsDomain:'Competency Definition', caseRel:'CLOSE_MATCH', asnRel:'CLOSE_MATCH', status:'existing'},
  {entity:'Item', field:'licenseURI',             asn:'ceasn:license',               ceds:'P000883', cedsDomain:'Competency Definition', caseRel:'CLOSE_MATCH', asnRel:'CLOSE_MATCH', status:'add'},
  {entity:'Item', field:'notes',                  asn:'ceasn:comment',               ceds:'P001249', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', asnRel:'CLOSE_MATCH', status:'add'},
  {entity:'Item', field:'statusStartDate',        asn:'ceasn:dateValidFrom',         ceds:'P001512', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'add'},
  {entity:'Item', field:'statusEndDate',          asn:'ceasn:dateValidUntil',        ceds:'P001511', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', asnRel:'EXACT_MATCH', status:'add'},
  {entity:'Item', field:'listEnumeration',        asn:'ceasn:listID',                ceds:'P001570', cedsDomain:'Competency Definition', caseRel:'CLOSE_MATCH', asnRel:'CLOSE_MATCH', status:'add'},
  {entity:'Item', field:'CFDocumentURI',          asn:'ceasn:isPartOf',              ceds:'P600303', cedsDomain:'Competency Definition', caseRel:'CLOSE_MATCH', asnRel:'EXACT_MATCH', status:'add'},
  {entity:'Item', field:'subjectURI',             asn:'ceasn:conceptTerm',           ceds:'P000888', cedsDomain:'Competency Definition', caseRel:'CLOSE_MATCH', asnRel:'EXACT_MATCH', status:'add'}
];

// Shared edge properties. Per EDUcore's contract an authored edge carries no
// confidence, and matchBasis stays 'derived': it is a person's judgment, not
// something CASE or CTDL-ASN published.
:param edge => {
  mappingSource: 'case-asn-translator',
  mappingKind: 'authored',
  matchBasis: 'derived',
  predicateAssertedBy: 'human',
  resolution: 'authored',
  mappingConfidence: null,
  objectSource: 'CEDS',
  objectVersion: '14.0.0.0'
};

// The four match edge types are separate statements because Cypher cannot
// take a relationship type as a parameter. Each statement is the same except
// for the type. MERGE keys on mappingSource so judge edges are never matched.

// 1a. CASE property -> CEDS card
UNWIND $rows AS r
UNWIND ['CF' + r.entity + 'DType', 'CFPckg' + r.entity + 'DType'] AS t
MATCH (c:ForgedNode {_source:'CASE', caseStableId: 'case:' + t + '/' + r.field})
MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey: r.ceds, domainName: r.cedsDomain})
WITH c, h, r WHERE r.caseRel = 'EXACT_MATCH'
MERGE (c)-[e:EXACT_MATCH {mappingSource: $edge.mappingSource}]->(h)
SET e += $edge, e.predicate = 'exactMatch', e.subjectSource = 'CASE', e.subjectVersion = '1.1',
    e.translatorStatus = r.status,
    e.mappingRationale = 'case-asn-translator: CASE ' + r.field + ' is written to ' + r.asn + ' through this card.';

UNWIND $rows AS r
UNWIND ['CF' + r.entity + 'DType', 'CFPckg' + r.entity + 'DType'] AS t
MATCH (c:ForgedNode {_source:'CASE', caseStableId: 'case:' + t + '/' + r.field})
MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey: r.ceds, domainName: r.cedsDomain})
WITH c, h, r WHERE r.caseRel = 'CLOSE_MATCH'
MERGE (c)-[e:CLOSE_MATCH {mappingSource: $edge.mappingSource}]->(h)
SET e += $edge, e.predicate = 'closeMatch', e.subjectSource = 'CASE', e.subjectVersion = '1.1',
    e.translatorStatus = r.status,
    e.mappingRationale = 'case-asn-translator: CASE ' + r.field + ' is written to ' + r.asn + ' through this card.';

// 1b. CTDL-ASN property -> the same CEDS card
UNWIND $rows AS r
MATCH (a:ForgedNode {_source:'CTDLASN', stableId: r.asn})
MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey: r.ceds, domainName: r.cedsDomain})
WITH DISTINCT a, h, r.asnRel AS rel, r.status AS status WHERE rel = 'EXACT_MATCH'
MERGE (a)-[e:EXACT_MATCH {mappingSource: $edge.mappingSource}]->(h)
SET e += $edge, e.predicate = 'exactMatch', e.subjectSource = 'CTDLASN', e.subjectVersion = '20260626',
    e.translatorStatus = status,
    e.mappingRationale = 'case-asn-translator: ' + a.stableId + ' is the CTDL-ASN side of this card.';

UNWIND $rows AS r
MATCH (a:ForgedNode {_source:'CTDLASN', stableId: r.asn})
MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey: r.ceds, domainName: r.cedsDomain})
WITH DISTINCT a, h, r.asnRel AS rel, r.status AS status WHERE rel = 'CLOSE_MATCH'
MERGE (a)-[e:CLOSE_MATCH {mappingSource: $edge.mappingSource}]->(h)
SET e += $edge, e.predicate = 'closeMatch', e.subjectSource = 'CTDLASN', e.subjectVersion = '20260626',
    e.translatorStatus = status,
    e.mappingRationale = 'case-asn-translator: ' + a.stableId + ' is the CTDL-ASN side of this card.';


// ---------------------------------------------------------------------
// Part 2. Translator rules (not hub mappings)
// :TranslatorRule is deliberately NOT a :ForgedNode, so EDUcore's tools and
// counts ignore it. Each rule points at the CASE node it reads and the
// CTDL-ASN node it writes.
//   kind 'identity'     value becomes the JSON-LD @id
//   kind 'direct'       copy the value; no CEDS card exists for this pair
//   kind 'association'  a CFAssociation of this type becomes a property on a
//                       competency. subjectEnd/objectEnd say which end of the
//                       association carries the property and which it points to.
// Stored on each rule:
//   caseIds     the CASE fields it reads, as written in the rule, including
//               fields with no forged CASE node (READS edges exist only where
//               the node does); the translator reads this list
//   precedence  'normal', or 'fallback': used only when no other source
//               writes that ASN property. When two sources write one
//               single-valued property, an exact CEDS match or a normal rule
//               wins over a close match, which wins over a fallback; list
//               values merge.
// ---------------------------------------------------------------------

:param rules => [
  // identity
  {id:'doc-uri',        kind:'identity', caseIds:['case:CFDocumentDType/uri','case:CFPckgDocumentDType/uri'],         asn:null, note:'uri, else base IRI + identifier, becomes @id'},
  {id:'item-uri',       kind:'identity', caseIds:['case:CFItemDType/uri','case:CFPckgItemDType/uri'],                 asn:null, note:'uri, else base IRI + identifier, becomes @id'},
  {id:'doc-identifier', kind:'direct',   caseIds:['case:CFDocumentDType/identifier','case:CFPckgDocumentDType/identifier'], asn:'ceasn:identifier', note:'existing: the framework @id is repeated as ceasn:identifier'},
  {id:'item-identifier',kind:'direct',   caseIds:['case:CFItemDType/identifier','case:CFPckgItemDType/identifier'],   asn:'ceasn:identifier', note:'existing: the competency @id is repeated as ceasn:identifier'},

  // fields with no CEDS competency card
  {id:'doc-modified',   kind:'direct', caseIds:['case:CFDocumentDType/lastChangeDateTime','case:CFPckgDocumentDType/lastChangeDateTime'], asn:'ceasn:dateModified', note:'existing'},
  {id:'item-modified',  kind:'direct', caseIds:['case:CFItemDType/lastChangeDateTime','case:CFPckgItemDType/lastChangeDateTime'],         asn:'ceasn:dateModified', note:'add'},
  {id:'item-altlabel',  kind:'direct', caseIds:['case:CFItemDType/alternativeLabel','case:CFPckgItemDType/alternativeLabel'],             asn:'skos:altLabel',      note:'existing. The judge links alternativeLabel to P001409 (close); this rule wins over it.'},
  {id:'doc-notes',      kind:'direct', caseIds:['case:CFDocumentDType/notes','case:CFPckgDocumentDType/notes'],                           asn:'ceasn:comment',      note:'add'},
  // hierarchyCode is NOT a CFItem field in CASE 1.1 (CFConcept, CFSubject and CFItemType have it), so there is no CASE node
  // to read and no CEDS card to cross. Files still send it on items and the static mapping writes it to codedNotation, so
  // this rule keeps that as a FALLBACK: it applies only when humanCodingScheme gives no codedNotation.
  {id:'item-hierarchyCode', kind:'direct', caseIds:['case:CFItemDType/hierarchyCode','case:CFPckgItemDType/hierarchyCode'], asn:'ceasn:codedNotation', precedence:'fallback', note:'existing in the static mapping; not a CASE 1.1 CFItem field; used only when humanCodingScheme is absent'},

  // association types. CASE reads: origin <associationType> destination.
  {id:'assoc-isChildOf',   kind:'association', caseIds:['case:CFAssociationDType/associationType/enum/isChildOf','case:CFPckgAssociationDType/associationType/enum/isChildOf'],     asn:'ceasn:isChildOf',             subjectEnd:'origin',      objectEnd:'destination', note:'existing'},
  {id:'assoc-precedes',    kind:'association', caseIds:['case:CFAssociationDType/associationType/enum/precedes','case:CFPckgAssociationDType/associationType/enum/precedes'],       asn:'ceasn:prerequisiteAlignment', subjectEnd:'destination', objectEnd:'origin',      note:'existing, direction corrected: the later competency names its prerequisite'},
  {id:'assoc-hasSkillLevel',kind:'association',caseIds:['case:CFAssociationDType/associationType/enum/hasSkillLevel','case:CFPckgAssociationDType/associationType/enum/hasSkillLevel'], asn:'asn:hasProgressionLevel',   subjectEnd:'origin',      objectEnd:'destination', note:'in the field-mapping CSV; the EDUcore mapping writes it, the static mapping writes a comment instead'},
  {id:'assoc-exactMatchOf',kind:'association', caseIds:['case:CFAssociationDType/associationType/enum/exactMatchOf','case:CFPckgAssociationDType/associationType/enum/exactMatchOf'], asn:'ceasn:exactAlignment',        subjectEnd:'origin',      objectEnd:'destination', note:'option from the review'},
  {id:'assoc-isRelatedTo', kind:'association', caseIds:['case:CFAssociationDType/associationType/enum/isRelatedTo','case:CFPckgAssociationDType/associationType/enum/isRelatedTo'],   asn:'skos:related',                subjectEnd:'origin',      objectEnd:'destination', note:'option from the review'}
];

UNWIND $rules AS r
MERGE (t:TranslatorRule {translator:'case-asn', ruleId: r.id})
SET t.kind = r.kind, t.subjectEnd = r.subjectEnd, t.objectEnd = r.objectEnd,
    t.note = r.note, t.targetFormat = 'asn_ctdl',
    t.caseIds = r.caseIds, t.precedence = coalesce(r.precedence, 'normal')
WITH t, r
UNWIND r.caseIds AS cid
OPTIONAL MATCH (c:ForgedNode {_source:'CASE', caseStableId: cid})
OPTIONAL MATCH (a:ForgedNode {_source:'CTDLASN', stableId: r.asn})
FOREACH (_ IN CASE WHEN c IS NULL THEN [] ELSE [1] END | MERGE (t)-[:READS]->(c))
FOREACH (_ IN CASE WHEN a IS NULL THEN [] ELSE [1] END | MERGE (t)-[:WRITES]->(a));

// Value lookups the translator still needs (not mapped here):
//   adoptionStatus values  -> publicationStatusType concepts
//   educationLevel strings -> educationLevelType concepts


// ---------------------------------------------------------------------
// Part 3. Checks
// ---------------------------------------------------------------------

// 3a. Rows that found no node (expect a few: e.g. CFPckgItemDType has no
//     CFDocumentURI). Anything else means a name is wrong.
UNWIND $rows AS r
UNWIND ['CF' + r.entity + 'DType', 'CFPckg' + r.entity + 'DType'] AS t
OPTIONAL MATCH (c:ForgedNode {_source:'CASE', caseStableId: 'case:' + t + '/' + r.field})
OPTIONAL MATCH (a:ForgedNode {_source:'CTDLASN', stableId: r.asn})
OPTIONAL MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey: r.ceds, domainName: r.cedsDomain})
WITH r, t, c, a, h WHERE c IS NULL OR a IS NULL OR h IS NULL
RETURN t + '/' + r.field AS caseField, r.asn AS asn, r.ceds AS card,
       c IS NOT NULL AS caseFound, a IS NOT NULL AS asnFound, h IS NOT NULL AS cardFound;

// 3b. The lookup the translator runs: every CASE field -> ASN property,
//     through one CEDS card, using only this translator's edges.
//     Expect 51 rows: 26 fields, each for the plain and the package CASE type,
//     less CFPckgItemDType/CFDocumentURI.
MATCH (c:ForgedNode {_source:'CASE'})-[m1 {mappingSource:'case-asn-translator'}]->(h:HubReference)
      <-[m2 {mappingSource:'case-asn-translator'}]-(a:ForgedNode {_source:'CTDLASN'})
RETURN c.caseStableId AS caseField, a.stableId AS asnProperty,
       h.canonicalKey AS cedsCard, h.name AS cedsConcept,
       type(m1) AS caseHop, type(m2) AS asnHop, m1.translatorStatus AS status
ORDER BY caseField;

// 3c. The rules the translator applies on top. Expect 14 rows.
MATCH (t:TranslatorRule {translator:'case-asn'})
OPTIONAL MATCH (t)-[:READS]->(c)
OPTIONAL MATCH (t)-[:WRITES]->(a)
RETURN t.ruleId, t.kind, collect(DISTINCT c.caseStableId) AS reads, t.caseIds AS caseIds, a.stableId AS writes,
       t.subjectEnd, t.objectEnd, t.precedence, t.note
ORDER BY t.kind, t.ruleId;


// ---------------------------------------------------------------------
// Undo everything this script wrote
// ---------------------------------------------------------------------
// MATCH ()-[e {mappingSource:'case-asn-translator'}]->() DELETE e;
// MATCH (t:TranslatorRule {translator:'case-asn'}) DETACH DELETE t;
