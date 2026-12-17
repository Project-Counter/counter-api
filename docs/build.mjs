// Builds the static API reference into _site/:
//   index.html, COUNTER_API.json (copied from ../schema) and the Stoplight Elements assets.
import { cpSync, mkdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const out = join(here, "_site");
const elements = join(here, "node_modules", "@stoplight", "elements");

rmSync(out, { recursive: true, force: true });
mkdirSync(join(out, "elements"), { recursive: true });

cpSync(join(here, "index.html"), join(out, "index.html"));
cpSync(join(here, "..", "schema", "COUNTER_API.json"), join(out, "COUNTER_API.json"));
for (const file of ["web-components.min.js", "styles.min.css", "LICENSE"]) {
  cpSync(join(elements, file), join(out, "elements", file));
}

console.log(`Built ${out}`);
