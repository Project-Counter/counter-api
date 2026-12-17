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
pushes to `main`. The "Try it" console is disabled.

To build and preview it locally (Node.js 20+):

```bash
cd docs
npm ci
npm run serve
```

then open <http://localhost:8000/>. The built site is written to `docs/_site/` and
contains only static files, so it can also be served by any web server.
