# Mapping loop: spec → CEDS → spec, checked against the raw specs

`sssom_loop.py` is a sample loop. It translates CASE fields into IEEE SCD or CTDL-ASN through CEDS in the EDUcore graph. It checks each result against what EDUcore recorded from the source specifications, then adds SSSOM rows until every field passes.

```
route (graph: CASE property → CEDS card → target property; an SSSOM row replaces the route)
  → verify (no model: raw spec class, datatype, cardinality, duplicates, sample values)
  → propose (Claude or a lexical heuristic; one SSSOM row per failure)
  → write SSSOM → next round
```

## What "verified" means

Every DmeProperty in EDUcore carries what its source specification says about it:
- CASE's `description`, which includes "Model Primitive Datatype = …", and `isRequired`;
- SCD's `rangeIncludes` and `cardinality`;
- the class that owns it.

The verifier checks each mapping against those records:

| Check | Fails when |
|---|---|
| exists | the target id is not a property of the target standard |
| class | the target property belongs to a class other than the one the source class corresponds to (`CLASS_MAP`) |
| datatype | the source and target datatypes are incompatible (for example, text into an IRI) |
| one writer | two source properties of one class write the same target property; the lower score fails |
| required gap | a row says `sssom:NoTermFound`, but the target class still requires a property nothing writes, and this property's datatype fits it. This repeats until the proposer has seen that property and declined it. |
| sample | a value in `example_case.json`, once translated, does not fit the target datatype |

The verifier is deterministic and does not use the proposer. A proposed row is checked in the next round exactly like a graph route, and a row that fails is replaced.

**Passing is not the same as correct.** These checks catch structural errors: the wrong class, the wrong type, overwrites. They cannot tell that two text fields mean different things. Every row the loop writes is marked for review: `mapping_justification` is `semapv:LexicalMatching` or `semapv:UnspecifiedMatching`, and `mapping_tool` names the proposer. Graph routes that pass are written as `semapv:MappingChaining`, with the CEDS element named in the comment.

## Run it

Set `NEO4J_URL`, `NEO4J_USER` and `NEO4J_PASSWORD` to point at the EDUcore graph, then run either of these from the repo root:

```powershell
python mapping_loop/sssom_loop.py --target ieee_scd --proposer heuristic
```

```powershell
python mapping_loop/sssom_loop.py --target asn_ctdl --proposer claude
```

**Options:**
- `--classes`: the source classes to map. The default is CFDocumentDType, CFItemDType and CFAssociationDType; add CFRubricDType and the others if you need them.
- `--max-rounds`: the round limit, 5 by default.
- `--sssom`: the SSSOM file to read and write.
- `--report`: where to write the report.

**Output:**
- `mappings/<source>-to-<target>.sssom.tsv`
- `mapping_loop/reports/<source>-to-<target>.md`

The SSSOM file is also the loop's input. Hand-edited rows, anything other than `semapv:MappingChaining`, override the graph on the next run. So a reviewer can correct a row and run the loop again.

**The Claude proposer:**
- It uses `claude-opus-5-5` with medium effort and structured output.
- `object_id` must be one of the real candidate ids or `sssom:NoTermFound`, so it cannot invent a property.
- Server-side refusal fallbacks are on (`fallbacks="default"`).
- It needs the `anthropic` package and credentials: run `ant auth login`, or set `ANTHROPIC_API_KEY`.
- A run makes about one request per failing field, roughly 40 to 45 in the first round for the default classes.

## First results (heuristic proposer, local graph)

**CASE → SCD passes in 3 rounds.** The checks caught these errors in the graph's CEDS routes:
- CFItem `uri` → `scd:CompetencyFramework/id`: wrong class, through the "Competency Framework Identifier URI" card.
- CFItem `CFDocumentURI` → `scd:ResourceAssociation/hasCompetencyFramework`: wrong class.
- CFItem `alternativeLabel` and `abbreviatedStatement` both write `scd:CompetencyDefinition/name`.

The report lists the SCD properties that are required but that no CASE field fills:
- `CompetencyDefinition`: `id`, `competencyStatement`, `competencyLevel`, `hasRubric` and `hasCriterion`;
- `ResourceAssociation`: `id` and `source`.

A model proposer should fill `id` and `source`; the heuristic can't. `competencyStatement` stays unfilled because the graph sends `fullStatement` to `description`.

**CASE → CTDL-ASN passes in 2 rounds.** The checks caught:
- `statusStartDate` and `statusEndDate` on a CFItem route to `ceasn:dateValidFrom` and `ceasn:dateValidUntil`, which CTDL-ASN defines only on CompetencyFramework and Rubric.
- `adoptionStatus` and `educationLevel` are text in CASE but concepts in CTDL-ASN, so they need a value mapping.
- `conceptKeywordsURI` and `subjectURI` both write `ceasn:conceptTerm`.
