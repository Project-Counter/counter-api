# COUNTER API tools

Command line tools for the COUNTER API (Release 5.1) and the OpenAPI specification in this
repository (`schema/COUNTER_API.json`). All tools are part of a single Python project
(`counter-api-tools`) and share one environment.

| Command                 | Description                                                    |
|-------------------------|----------------------------------------------------------------|
| `counter-openapi-check` | validate a live COUNTER API server against the OpenAPI spec    |

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14 or newer.

```bash
cd tools
uv sync
```

## Layout

```
src/counter_api_tools/
  spec.py, client.py, params.py   # shared: spec loading, HTTP client, request parameters
  openapi_check/                  # counter-openapi-check
tests/
```

A new tool goes into its own subpackage of `counter_api_tools` and gets an entry in
`[project.scripts]` of `pyproject.toml`.

## counter-openapi-check

Query a live COUNTER API server and validate its responses against the OpenAPI
specification.

### Usage

```bash
uv run counter-openapi-check URL [ENDPOINT ...] [options]
```

- `URL` – base URL of the server, with or without the trailing `/r51`
  (`https://example.org/counter` and `https://example.org/counter/r51` are equivalent).
- `ENDPOINT` – optional; one or more endpoints given as path (`/r51/reports/tr`),
  short name (`tr`, `status`, `reports`) or operationId (`get-r51-reports-tr`).

Without `ENDPOINT` all endpoints from the spec are listed together with an assessment of
whether all their required parameters are available. Endpoints that can be queried are
called and their responses validated; the others are skipped. If `/r51/reports` can be
queried, its result is used to skip report endpoints the server does not offer
(disable with `--no-discover`).

### Parameters

| Parameter      | Flag              | Environment variable    |
|----------------|-------------------|-------------------------|
| `customer_id`  | `--customer-id`   | `COUNTER_CUSTOMER_ID`   |
| `requestor_id` | `--requestor-id`  | `COUNTER_REQUESTOR_ID`  |
| `api_key`      | `--api-key`       | `COUNTER_API_KEY`       |
| `platform`     | `--platform`      | `COUNTER_PLATFORM`      |
| `begin_date`   | `--begin-date`    | `COUNTER_BEGIN_DATE`    |
| `end_date`     | `--end-date`      | `COUNTER_END_DATE`      |

Flags override environment variables. `begin_date` and `end_date` default to the month
before last (data for the last month may not be available yet at the start of a month).

Any other parameter defined in the spec can be passed with `-p NAME=VALUE` (repeatable).
Prefix it with an endpoint to send it only there: `-p tr:item_id=10.1234/abcd`.
Parameters are sent only to endpoints that define them. Values of parameters with an
enumeration in the spec are checked (warning only).

### AI usage

`--ai with` or `--ai only` (env `COUNTER_AI`) requests AI usage as defined by the
[COUNTER Best Practice on Generative and Agentic AI usage metrics](https://www.countermetrics.org/code-of-practice/best-practice/bp-ai/).
AI usage is an optional extension that is only returned when it is called for with both
the `access_method` and the `metric_type` filters, so the following parameters are added
to the PR, DR, TR and IR reports:

| | `--ai with` | `--ai only` |
|---|---|---|
| `access_method` | `Regular\|TDM\|Agent` | `Agent` |
| `metric_type` | all Metric_Types of the report | the AI Metric_Types of the report |
| `attributes_to_show` | `Access_Method` is added | `Access_Method` is added |
| Standard Views | queried as usual | skipped |

The Metric_Types are taken from the specification (`AI_Metric_Type` and the
`Metric_Type` enumeration of `<REPORT>_Report_Filters`), so `AI_Responses_Generated` is
only requested from PR. Values given with `-p` take precedence (with a warning), which
allows requesting individual metrics. Use `-v` to see the filters sent to each report.

Responses are validated against the schema as usual (the schema checks that `Agent`
rows only contain AI Metric_Types and vice versa). In addition, these warnings are shown
for reports requested with `--ai`:

- `Report_Filters` in the header do not list `Agent` or a requested AI Metric_Type,
- rows lack the `Access_Method` attribute although it was requested,
- `--ai only` returned rows with an Access_Method other than `Agent`.

If the report header contains Exception 3060 (Invalid Report Filter Value), the platform
probably does not support the extension; this is shown as a note and the checks above are
skipped. Warnings and notes do not change the outcome or the exit code.

```bash
uv run counter-openapi-check https://example.org/counter tr ir --customer-id 12345 --ai only -v
```

### What is validated

For each response:

1. the HTTP status code is declared for the endpoint,
2. the `Content-Type` matches the declared media type (`application/json`),
3. the body is valid JSON,
4. the body validates against the declared JSON Schema (2020-12, including formats).

Valid COUNTER exceptions (e.g. `3030 No Usage Available for Requested Dates`) are reported
as `PASS (exception NNNN)`. Responses with `202` / Exception 1011 (report queued) are
retried (`--retry-202`, `--retry-wait`); a `429` is retried once honouring `Retry-After`.

### Other options

- `--json` – machine-readable output on stdout.
- `--save-dir DIR` – store each raw response body (`r51_reports_tr.json`) and metadata
  (`r51_reports_tr.meta.json`) in `DIR`.
- `--max-errors N` – number of schema errors shown per endpoint (default 20).
- `--timeout SECONDS`, `-v/--verbose`, `--spec PATH`.

`api_key` values are redacted in all output and saved files.

Exit codes: `0` – no failures, `1` – at least one `FAIL` or `ERROR`, `2` – usage error.

### Examples

```bash
# Assess and check everything that can be queried
COUNTER_API_KEY=secret uv run counter-openapi-check https://example.org/counter --customer-id 12345

# Only the Title Report for a given period, with a filter
uv run counter-openapi-check https://example.org/counter/r51 tr \
    --customer-id 12345 --begin-date 2025-01 --end-date 2025-03 \
    -p metric_type='Total_Item_Requests|Unique_Item_Requests'

# For CI: JSON output and saved responses
uv run counter-openapi-check https://example.org/counter --customer-id 12345 --json --save-dir out/ > result.json
```

## Development

```bash
uv run pytest
```

Besides the tests of the tools, this runs the test suite of the specification:
`tests/test_spec_examples.py` validates every example embedded in the specification,
`tests/test_spec_cases.py` runs the valid and invalid documents of the repository's
[`tests/`](../tests/README.md) directory and `tests/test_spec_mutations.py` runs the
invalid documents that `tests/spec_mutations.py` generates from the examples.
`tests/export_spec_tests.py` writes all those documents to one JSON file for the Ajv
runner in [`../tests/ajv/`](../tests/ajv/run.mjs).
