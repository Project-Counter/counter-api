// Builds the static API reference into _site/.
//
//   node build.mjs                    the schema in the working tree only, as _site/
//   node build.mjs main <branch>...   the given branches, with the schema taken from
//                                     origin/<branch>: main as _site/, the others as
//                                     _site/<branch>/
//
// Each reference consists of index.html, COUNTER_API.json and the Stoplight Elements assets.
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT_BRANCH = "main";
const SCHEMA = "schema/COUNTER_API.json";

const here = dirname(fileURLToPath(import.meta.url));
const repo = join(here, "..");
const out = join(here, "_site");
const elements = join(here, "node_modules", "@stoplight", "elements");
const template = readFileSync(join(here, "index.html"), "utf8");

const git = (...args) =>
  execFileSync("git", args, { cwd: repo, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });

function branchExists(branch) {
  try {
    git("rev-parse", "--verify", "--quiet", `refs/remotes/origin/${branch}`);
    return true;
  } catch {
    return false;
  }
}

function buildReference(dir, schema, nav = "") {
  mkdirSync(join(dir, "elements"), { recursive: true });
  writeFileSync(join(dir, "index.html"), template.replace("<!-- branches -->", () => nav));
  writeFileSync(join(dir, "COUNTER_API.json"), schema);
  for (const file of ["web-components.min.js", "styles.min.css", "LICENSE"]) {
    cpSync(join(elements, file), join(dir, "elements", file));
  }
}

const sitePath = (branch) => (branch === ROOT_BRANCH ? "" : `${branch}/`);

// Links are relative, so that the site works under any base URL.
function branchNav(branches, current) {
  const up = "../".repeat(sitePath(current).split("/").length - 1) || "./";
  const links = branches.map((branch) => {
    const active = branch === current ? ' aria-current="page"' : "";
    return `<a href="${up}${sitePath(branch)}"${active}>${branch}</a>`;
  });
  return `<nav aria-label="Branches">Branch: ${links.join(" ")}</nav>`;
}

rmSync(out, { recursive: true, force: true });

const requested = process.argv.slice(2);
if (requested.length > 0) {
  const branches = requested.filter(branchExists);
  for (const branch of requested.filter((b) => !branches.includes(b))) {
    console.log(`::warning::Branch ${branch} does not exist, skipping it`);
  }
  if (!branches.includes(ROOT_BRANCH)) {
    throw new Error(`Branch ${ROOT_BRANCH} is required, it is the root of the site`);
  }
  branches.sort((a, b) => (b === ROOT_BRANCH) - (a === ROOT_BRANCH)); // main first
  for (const branch of branches) {
    const schema = git("show", `refs/remotes/origin/${branch}:${SCHEMA}`);
    buildReference(join(out, sitePath(branch)), schema, branchNav(branches, branch));
    console.log(`Built ${branch} into ${join(out, sitePath(branch))}`);
  }
} else {
  buildReference(out, readFileSync(join(repo, SCHEMA), "utf8"));
  console.log(`Built ${out}`);
}
