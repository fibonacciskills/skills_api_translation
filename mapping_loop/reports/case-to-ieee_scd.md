# case -> CEDS -> ieee_scd: mapping loop report

Run 2026-12-16T09:08:07 with the sssom_loop lexical heuristic proposer, source classes CFDocumentDType,CFItemDType,CFAssociationDType, minimum path score 0.3.

| Round | Fields | Failing |
|---|---|---|
| 1 | 54 | 21 |
| 2 | 54 | 0 |

Final state: 3 SSSOM row, 39 no counterpart, 12 via CEDS.

SSSOM file: `mappings\case-to-ieee_scd.sssom.tsv`

| Source property | Target property | Via | Score | Checks |
|---|---|---|---|---|
| case:CFDocumentDType/CFPackageURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/adoptionStatus | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/caseVersion | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/creator | sssom:NoTermFound | SSSOM | 0.98 | pass |
| case:CFDocumentDType/description | scd:CompetencyFramework/description | CEDS P000697 Competency Framework Description | 0.90 | pass |
| case:CFDocumentDType/extensions | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/frameworkType | sssom:NoTermFound | SSSOM | 0.98 | pass |
| case:CFDocumentDType/identifier | sssom:NoTermFound | SSSOM | 0.97 | pass |
| case:CFDocumentDType/language | sssom:NoTermFound | SSSOM | 0.97 | pass |
| case:CFDocumentDType/lastChangeDateTime | sssom:NoTermFound | SSSOM | 0.97 | pass |
| case:CFDocumentDType/licenseURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/notes | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/officialSourceURL | scd:CompetencyFramework/authoritativeSource | CEDS P001907 Competency Framework Source URL | 0.90 | pass (datatype not checked (raw spec gives uri -> none)) |
| case:CFDocumentDType/publisher | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/statusEndDate | scd:CompetencyFramework/endDate | CEDS P000701 Competency Framework Valid End Date | 0.72 | pass (datatype not checked (raw spec gives date -> none)) |
| case:CFDocumentDType/statusStartDate | scd:CompetencyFramework/startDate | CEDS P000700 Competency Framework Valid Start Date | 0.72 | pass (datatype not checked (raw spec gives date -> none)) |
| case:CFDocumentDType/subject | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/subjectURI | sssom:NoTermFound | SSSOM | 0.97 | pass |
| case:CFDocumentDType/title | scd:CompetencyFramework/name | CEDS P000694 Competency Framework Title | 0.90 | pass |
| case:CFDocumentDType/uri | scd:CompetencyFramework/id | CEDS P000693 Competency Framework Identifier URI | 0.40 | pass |
| case:CFDocumentDType/version | scd:CompetencyFramework/version | SSSOM | 0.60 | pass |
| case:CFItemDType/CFDocumentURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFItemDType/CFItemType | scd:CompetencyDefinition/typeLabel | SSSOM | 0.42 | pass |
| case:CFItemDType/CFItemTypeURI | sssom:NoTermFound | SSSOM | 0.80 | pass |
| case:CFItemDType/abbreviatedStatement | scd:CompetencyDefinition/name | CEDS P001409 Competency Definition Short Name | 0.90 | pass |
| case:CFItemDType/alternativeLabel | sssom:NoTermFound | SSSOM | 0.99 | pass |
| case:CFItemDType/conceptKeywords | sssom:NoTermFound | SSSOM | 0.96 | pass |
| case:CFItemDType/conceptKeywordsURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFItemDType/educationLevel | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFItemDType/extensions | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFItemDType/fullStatement | scd:CompetencyDefinition/description | CEDS P000690 Competency Definition Statement | 0.56 | pass |
| case:CFItemDType/humanCodingScheme | scd:CompetencyDefinition/referenceCode | CEDS P000692 Competency Definition Code | 0.72 | pass |
| case:CFItemDType/identifier | sssom:NoTermFound | SSSOM | 0.97 | pass |
| case:CFItemDType/language | sssom:NoTermFound | SSSOM | 0.96 | pass |
| case:CFItemDType/lastChangeDateTime | sssom:NoTermFound | SSSOM | 0.97 | pass |
| case:CFItemDType/licenseURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFItemDType/listEnumeration | sssom:NoTermFound | SSSOM | 0.99 | pass |
| case:CFItemDType/notes | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFItemDType/statusEndDate | scd:CompetencyDefinition/endDate | CEDS P001511 Competency Definition Valid End Date | 0.72 | pass (datatype not checked (raw spec gives date -> none)) |
| case:CFItemDType/statusStartDate | scd:CompetencyDefinition/startDate | CEDS P001512 Competency Definition Valid Start Date | 0.72 | pass (datatype not checked (raw spec gives date -> none)) |
| case:CFItemDType/subject | sssom:NoTermFound | SSSOM | 0.98 | pass |
| case:CFItemDType/subjectURI | sssom:NoTermFound | SSSOM | 0.95 | pass |
| case:CFItemDType/uri | sssom:NoTermFound | SSSOM | 0.97 | pass |
| case:CFAssociationDType/CFAssociationGroupingURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/CFDocumentURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/associationType | scd:ResourceAssociation/associationType | SSSOM | 0.87 | pass (datatype not checked (raw spec gives none -> ref)) |
| case:CFAssociationDType/destinationNodeURI | scd:ResourceAssociation/destination | CEDS P001404 Competency Association Destination Node URI | 0.50 | pass |
| case:CFAssociationDType/extensions | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/identifier | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/lastChangeDateTime | sssom:NoTermFound | SSSOM | 0.85 | pass |
| case:CFAssociationDType/notes | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/originNodeURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/sequenceNumber | sssom:NoTermFound | SSSOM | 0.99 | pass |
| case:CFAssociationDType/uri | sssom:NoTermFound | SSSOM | 0.97 | pass |

## Required target properties nothing writes

The target's raw spec requires these, and no source property in scope fits them. They are findings about the two standards, not failures of the loop.

- scd:ResourceAssociation/id (from case:CFAssociationDType)
- scd:ResourceAssociation/source (from case:CFAssociationDType)
- scd:CompetencyDefinition/competencyLevel (from case:CFItemDType)
- scd:CompetencyDefinition/competencyStatement (from case:CFItemDType)
- scd:CompetencyDefinition/hasCriterion (from case:CFItemDType)
- scd:CompetencyDefinition/hasRubric (from case:CFItemDType)
- scd:CompetencyDefinition/id (from case:CFItemDType)

## What failed in round 1

- `case:CFAssociationDType/CFAssociationGroupingURI`: sssom:NoTermFound, but scd:ResourceAssociation requires scd:ResourceAssociation/id, scd:ResourceAssociation/source, which nothing writes, and this property's datatype fits
- `case:CFAssociationDType/CFDocumentURI`: sssom:NoTermFound, but scd:ResourceAssociation requires scd:ResourceAssociation/id, scd:ResourceAssociation/source, which nothing writes, and this property's datatype fits
- `case:CFAssociationDType/extensions`: sssom:NoTermFound, but scd:ResourceAssociation requires scd:ResourceAssociation/id, scd:ResourceAssociation/source, which nothing writes, and this property's datatype fits
- `case:CFAssociationDType/originNodeURI`: sssom:NoTermFound, but scd:ResourceAssociation requires scd:ResourceAssociation/id, scd:ResourceAssociation/source, which nothing writes, and this property's datatype fits
- `case:CFAssociationDType/uri`: sssom:NoTermFound, but scd:ResourceAssociation requires scd:ResourceAssociation/id, scd:ResourceAssociation/source, which nothing writes, and this property's datatype fits
- `case:CFItemDType/CFDocumentURI`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyLevel, scd:CompetencyDefinition/hasCriterion, scd:CompetencyDefinition/hasRubric, scd:CompetencyDefinition/id, which nothing writes, and this property's datatype fits
- `case:CFItemDType/CFItemTypeURI`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyLevel, scd:CompetencyDefinition/hasCriterion, scd:CompetencyDefinition/hasRubric, scd:CompetencyDefinition/id, which nothing writes, and this property's datatype fits
- `case:CFItemDType/alternativeLabel`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyStatement, which nothing writes, and this property's datatype fits
- `case:CFItemDType/conceptKeywords`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyStatement, which nothing writes, and this property's datatype fits
- `case:CFItemDType/conceptKeywordsURI`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyLevel, scd:CompetencyDefinition/hasCriterion, scd:CompetencyDefinition/hasRubric, scd:CompetencyDefinition/id, which nothing writes, and this property's datatype fits
- `case:CFItemDType/educationLevel`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyStatement, which nothing writes, and this property's datatype fits
- `case:CFItemDType/extensions`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyLevel, scd:CompetencyDefinition/hasCriterion, scd:CompetencyDefinition/hasRubric, scd:CompetencyDefinition/id, which nothing writes, and this property's datatype fits
- `case:CFItemDType/identifier`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyStatement, which nothing writes, and this property's datatype fits
- `case:CFItemDType/language`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyStatement, which nothing writes, and this property's datatype fits
- `case:CFItemDType/lastChangeDateTime`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyStatement, which nothing writes, and this property's datatype fits
- `case:CFItemDType/licenseURI`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyLevel, scd:CompetencyDefinition/hasCriterion, scd:CompetencyDefinition/hasRubric, scd:CompetencyDefinition/id, which nothing writes, and this property's datatype fits
- `case:CFItemDType/listEnumeration`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyStatement, which nothing writes, and this property's datatype fits
- `case:CFItemDType/notes`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyStatement, which nothing writes, and this property's datatype fits
- `case:CFItemDType/subject`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyStatement, which nothing writes, and this property's datatype fits
- `case:CFItemDType/subjectURI`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyLevel, scd:CompetencyDefinition/hasCriterion, scd:CompetencyDefinition/hasRubric, scd:CompetencyDefinition/id, which nothing writes, and this property's datatype fits
- `case:CFItemDType/uri`: sssom:NoTermFound, but scd:CompetencyDefinition requires scd:CompetencyDefinition/competencyLevel, scd:CompetencyDefinition/hasCriterion, scd:CompetencyDefinition/hasRubric, scd:CompetencyDefinition/id, which nothing writes, and this property's datatype fits
