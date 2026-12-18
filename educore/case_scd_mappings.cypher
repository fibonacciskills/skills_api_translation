// =====================================================================
// CASE 1.1 -> IEEE SCD (1484.20.3) mappings for the EDUcore graph, through CEDS
// Companion to case_ctdlasn_mappings.cypher; the fact-check table is
// mappings/case-to-ieee_scd.ceds-review.csv.
//
// Why: EDUcore links CASE properties and SCD properties to CEDS cards, but the
// judge's links do not line up into a usable CASE -> CEDS -> SCD path:
//   * the judge sends CEDS P000690 (Competency Definition Statement) to SCD
//     CompetencyDefinition/description, and links nothing to competencyStatement,
//     the property SCD requires for the statement;
//   * it routes CFItem uri to the Competency FRAMEWORK identifier card, and
//     CFItem alternativeLabel to the same Short Name card as abbreviatedStatement;
//   * it has no CASE edge for title, description, version or the status dates.
// This script supplies one reviewed path per field, on the same CEDS cards.
//
// What this does
//   Part 1  Hub edges. For each field, attach the CASE property AND the SCD
//           property to the SAME CEDS card.
//   Part 2  Translator rules: @id identity, a fallback for hierarchyCode, and
//           CASE language -> the language tag of SCD's rdf:langString values
//           (SCD has no language property). Stored as :TranslatorRule nodes.
//   Part 3  Check queries.
//
// Needs: the CASE and SCD forged nodes (caseStableId 'case:<Type>/<field>',
// SCD stableId 'scd:<Class>/<property>') and the CEDS 14.0.0.0 property cards
// in the Competency Framework, Competency Definition and Competency Definition
// Association domains.
//
// Verified 2026-12-18 on GOLD_261217 (CEDS hub 14.0.0.0): every card exists.
// Expected: 3a lists only CFPckgItemDType/CFDocumentURI, which CASE does not
// define; 3b 33 chains (17 fields for the plain and package CASE types, less
// that one); 3c 6 rules.
//
// Every edge written here is tagged mappingSource 'case-scd-translator'.
// MERGE keys on that tag, so the script never touches the judge's edges or the
// CTDL-ASN script's edges, and can be re-run safely. To undo: see the last block.
//
// EDUcore is a forged build: hand writes are lost on the next build. Re-run this
// after a rebuild, and send the rows to the EDUcore maintainers as a recipe input.
//
// How to run: as case_ctdlasn_mappings.cypher (Neo4j Browser with the multi
// statement editor, or cypher-shell with each :param on one line).
// =====================================================================


// ---------------------------------------------------------------------
// Part 1. Hub edges
// Each row: CASE entity + field, SCD property, CEDS card, and the relation for
// each hop. Written for the plain CASE type and the package type (CFPckg...).
//   status 'fix'  the static translator writes a property SCD does not define,
//                 or the wrong one; this row is the correct target
//   status 'same' the static translator already writes this property
//   status 'add'  the static translator writes nothing for this field
// ---------------------------------------------------------------------

:param rows => [
  // CFDocument -> scd:CompetencyFramework (CEDS domain: Competency Framework)
  {entity:'Document', field:'title',             scd:'scd:CompetencyFramework/name',                ceds:'P000694', cedsDomain:'Competency Framework', caseRel:'EXACT_MATCH', scdRel:'EXACT_MATCH', status:'same'},
  {entity:'Document', field:'description',       scd:'scd:CompetencyFramework/description',         ceds:'P000697', cedsDomain:'Competency Framework', caseRel:'EXACT_MATCH', scdRel:'EXACT_MATCH', status:'same'},
  {entity:'Document', field:'version',           scd:'scd:CompetencyFramework/version',             ceds:'P000695', cedsDomain:'Competency Framework', caseRel:'EXACT_MATCH', scdRel:'EXACT_MATCH', status:'same'},
  {entity:'Document', field:'officialSourceURL', scd:'scd:CompetencyFramework/authoritativeSource', ceds:'P001907', cedsDomain:'Competency Framework', caseRel:'EXACT_MATCH', scdRel:'EXACT_MATCH', status:'fix'},
  {entity:'Document', field:'statusStartDate',   scd:'scd:CompetencyFramework/startDate',           ceds:'P000700', cedsDomain:'Competency Framework', caseRel:'EXACT_MATCH', scdRel:'CLOSE_MATCH', status:'add'},
  {entity:'Document', field:'statusEndDate',     scd:'scd:CompetencyFramework/endDate',             ceds:'P000701', cedsDomain:'Competency Framework', caseRel:'EXACT_MATCH', scdRel:'CLOSE_MATCH', status:'add'},

  // CFItem -> scd:CompetencyDefinition (CEDS domain: Competency Definition)
  {entity:'Item', field:'fullStatement',        scd:'scd:CompetencyDefinition/competencyStatement',    ceds:'P000690', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', scdRel:'EXACT_MATCH', status:'fix'},
  {entity:'Item', field:'abbreviatedStatement', scd:'scd:CompetencyDefinition/name',                   ceds:'P001409', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', scdRel:'EXACT_MATCH', status:'fix'},
  {entity:'Item', field:'humanCodingScheme',    scd:'scd:CompetencyDefinition/referenceCode',          ceds:'P000692', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', scdRel:'CLOSE_MATCH', status:'fix'},
  {entity:'Item', field:'CFItemType',           scd:'scd:CompetencyDefinition/typeLabel',              ceds:'P000691', cedsDomain:'Competency Definition', caseRel:'CLOSE_MATCH', scdRel:'CLOSE_MATCH', status:'fix'},
  {entity:'Item', field:'CFItemTypeURI',        scd:'scd:CompetencyDefinition/type',                   ceds:'P001757', cedsDomain:'Competency Definition', caseRel:'CLOSE_MATCH', scdRel:'CLOSE_MATCH', status:'add'},
  {entity:'Item', field:'statusStartDate',      scd:'scd:CompetencyDefinition/startDate',              ceds:'P001512', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', scdRel:'CLOSE_MATCH', status:'add'},
  {entity:'Item', field:'statusEndDate',        scd:'scd:CompetencyDefinition/endDate',                ceds:'P001511', cedsDomain:'Competency Definition', caseRel:'EXACT_MATCH', scdRel:'CLOSE_MATCH', status:'add'},
  {entity:'Item', field:'CFDocumentURI',        scd:'scd:CompetencyDefinition/hasCompetencyFramework', ceds:'P600303', cedsDomain:'Competency Definition', caseRel:'CLOSE_MATCH', scdRel:'EXACT_MATCH', status:'add'},

  // CFAssociation -> scd:ResourceAssociation (CEDS domain: Competency Definition Association)
  {entity:'Association', field:'originNodeURI',      scd:'scd:ResourceAssociation/source',          ceds:'P001406', cedsDomain:'Competency Definition Association', caseRel:'EXACT_MATCH', scdRel:'CLOSE_MATCH', status:'fix'},
  {entity:'Association', field:'destinationNodeURI', scd:'scd:ResourceAssociation/destination',     ceds:'P001404', cedsDomain:'Competency Definition Association', caseRel:'EXACT_MATCH', scdRel:'CLOSE_MATCH', status:'fix'},
  {entity:'Association', field:'associationType',    scd:'scd:ResourceAssociation/associationType', ceds:'P000869', cedsDomain:'Competency Definition Association', caseRel:'CLOSE_MATCH', scdRel:'CLOSE_MATCH', status:'fix'}
  // Not mapped: CFAssociation CFDocumentURI -> scd:ResourceAssociation/hasCompetencyFramework. The only CEDS card
  // for it, P600303, also carries the CFItem row above, and a hub card cannot say which class a value belongs to,
  // so the two would cross (an item's framework written onto associations and the reverse).
];

// Shared edge properties. An authored edge carries no confidence, and
// matchBasis stays 'derived': it is a person's judgment, not something CASE or
// SCD published.
:param edge => {
  mappingSource: 'case-scd-translator',
  mappingKind: 'authored',
  matchBasis: 'derived',
  predicateAssertedBy: 'human',
  resolution: 'authored',
  mappingConfidence: null,
  objectSource: 'CEDS',
  objectVersion: '14.0.0.0'
};

// 1a. CASE property -> CEDS card (one statement per relationship type)
UNWIND $rows AS r
UNWIND ['CF' + r.entity + 'DType', 'CFPckg' + r.entity + 'DType'] AS t
MATCH (c:ForgedNode {_source:'CASE', caseStableId: 'case:' + t + '/' + r.field})
MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey: r.ceds, domainName: r.cedsDomain})
WITH c, h, r WHERE r.caseRel = 'EXACT_MATCH'
MERGE (c)-[e:EXACT_MATCH {mappingSource: $edge.mappingSource}]->(h)
SET e += $edge, e.predicate = 'exactMatch', e.subjectSource = 'CASE', e.subjectVersion = '1.1',
    e.translatorStatus = r.status,
    e.mappingRationale = 'case-scd-translator: CASE ' + r.field + ' is written to ' + r.scd + ' through this card.';

UNWIND $rows AS r
UNWIND ['CF' + r.entity + 'DType', 'CFPckg' + r.entity + 'DType'] AS t
MATCH (c:ForgedNode {_source:'CASE', caseStableId: 'case:' + t + '/' + r.field})
MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey: r.ceds, domainName: r.cedsDomain})
WITH c, h, r WHERE r.caseRel = 'CLOSE_MATCH'
MERGE (c)-[e:CLOSE_MATCH {mappingSource: $edge.mappingSource}]->(h)
SET e += $edge, e.predicate = 'closeMatch', e.subjectSource = 'CASE', e.subjectVersion = '1.1',
    e.translatorStatus = r.status,
    e.mappingRationale = 'case-scd-translator: CASE ' + r.field + ' is written to ' + r.scd + ' through this card.';

// 1b. SCD property -> the same CEDS card
UNWIND $rows AS r
MATCH (s:ForgedNode {_source:'SCD', stableId: r.scd})
MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey: r.ceds, domainName: r.cedsDomain})
WITH DISTINCT s, h, r.scdRel AS rel, r.status AS status WHERE rel = 'EXACT_MATCH'
MERGE (s)-[e:EXACT_MATCH {mappingSource: $edge.mappingSource}]->(h)
SET e += $edge, e.predicate = 'exactMatch', e.subjectSource = 'SCD', e.subjectVersion = '1484.20.3',
    e.translatorStatus = status,
    e.mappingRationale = 'case-scd-translator: ' + s.stableId + ' is the SCD side of this card.';

UNWIND $rows AS r
MATCH (s:ForgedNode {_source:'SCD', stableId: r.scd})
MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey: r.ceds, domainName: r.cedsDomain})
WITH DISTINCT s, h, r.scdRel AS rel, r.status AS status WHERE rel = 'CLOSE_MATCH'
MERGE (s)-[e:CLOSE_MATCH {mappingSource: $edge.mappingSource}]->(h)
SET e += $edge, e.predicate = 'closeMatch', e.subjectSource = 'SCD', e.subjectVersion = '1484.20.3',
    e.translatorStatus = status,
    e.mappingRationale = 'case-scd-translator: ' + s.stableId + ' is the SCD side of this card.';


// ---------------------------------------------------------------------
// Part 2. Translator rules (not hub mappings)
//   kind 'identity'      value becomes the JSON-LD @id (and so SCD's required id)
//   kind 'direct'        copy the value; no CEDS card exists for this pair
//   kind 'language-tag'  the value is the language of the object's rdf:langString
//                        values (SCD has no language property); writes nothing itself
// precedence 'fallback': used only when no other source writes that SCD property.
// ---------------------------------------------------------------------

:param rules => [
  {id:'doc-uri',   kind:'identity', caseIds:['case:CFDocumentDType/uri','case:CFPckgDocumentDType/uri'],       scd:'scd:CompetencyFramework/id',  note:'uri, else base IRI + identifier, becomes @id'},
  {id:'item-uri',  kind:'identity', caseIds:['case:CFItemDType/uri','case:CFPckgItemDType/uri'],               scd:'scd:CompetencyDefinition/id', note:'uri, else base IRI + identifier, becomes @id. The judge routes CFItem uri to the FRAMEWORK identifier card (P000693); this rule replaces it.'},
  {id:'assoc-uri', kind:'identity', caseIds:['case:CFAssociationDType/uri','case:CFPckgAssociationDType/uri'], scd:'scd:ResourceAssociation/id',  note:'uri, else base IRI + identifier, becomes @id'},
  {id:'item-hierarchyCode', kind:'direct', caseIds:['case:CFItemDType/hierarchyCode','case:CFPckgItemDType/hierarchyCode'], scd:'scd:CompetencyDefinition/referenceCode', precedence:'fallback', note:'not a CASE 1.1 CFItem field, but files send it; used only when humanCodingScheme is absent'},
  {id:'doc-language',  kind:'language-tag', caseIds:['case:CFDocumentDType/language','case:CFPckgDocumentDType/language'], scd:null, note:'tags name and description (rdf:langString) with this language'},
  {id:'item-language', kind:'language-tag', caseIds:['case:CFItemDType/language','case:CFPckgItemDType/language'],         scd:null, note:'tags competencyStatement, name and description (rdf:langString) with this language'}
];

UNWIND $rules AS r
MERGE (t:TranslatorRule {translator:'case-scd', ruleId: r.id})
SET t.kind = r.kind, t.note = r.note, t.targetFormat = 'ieee_scd',
    t.caseIds = r.caseIds, t.precedence = coalesce(r.precedence, 'normal')
WITH t, r
UNWIND r.caseIds AS cid
OPTIONAL MATCH (c:ForgedNode {_source:'CASE', caseStableId: cid})
OPTIONAL MATCH (s:ForgedNode {_source:'SCD', stableId: r.scd})
FOREACH (_ IN CASE WHEN c IS NULL THEN [] ELSE [1] END | MERGE (t)-[:READS]->(c))
FOREACH (_ IN CASE WHEN s IS NULL THEN [] ELSE [1] END | MERGE (t)-[:WRITES]->(s));

// Value lookups still needed (not mapped here):
//   associationType values (isChildOf, precedes, ...) -> SCD associationType concepts
//   CFItemTypeURI -> a skos:Concept for scd:CompetencyDefinition/type


// ---------------------------------------------------------------------
// Part 3. Checks
// ---------------------------------------------------------------------

// 3a. Rows that found no node. Expected: CFPckgItemDType/CFDocumentURI only.
//     Anything else means a name is wrong.
UNWIND $rows AS r
UNWIND ['CF' + r.entity + 'DType', 'CFPckg' + r.entity + 'DType'] AS t
OPTIONAL MATCH (c:ForgedNode {_source:'CASE', caseStableId: 'case:' + t + '/' + r.field})
OPTIONAL MATCH (s:ForgedNode {_source:'SCD', stableId: r.scd})
OPTIONAL MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey: r.ceds, domainName: r.cedsDomain})
WITH r, t, c, s, h WHERE c IS NULL OR s IS NULL OR h IS NULL
RETURN t + '/' + r.field AS caseField, r.scd AS scd, r.ceds AS card,
       c IS NOT NULL AS caseFound, s IS NOT NULL AS scdFound, h IS NOT NULL AS cardFound;

// 3b. Every CASE field -> SCD property through one CEDS card, using only this script's edges. Expect 33 rows.
MATCH (c:ForgedNode {_source:'CASE'})-[m1 {mappingSource:'case-scd-translator'}]->(h:HubReference)
      <-[m2 {mappingSource:'case-scd-translator'}]-(s:ForgedNode {_source:'SCD'})
RETURN c.caseStableId AS caseField, s.stableId AS scdProperty,
       h.canonicalKey AS cedsCard, h.name AS cedsConcept,
       type(m1) AS caseHop, type(m2) AS scdHop, m1.translatorStatus AS status
ORDER BY caseField;

// 3c. The rules. Expect 6 rows.
MATCH (t:TranslatorRule {translator:'case-scd'})
OPTIONAL MATCH (t)-[:READS]->(c)
OPTIONAL MATCH (t)-[:WRITES]->(s)
RETURN t.ruleId, t.kind, collect(DISTINCT c.caseStableId) AS reads, s.stableId AS writes, t.precedence, t.note
ORDER BY t.kind, t.ruleId;


// ---------------------------------------------------------------------
// Undo everything this script wrote
// ---------------------------------------------------------------------
// MATCH ()-[e {mappingSource:'case-scd-translator'}]->() DELETE e;
// MATCH (t:TranslatorRule {translator:'case-scd'}) DETACH DELETE t;
