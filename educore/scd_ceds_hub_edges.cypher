// =====================================================================
// IEEE SCD (1484.20.3) -> CEDS hub edges that EDUcore is missing.
// Companion to case_scd_mappings.cypher, which covers the 17 SCD properties
// reached from CFDocument, CFItem and CFAssociation. This one adds the rest
// that CEDS 14 has a card for.
//
// On GOLD_261217, 43 of the 92 SCD properties have no CEDS edge. Seven have a
// CEDS card that fits:
//   declared    SCD publishes the CEDS term as its own (its termIri is the CEDS
//               IRI; the graph holds it as DECLARED_CORRESPONDENCE owl:sameAs)
//   definition  the SCD definition or NOTE says what the CEDS definition says
//   reviewed    a judgment: near in meaning, not the same
// CASE already reaches four of the seven cards (rubric category, weight,
// feedback, score), so those CASE -> CEDS -> SCD paths work once this has run.
//
// One statement, no :param. Paste it into Neo4j Browser on the graph's
// database, with write access. Safe to re-run: MERGE keys on mappingSource
// 'scd-ceds-hub', so no other edge is touched.
// Expected: 7 rows, every status 'written'. 'NOT WRITTEN' means the property or
// card was not found.
//
// EDUcore is a forged build: hand writes are lost on the next build. Re-run
// after a rebuild. Then run educore/export_snapshot.py to update the app.
// =====================================================================

UNWIND [
  {scd:'scd:RubricCriterion/category',              ceds:'P001469', domain:'Rubric Criterion',                  rel:'EXACT_MATCH', basis:'declared',   why:'SCD publishes this property as CEDS P001469 (termIri; owl:sameAs).'},
  {scd:'scd:RubricCriterionLevel/score',            ceds:'P001475', domain:'Rubric Criterion Level',            rel:'EXACT_MATCH', basis:'declared',   why:'SCD publishes this property as CEDS P001475 (termIri; owl:sameAs).'},
  {scd:'scd:RubricCriterion/weight',                ceds:'P001478', domain:'Rubric Criterion',                  rel:'EXACT_MATCH', basis:'definition', why:'SCD Table 8 NOTE 4 repeats the CEDS definition: numeric weight assigned to this rubric criterion, used for scored rubrics.'},
  {scd:'scd:RubricCriterionLevel/feedback',         ceds:'P001472', domain:'Rubric Criterion Level',            rel:'EXACT_MATCH', basis:'definition', why:'The SCD and CEDS definitions are the same text: predefined feedback relayed to the person or organization being evaluated.'},
  {scd:'scd:ResourceAssociation/weight',            ceds:'P001407', domain:'Competency Definition Association', rel:'EXACT_MATCH', basis:'definition', why:'SCD Table 4 NOTE 3 repeats the CEDS definition: relative significance this connection has for the destination node in a learning map.'},
  {scd:'scd:CompetencyFramework/resourceAssociation', ceds:'P600300', domain:'Competency Definition',           rel:'CLOSE_MATCH', basis:'reviewed',   why:'CEDS defines P600300 to include framework-to-framework associations, but its card sits on Competency Definition, not Competency Framework.'},
  {scd:'scd:CompetencyFramework/ownedBy',           ceds:'P000886', domain:'Competency Framework',              rel:'CLOSE_MATCH', basis:'reviewed',   why:'SCD: agent with an enforceable claim or legal title. CEDS: person or organization owning or managing rights. Managing rights is wider than owning.'}
] AS r
OPTIONAL MATCH (s:ForgedNode {_source:'SCD', stableId:r.scd})
OPTIONAL MATCH (h:HubReference {hubName:'CEDS', referenceTier:'property', canonicalKey:r.ceds, domainName:r.domain})
WITH r, s, h, {
  mappingSource:'scd-ceds-hub', mappingKind:'authored', matchBasis:'derived', resolution:'authored',
  predicateAssertedBy:'human', subjectSource:'SCD', subjectVersion:'1484.20.3',
  objectSource:'CEDS', objectVersion:'14.0.0.0',
  mappingRationale:'scd-ceds-hub (' + r.basis + '): ' + r.why
} AS props
FOREACH (_ IN CASE WHEN s IS NOT NULL AND h IS NOT NULL AND r.rel = 'EXACT_MATCH' THEN [1] ELSE [] END |
  MERGE (s)-[e:EXACT_MATCH {mappingSource:'scd-ceds-hub'}]->(h)
  SET e += props, e.predicate = 'exactMatch')
FOREACH (_ IN CASE WHEN s IS NOT NULL AND h IS NOT NULL AND r.rel = 'CLOSE_MATCH' THEN [1] ELSE [] END |
  MERGE (s)-[e:CLOSE_MATCH {mappingSource:'scd-ceds-hub'}]->(h)
  SET e += props, e.predicate = 'closeMatch')
RETURN r.scd AS scdProperty, r.rel AS relation, r.ceds AS cedsCard, h.name AS cedsName, r.basis AS basis,
       CASE WHEN s IS NULL OR h IS NULL THEN 'NOT WRITTEN' ELSE 'written' END AS status
ORDER BY status, scdProperty;

// ---------------------------------------------------------------------
// Check: CASE fields that now reach SCD through these edges. Expect 5 rows:
// the four rubric fields, and CFPackage CFAssociations.
// ---------------------------------------------------------------------
// MATCH (c:ForgedNode {_source:'CASE'})-[m1]->(h:HubReference {hubName:'CEDS'})<-[m2 {mappingSource:'scd-ceds-hub'}]-(s:ForgedNode {_source:'SCD'})
// RETURN c.stableId AS caseField, type(m1) AS caseHop, h.canonicalKey AS card, type(m2) AS scdHop, s.stableId AS scdProperty ORDER BY caseField;

// ---------------------------------------------------------------------
// Undo
// ---------------------------------------------------------------------
// MATCH (:ForgedNode {_source:'SCD'})-[e {mappingSource:'scd-ceds-hub'}]->(:HubReference) DELETE e;

// ---------------------------------------------------------------------
// Left out on purpose (36 properties)
//   No CEDS card for the idea: conformsTo, isSupportedBy, isReplacedBy, audience, grantableBy, method,
//     referenceCodeCatalog, hasSubframework, hasCriterion, isCompetencyDefinition, competencyLevel,
//     RubricCriterion/requires, ownedBy (definition, association), replaces and version where missing,
//     id (criterion, level).
//   CompetencyFramework/hasCompetencyDefinition and hasTopLevelCompetencyDefinitions: P600282 has no card on
//     Competency Framework, and the Competency Definition card already carries hasMember and hasPart.
//   startDate / endDate on criterion and level: CEDS has only the record dates (P001917, P001918), which say when
//     a record is active, not when the resource is valid.
// ---------------------------------------------------------------------
