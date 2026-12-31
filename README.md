# COUNTER API

OpenAPI 3.1 specification of the COUNTER API r5.1.1, as published with the
[COUNTER Code of Practice](https://cop5.countermetrics.org/).

| Path                      | Contents                                                            |
|---------------------------|---------------------------------------------------------------------|
| `schema/COUNTER_API.json` | OpenAPI 3.1 specification of the COUNTER API r5.1.1                 |
| `docs/`                   | static API reference (Stoplight Elements) published to GitHub Pages |
| `tests/`                  | test suite of the specification: valid and invalid documents        |

## API reference

`docs/` builds a static, browsable API reference from `schema/COUNTER_API.json` with
[Stoplight Elements](https://github.com/stoplight/elements) (the open source viewer
behind stoplight.io). The [`API docs`](.github/workflows/docs.yml) workflow builds it on
every pull request that touches `schema/` or `docs/` and publishes it to GitHub Pages on
pushes to the published branches. The "Try it" console is disabled.

The published branches are those allowed to deploy to the `github-pages` environment in the
repository settings (Settings → Environments → `github-pages`). `main` is published at the
root of the site, every other branch in a subdirectory named after it (e.g. `ai-metrics/`).
Each deployment rebuilds the whole site: the schemas come from the published branches, the
viewer from the branch that triggered it.

To publish another branch, add its exact name to the environment (patterns such as
`release/*` are ignored). To unpublish one, remove it there. The change takes effect with the
next deployment, which can be started by running the workflow manually from a published
branch. Pushes to a branch only trigger a deployment if it contains the workflow and `docs/`.

To build and preview it locally (Node.js 20+):

```bash
cd docs
npm ci
npm run serve
```

then open <http://localhost:8000/>. The built site is written to `docs/_site/` and
contains only static files, so it can also be served by any web server.

To preview several branches, as last fetched from `origin`:

```bash
npm run build -- main ai-metrics
npm run preview
```

## Testing the specification

`tests/` holds a language-neutral test suite of the specification: documents the
specification must accept and documents it must reject, each together with the reason it
must be rejected. The suite also checks that every example embedded in the specification
validates, and generates the routine invalid documents from those examples. It runs as
part of the tools' test suite (`cd tools && uv run pytest`) and in CI, where a second job
runs the same documents with the Ajv validator. See
[`tests/README.md`](tests/README.md) for the format and how to add cases.
