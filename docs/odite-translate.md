# ODITE payload translation: `POST /v1/translate`

This endpoint implements the EDUcore use case **ODITE Real-Time API Payload Translation**
(`uc:odite-payload-translation`). An API consumer sends one competency object and gets it back in another
standard, synchronously. `/api/v1/translate` is an alias, because the ODITE proposal writes the path both ways.

| Use case step | What the service does |
|---|---|
| 1. The consumer POSTs a source object and names the target standard in `Accept` | Reads the target from `Accept` (or from `target_format`, which takes precedence) |
| 2. The service parses and validates the payload and headers | JSON only; the payload must be the declared (or detected) standard and carry what that standard requires |
| 3. The service maps the payload onto the spine and cross-walks it to the target | Each field follows source property → EDUcore hub card (CEDS or CTDL) → target property; fields with no card use the graph's direct-copy rules (`:TranslatorRule`) |
| 4. The service serializes a valid target object | Writes CASE JSON or JSON-LD, then checks it against the target's required properties |
| 5. The service returns 200 with the target object | The body is the target object; headers summarize the report |

What each standard requires comes from the EDUcore graph: CASE `isRequired` and SCD `cardinality`.
CTDL-ASN records no required properties (it is RDF), so for CTDL-ASN only `@id` and `@type` are checked.

## Request

```http
POST /v1/translate HTTP/1.1
Content-Type: application/ld+json
Accept: application/vnd.educore.case+json

{ "@context": {...}, "@graph": [ { "@type": "ceasn:CompetencyFramework", ... }, { "@type": "ceasn:Competency", ... } ] }
```

| Target | `Accept` values that select it |
|---|---|
| CASE 1.1 | `application/vnd.educore.case+json`, or `application/json; profile="case"` |
| CTDL-ASN | `application/vnd.educore.asn_ctdl+json`, or `application/ld+json; profile="asn_ctdl"` |
| IEEE SCD | `application/vnd.educore.ieee_scd+json`, or `application/ld+json; profile="ieee_scd"` |

A `profile` value may also be the format's label (`CASE 1.1`) or its graph name (`CTDLASN`). These media types
are this service's own; no standard registers them.

Query parameters:

| Parameter | Default | Meaning |
|---|---|---|
| `source_format` | `auto` | `case`, `asn_ctdl` or `ieee_scd`; `auto` detects it |
| `target_format` | none | Overrides `Accept` |
| `strict` | `true` | Refuse any translation that fails validation (422). With `false`, a failing translation is returned with its report instead |
| `report` | `false` | Return `{"document", "report"}` instead of the bare object |
| `min_score` | `0.3` | Mapping paths that score lower are reported, not used |

## Responses

**200**: the target object. `Content-Type` is `application/json` (CASE) or `application/ld+json`. The headers
`X-Fields-Mapped` (for example `12/14`), `X-Validation-Errors` and `X-Validation-Warnings` summarize the report.

**Errors** are [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) problem documents
(`application/problem+json`). No partial object is returned. Each `code` below is the anchor that the
problem's `type` URL points to.

### unparseable
400. The body is not JSON.

### not-an-object
400. The body is JSON, but not an object.

### unknown-source
400. `source_format` is unknown, or `auto` could not tell which standard the payload is in.

### unknown-target
400. `target_format` is unknown.

### wrong-shape
400. The payload is plainly not the declared standard. For example, a CASE payload with no CFPackage key, or
JSON-LD with no `@graph` and no `@type`.

### no-source-objects
400. No node in the JSON-LD payload has a `@type` from the source standard.

### unsupported-media-type
415. The body was not sent as JSON or JSON-LD.

### not-acceptable
406. `Accept` names only standards this service cannot produce. The response lists the accepted values.

### no-target
406. No target was named, in either `Accept` or `target_format`.

### graph-unavailable
409. The EDUcore graph could not be read.

### invalid-translation
422. The translation fails validation. `errors` lists each problem. Each item has `code`, `message`,
`objectId`, `path` and the property `key`:

- `source-required-missing`: the payload lacks a property its own standard requires.
- `core-data-lost`: a required source value has no path into the target, so it would be lost.
- `object-not-mapped`: no target class receives this source object.
- `object-not-written`: the target has room for only one object of this kind, so this one is not written.
- `target-required-missing`: the target requires a property that nothing in the source maps to.

Warnings never block a translation. Currently there is one kind of warning, `unknown-field`: a key in the payload
that the source standard does not define.

## Not covered

- Values are copied as they are. No code list or vocabulary is translated, for example CASE `adoptionStatus` to a
  CTDL-ASN publication status concept.
- The payload is checked against the properties the standard requires, not against the standard's full JSON
  Schema or SHACL shapes.
