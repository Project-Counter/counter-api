// Runs the specification test suite with Ajv (JSON Schema 2020-12).
//
//   node run.mjs TESTS.json [SPEC.json]
//
// TESTS.json is written by tools/tests/export_spec_tests.py and holds every document of the
// Python test suite together with what is expected of it (see that file for the format).
// SPEC.json defaults to schema/COUNTER_API.json of this repository.

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";

// Only an identifier for the specification within Ajv; it is never fetched.
const SPEC_URI = "https://counter-api.invalid/COUNTER_API.json";
const DEFAULT_SPEC = fileURLToPath(new URL("../../schema/COUNTER_API.json", import.meta.url));

const [testsPath, specPath = DEFAULT_SPEC] = process.argv.slice(2);
if (!testsPath) {
  console.error("usage: node run.mjs TESTS.json [SPEC.json]");
  process.exit(2);
}

const spec = JSON.parse(readFileSync(specPath, "utf8"));
const tests = JSON.parse(readFileSync(testsPath, "utf8"));

const ajv = new Ajv2020({
  allErrors: true,
  // The specification is an OpenAPI document, not a plain JSON Schema: it has OpenAPI
  // fields and x-* extensions that strict mode would reject as unknown keywords.
  strict: false,
});
addFormats(ajv);
ajv.addSchema(spec, SPEC_URI);

const validators = new Map();
function validatorFor(pointer) {
  if (!validators.has(pointer)) {
    validators.set(pointer, ajv.compile({ $ref: SPEC_URI + pointer }));
  }
  return validators.get(pointer);
}

const describe = (errors) =>
  (errors ?? [])
    .slice(0, 20)
    .map((e) => `    ${e.instancePath || "/"} [${e.keyword}] ${e.message}`)
    .join("\n") || "    (none)";

const failures = [];
let passed = 0;
let knownLimitations = 0;

for (const test of tests) {
  const validate = validatorFor(test.schema);
  const ok = validate(test.document);
  const errors = validate.errors ?? [];
  const found = new Set(errors.map((e) => `${e.instancePath}\u0000${e.keyword}`));
  const has = ([path, keyword]) => found.has(`${path}\u0000${keyword}`);
  const fmt = (pairs) => pairs.map(([p, k]) => `${p || "/"} [${k}]`).join(", ");

  let problem = null;
  if (test.known_limitation) {
    knownLimitations += 1;
    if (!ok) problem = `known limitation, but Ajv rejects the document:\n${describe(errors)}`;
  } else if (test.valid) {
    if (!ok) problem = `expected valid, Ajv reports:\n${describe(errors)}`;
  } else if (ok) {
    problem = "expected invalid, but Ajv accepts the document";
  } else if (test.expect_all && !test.expect_all.every(has)) {
    problem = `missing errors: ${fmt(test.expect_all.filter((e) => !has(e)))}\n  Ajv reports:\n${describe(errors)}`;
  } else if (test.expect_any && !test.expect_any.some(has)) {
    problem = `expected one of: ${fmt(test.expect_any)}\n  Ajv reports:\n${describe(errors)}`;
  }

  if (problem) failures.push({ id: test.id, problem });
  else passed += 1;
}

for (const { id, problem } of failures) {
  console.log(`FAIL ${id}\n  ${problem}\n`);
}
console.log(
  `Ajv: ${tests.length} tests, ${passed} passed, ` +
    `${failures.length} failed (${knownLimitations} known limitations included)`,
);
process.exit(failures.length ? 1 : 0);
