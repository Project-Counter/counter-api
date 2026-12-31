# Test suite of the specification

This directory holds documents that `schema/COUNTER_API.json` must accept and documents it
must reject. The data is plain JSON and does not depend on a programming language or a
validator, so anyone can add cases, and the same cases can be run with any JSON Schema
2020-12 validator.

The Python runner is part of the tools' test suite:

```bash
cd tools
uv run pytest tests/test_spec_examples.py tests/test_spec_cases.py tests/test_spec_mutations.py
```

On GitHub, the suite runs on every push and pull request as the *Specification test
suite* job of `.github/workflows/tests.yml`, separately from the tests of the tools.

Besides the data in this directory, the runner

- checks that every example embedded in the specification validates against its schema
  (`test_spec_examples.py`); those examples need no copy here,
- generates the routine invalid documents from those examples (`test_spec_mutations.py`,
  see [Generated cases](#generated-cases)), so they need no hand-written case either.

## Other validators

The suite should hold for any correct JSON Schema 2020-12 validator, not only for the
Python `jsonschema` package. The *Specification test suite (Ajv)* CI job therefore runs
the same documents with [Ajv](https://ajv.js.org/), the validator behind most JavaScript
tooling. `tools/tests/export_spec_tests.py` writes every document of the suite (embedded
examples, valid documents, cases, generated cases) and what is expected of it to one JSON
file, and `ajv/run.mjs` validates them:

```bash
cd tools
uv run python tests/export_spec_tests.py /tmp/spec-tests.json
cd ../tests/ajv
npm ci
node run.mjs /tmp/spec-tests.json
```

A test that fails with only one of the validators points at a part of the specification
that implementations read differently, e.g. `unevaluatedProperties`, a `format` or a
regular expression. Rewrite that part so that both validators agree.

To run another validator, read the exported file the same way; its format is described
in `export_spec_tests.py`.

## Layout

```
tests/
  case-file.schema.json     # JSON Schema of the case files
  ajv/                      # runs the suite with Ajv (Node.js)
  valid/<Schema>/*.json     # complete documents that must be valid
  cases/<Schema>/*.json     # groups of valid and invalid cases
```

`<Schema>` is the name of a component schema in `#/components/schemas`, e.g. `TR_J1`,
`Status`, `Item_ID` or `Exception_3030`. The documents in the directory are validated
against that schema.

## Valid documents

`valid/<Schema>/<name>.json` holds a complete document, e.g. a full report, as a server
would return it. Choose a file name that says what is special about the document
(`no-usage.json`, `granularity-totals.json`). Real responses of COUNTER API servers are
welcome here. Remove customer names and identifiers from them first.

## Case files

A case file `cases/<Schema>/<topic>.json` groups cases on one topic. Most cases change a
valid base document with an [RFC 6902 JSON Patch](https://www.rfc-editor.org/rfc/rfc6902),
so they only show what is different:

```json
{
  "description": "Report_Header of TR_J1",
  "base": "#/components/schemas/TR_J1/examples/0",
  "cases": [
    {
      "description": "Registry_Record may be blank",
      "patch": [{"op": "replace", "path": "/Report_Header/Registry_Record", "value": ""}],
      "valid": true
    },
    {
      "description": "Registry_Record on a foreign domain",
      "patch": [{"op": "replace", "path": "/Report_Header/Registry_Record",
                 "value": "https://registry.example.org/platform/b2b2736c-2cb9-48ec-91f4-870336acfb1c"}],
      "valid": false,
      "expect": [{"path": "/Report_Header/Registry_Record", "keyword": "pattern"}]
    }
  ]
}
```

| Field                      | Meaning |
|----------------------------|---------|
| `description`              | what the file is about |
| `base`                     | the document the patches apply to: a JSON pointer into the specification (`#/components/schemas/TR_J1/examples/0`) or a path relative to this directory (`valid/TR_J1/no-usage.json`). The base itself must be valid; the runner checks this. |
| `cases[].description`      | what the case checks; unique within the file |
| `cases[].patch`            | JSON Patch applied to a copy of `base` |
| `cases[].data`             | instead of `patch`: the complete document, handy for small schemas such as `Item_ID` |
| `cases[].valid`            | whether the specification must accept the document |
| `cases[].expect`           | for invalid cases: the errors the document must produce |
| `cases[].known_limitation` | see [Known limitations](#known-limitations) |

`case-file.schema.json` defines the format, and the runner checks every case file against it.

### Why invalid cases state the expected errors

A test that only checks that a document is rejected keeps passing when the document is
rejected for another reason, for example because of a typo in the patch or because the
schema was restructured. Each entry of `expect` names:

- `path`: the JSON pointer of the failing value. For `required`, this is the object that
  misses the property. `""` is the document itself.
- `keyword`: the JSON Schema keyword that fails, e.g. `pattern`, `required`, `const`,
  `enum`, `format`, `type`, `minItems`, `oneOf`, `additionalProperties` or
  `unevaluatedProperties`.

Each entry must be among the errors the validator reports. Other errors may be reported
as well. This includes errors inside the branches of `oneOf`/`anyOf`. For example, a
standard Exception with the wrong `Message` fails `oneOf` at the Exception and `const` at
its `Message`.

A failing value inside an `allOf` branch can also produce an `unevaluatedProperties`
error for the sibling properties of that branch. That is how JSON Schema 2020-12 works
(a failed branch evaluates nothing), so list only the error that is the actual reason.

When a case fails, the runner prints all errors it got. Use that output to write `expect`.

### Known limitations

Some rules of the Code of Practice cannot be expressed in JSON Schema, e.g. that
`Begin_Date` is not after `End_Date`, or that `Unique_Item_Requests` does not exceed
`Total_Item_Requests`. Record such a rule as an invalid case with `known_limitation`
instead of `expect`, giving the reason:

```json
{
  "description": "Begin_Date after End_Date",
  "patch": [{"op": "replace", "path": "/Report_Header/Report_Filters/Begin_Date", "value": "2022-06-01"}],
  "valid": false,
  "known_limitation": "JSON Schema cannot compare two values of a document."
}
```

The runner expects the specification to accept these documents and reports them as
`xfail`. If the specification starts to reject one, the test fails, and you should turn
the case into a regular invalid case.

## Generated cases

`tools/tests/spec_mutations.py` walks every example of the component schemas together with
its schema and breaks it in the routine ways:

| Kind       | Mutation                                                    | Expected error |
|------------|-------------------------------------------------------------|----------------|
| `required` | remove a required property                                  | `required` at the object |
| `closed`   | add `Unexpected_Property` to an object closed by `additionalProperties: false` or `unevaluatedProperties: false` | that keyword at the object |
| `enum`     | replace a value with one outside of the `enum`              | `enum` at the value |
| `const`    | replace a value with one other than the `const`             | `const` at the value |

Only the schemas that apply at a place are used: all `allOf` branches, the `oneOf`/`anyOf`
branches the value is valid against and the `then`/`else` branch chosen by `if`. A
mutation made to a value governed by the same schemas is generated only once, so a rule
reached from several reports is tested once.

A failing generated case means that a rule of the specification has no effect on the
document: for example, a property is required in one `anyOf` branch, but another branch
accepts the document without it. Fix the specification, or, if the document really is
valid, describe the situation in a valid case under `cases/`.

The generator derives the cases from the rules the specification has. It does not notice
a rule that was removed, so write a hand-written case for a rule that matters.

## Adding cases

- When fixing the specification, add a case that fails without the fix. Usually this is an
  invalid case for a value that was wrongly accepted, or a valid case for one that was
  wrongly rejected.
- For each `pattern`, cover the edge cases: values that almost match, other letter case,
  missing or extra separators, trailing characters.
- Prefer a patch of an embedded example as `base` to copying a full report.
- Do not write cases the generator already covers (a single removed required property, an
  unknown property, a value outside an `enum` or `const`) unless they guard an important
  rule, such as `Registry_Record` being required.
