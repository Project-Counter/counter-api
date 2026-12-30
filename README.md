# COUNTER API

OpenAPI 3.1 specification of the COUNTER API r5.1.1, as published with the
[COUNTER Code of Practice](https://cop5.countermetrics.org/).

| Path                      | Contents                                                            |
|---------------------------|---------------------------------------------------------------------|
| `schema/COUNTER_API.json` | OpenAPI 3.1 specification of the COUNTER API r5.1.1                 |
| `docs/`                   | static API reference (Stoplight Elements) published to GitHub Pages |

## API reference

`docs/` builds a static, browsable API reference from `schema/COUNTER_API.json` with
[Stoplight Elements](https://github.com/stoplight/elements) (the open source viewer
behind stoplight.io). The [`API docs`](.github/workflows/docs.yml) workflow builds it on
every pull request that touches `schema/` or `docs/` and publishes it to GitHub Pages on
pushes to the published branches. The "Try it" console is disabled.

The published branches are listed in [`docs/branches.json`](docs/branches.json). `main` is
published at the root of the site, every other branch in a subdirectory named after it
(e.g. `ai-metrics/`). Each deployment rebuilds the whole site: the schemas come from the
listed branches, the viewer and the branch list from the branch that triggered it.

To publish another branch:

1. add it to `docs/branches.json` and to `on.push.branches` in the workflow,
2. allow it in the repository settings under Environments → `github-pages`,
3. make sure the branch contains the workflow and `docs/`; otherwise pushes to it do not
   trigger a deployment and its reference is only updated by deployments of other branches.

To build and preview it locally (Node.js 20+):

```bash
cd docs
npm ci
npm run serve
```

then open <http://localhost:8000/>. Use `npm run serve:all` to preview all published
branches as last fetched from `origin`. The built site is written to `docs/_site/` and
contains only static files, so it can also be served by any web server.
