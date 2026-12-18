# case -> CEDS -> asn_ctdl: mapping loop report

Run 2026-12-16T09:08:06 with the sssom_loop lexical heuristic proposer, source classes CFDocumentDType,CFItemDType,CFAssociationDType, minimum path score 0.3.

| Round | Fields | Failing |
|---|---|---|
| 1 | 54 | 33 |
| 2 | 54 | 0 |

Final state: 2 SSSOM row, 31 no counterpart, 21 via CEDS.

SSSOM file: `mappings\case-to-asn_ctdl.sssom.tsv`

| Source property | Target property | Via | Score | Checks |
|---|---|---|---|---|
| case:CFDocumentDType/CFPackageURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/adoptionStatus | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/caseVersion | sssom:NoTermFound | SSSOM | 0.97 | pass |
| case:CFDocumentDType/creator | ceasn:creator | CEDS P000696 Competency Framework Creator | 0.64 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFDocumentDType/description | ceasn:description | CEDS P000697 Competency Framework Description | 1.00 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFDocumentDType/extensions | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFDocumentDType/frameworkType | sssom:NoTermFound | SSSOM | 0.97 | pass |
| case:CFDocumentDType/identifier | ceasn:identifier | SSSOM | 0.60 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFDocumentDType/language | ceasn:inLanguage | CEDS P000880 Has Competency Framework Language | 1.00 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFDocumentDType/lastChangeDateTime | sssom:NoTermFound | SSSOM | 0.84 | pass |
| case:CFDocumentDType/licenseURI | ceasn:license | CEDS P000882 Competency Framework License | 0.64 | pass (datatype not checked (raw spec gives ref -> none)) |
| case:CFDocumentDType/notes | sssom:NoTermFound | SSSOM | 0.97 | pass |
| case:CFDocumentDType/officialSourceURL | ceasn:source | CEDS P001907 Competency Framework Source URL | 1.00 | pass (datatype not checked (raw spec gives uri -> none)) |
| case:CFDocumentDType/publisher | ceasn:publisher | CEDS P000884 Competency Framework Publisher | 1.00 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFDocumentDType/statusEndDate | ceasn:dateValidUntil | CEDS P000701 Competency Framework Valid End Date | 1.00 | pass (datatype not checked (raw spec gives date -> none)) |
| case:CFDocumentDType/statusStartDate | ceasn:dateValidFrom | CEDS P000700 Competency Framework Valid Start Date | 1.00 | pass (datatype not checked (raw spec gives date -> none)) |
| case:CFDocumentDType/subject | ceasn:localSubject | CEDS P000702 Competency Framework Subject | 0.64 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFDocumentDType/subjectURI | sssom:NoTermFound | SSSOM | 0.93 | pass |
| case:CFDocumentDType/title | ceasn:name | CEDS P000694 Competency Framework Title | 1.00 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFDocumentDType/uri | sssom:NoTermFound | SSSOM | 0.96 | pass |
| case:CFDocumentDType/version | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFItemDType/CFDocumentURI | ceasn:isPartOf | CEDS P600303 Has Competency Framework | 0.80 | pass |
| case:CFItemDType/CFItemType | ceasn:competencyCategory | CEDS P000691 Competency Definition Type | 0.64 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFItemDType/CFItemTypeURI | sssom:NoTermFound | SSSOM | 0.88 | pass |
| case:CFItemDType/abbreviatedStatement | ceasn:competencyLabel | CEDS P001409 Competency Definition Short Name | 1.00 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFItemDType/alternativeLabel | sssom:NoTermFound | SSSOM | 0.83 | pass |
| case:CFItemDType/conceptKeywords | ceasn:conceptKeyword | CEDS P000887 Competency Definition Concept Keyword | 1.00 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFItemDType/conceptKeywordsURI | ceasn:conceptTerm | CEDS P000888 Competency Definition Concept Term | 1.00 | pass |
| case:CFItemDType/educationLevel | sssom:NoTermFound | SSSOM | 0.98 | pass |
| case:CFItemDType/extensions | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFItemDType/fullStatement | ceasn:competencyText | CEDS P000690 Competency Definition Statement | 1.00 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFItemDType/humanCodingScheme | ceasn:codedNotation | CEDS P000692 Competency Definition Code | 1.00 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFItemDType/identifier | ceasn:identifier | SSSOM | 0.60 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFItemDType/language | ceasn:inLanguage | CEDS P000881 Has Competency Definition Language | 1.00 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFItemDType/lastChangeDateTime | sssom:NoTermFound | SSSOM | 0.84 | pass |
| case:CFItemDType/licenseURI | ceasn:license | CEDS P000883 Competency Definition License | 0.64 | pass (datatype not checked (raw spec gives ref -> none)) |
| case:CFItemDType/listEnumeration | ceasn:listID | CEDS P001570 Competency Definition Sequence | 0.64 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFItemDType/notes | ceasn:comment | CEDS P001249 Competency Definition Notes | 0.80 | pass (datatype not checked (raw spec gives text -> none)) |
| case:CFItemDType/statusEndDate | sssom:NoTermFound | SSSOM | 0.82 | pass |
| case:CFItemDType/statusStartDate | sssom:NoTermFound | SSSOM | 0.81 | pass |
| case:CFItemDType/subject | sssom:NoTermFound | SSSOM | 0.98 | pass |
| case:CFItemDType/subjectURI | sssom:NoTermFound | SSSOM | 0.85 | pass |
| case:CFItemDType/uri | sssom:NoTermFound | SSSOM | 0.96 | pass |
| case:CFAssociationDType/CFAssociationGroupingURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/CFDocumentURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/associationType | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/destinationNodeURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/extensions | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/identifier | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/lastChangeDateTime | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/notes | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/originNodeURI | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/sequenceNumber | sssom:NoTermFound | SSSOM | 1.00 | pass |
| case:CFAssociationDType/uri | sssom:NoTermFound | SSSOM | 1.00 | pass |

## What failed in round 1

- `case:CFAssociationDType/CFAssociationGroupingURI`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFAssociationDType/CFDocumentURI`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFAssociationDType/associationType`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFAssociationDType/destinationNodeURI`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFAssociationDType/extensions`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFAssociationDType/identifier`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFAssociationDType/lastChangeDateTime`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFAssociationDType/notes`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFAssociationDType/originNodeURI`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFAssociationDType/sequenceNumber`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFAssociationDType/uri`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFDocumentDType/CFPackageURI`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFDocumentDType/adoptionStatus`: datatype: source is text, target is ref
- `case:CFDocumentDType/caseVersion`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFDocumentDType/extensions`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFDocumentDType/frameworkType`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFDocumentDType/identifier`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFDocumentDType/lastChangeDateTime`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFDocumentDType/notes`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFDocumentDType/subjectURI`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFDocumentDType/uri`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFDocumentDType/version`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFItemDType/CFItemTypeURI`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFItemDType/alternativeLabel`: ceasn:competencyLabel is already written by case:CFItemDType/abbreviatedStatement
- `case:CFItemDType/educationLevel`: datatype: source is text, target is ref
- `case:CFItemDType/extensions`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFItemDType/identifier`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFItemDType/lastChangeDateTime`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFItemDType/statusEndDate`: ceasn:dateValidUntil belongs to ['ceasn:CompetencyFramework', 'ceasn:Rubric'], not ceasn:Competency
- `case:CFItemDType/statusStartDate`: ceasn:dateValidFrom belongs to ['ceasn:CompetencyFramework', 'ceasn:Rubric'], not ceasn:Competency
- `case:CFItemDType/subject`: no spec -> CEDS -> spec route and no SSSOM row
- `case:CFItemDType/subjectURI`: ceasn:conceptTerm is already written by case:CFItemDType/conceptKeywordsURI
- `case:CFItemDType/uri`: no spec -> CEDS -> spec route and no SSSOM row
