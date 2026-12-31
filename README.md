# COUNTER API

The OpenAPI 3.1 specification of the COUNTER API for Release 5.1.1 of the
[COUNTER Code of Practice](https://cop5.countermetrics.org/), with tools to check that a
COUNTER API server conforms to it.

- **[Browse the API reference](https://project-counter.github.io/counter-api/)**: endpoints,
  parameters, report schemas and examples
- **[Check your COUNTER API](#check-your-counter-api)** against the specification
- **[Get the specification](schema/COUNTER_API.json)** as a JSON file for use in your own tools

## View the specification

The [API reference](https://project-counter.github.io/counter-api/) is the easiest way to read
the specification; there is nothing to install. Where the site offers more than one branch,
`main` is the current specification.

The specification itself is a single file,
[`schema/COUNTER_API.json`](schema/COUNTER_API.json). It works with any tool that supports
OpenAPI 3.1. To download it:

```bash
curl -LO https://raw.githubusercontent.com/Project-Counter/counter-api/main/schema/COUNTER_API.json
```

## Check your COUNTER API

### With the command line tool

The command line tools are part of this repository, in the [`tools/`](tools/) directory.
`counter-openapi-check` queries a live COUNTER API server and validates the responses against
the specification.

To use it, get a copy of this repository. You also need [uv](https://docs.astral.sh/uv/),
which installs the required version of Python if you do not have it.

```bash
git clone https://github.com/Project-Counter/counter-api.git
cd counter-api/tools
```

Check all endpoints that can be queried with the given credentials:

```bash
uv run counter-openapi-check https://example.org/counter \
    --customer-id 12345 --requestor-id my-requestor-id --api-key my-api-key
```

Leave out the credentials your server does not use. To check a single report for a given
period:

```bash
uv run counter-openapi-check https://example.org/counter tr \
    --customer-id 12345 --begin-date 2025-01 --end-date 2025-03
```

Each endpoint is reported as `PASS`, `FAIL` (with the errors found), `ERROR` or `SKIP`. The
tool can also produce JSON output and save the responses, and its exit code makes it usable
in CI. See the [tools documentation](tools/README.md#counter-openapi-check) for all options.

### With the COUNTER Validator

The command line tool only checks that responses match the structure defined by the
specification. For a more detailed validation, of both the COUNTER API and the usage data in
the resulting reports, use the
**[COUNTER Validator](https://validator.countermetrics.org/)**. It is an online service, also
provided by COUNTER and free to use, which can validate report files (JSON, XLSX and TSV) as
well.

## Questions

Questions about the COUNTER API or the Code of Practice can be sent to
[code@countermetrics.org](mailto:code@countermetrics.org). Please report problems with the
specification file or the tools as
[issues](https://github.com/Project-Counter/counter-api/issues).

## Working on this repository

The individual parts of the repository have their own documentation, linked below:

| Path                         | Contents                                                     |
|------------------------------|--------------------------------------------------------------|
| [`schema/`](schema/)         | the OpenAPI specification                                    |
| [`tools/`](tools/README.md)  | command line tools and their tests                           |
| [`tests/`](tests/README.md)  | test suite of the specification: valid and invalid documents |
| [`docs/`](docs/README.md)    | build and publishing of the API reference site               |
