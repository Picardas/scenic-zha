// Syntax and basic hygiene checks for Scenic-ZHA JS files and harness inline scripts.
// Run from the repo root: `node tests/js/check_syntax.js`

import { execFileSync } from "child_process";
import fs from "fs";
import { stripTypeScriptTypes } from "node:module";
import path from "path";
import { fileURLToPath } from "url";
import vm from "vm";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "../..");
const FRONTEND_SRC_DIR = "frontend/src";
const FRONTEND_SRC_FILES = fs
  .readdirSync(path.join(ROOT, FRONTEND_SRC_DIR))
  .filter((name) => name.endsWith(".ts"))
  .sort()
  .map((name) => `${FRONTEND_SRC_DIR}/${name}`);
const FRONTEND_FILES = [
  "custom_components/scenic_zha/frontend/scenic-zha.js",
  "custom_components/scenic_zha/frontend/scenic-zha-loader.js",
];
const BUILD_FILES = ["frontend/build.mjs"];
const TEST_FILES = ["tests/js/test_frontend.js", "tests/js/check_syntax.js"];
const CHECK_FILES = [...FRONTEND_SRC_FILES, ...BUILD_FILES, ...FRONTEND_FILES, ...TEST_FILES];
const HYGIENE_FILES = CHECK_FILES;
const DEBUGGER_RE = /^\s*debugger\s*;?\s*$/m;
const REGISTRY_DEPS_RE = /static\s+registryDependencies(?:\s*:\s*[^=]+)?\s*=\s*\[\s*\]/;

function checkSourceHygiene(label, source) {
  if (DEBUGGER_RE.test(source)) {
    throw new Error(`Stray debugger statement found in ${label}`);
  }
}

for (const rel of CHECK_FILES) {
  const full = path.join(ROOT, rel);
  if (rel.endsWith(".ts")) {
    const source = fs.readFileSync(full, "utf8");
    stripTypeScriptTypes(source, { mode: "strip" });
  } else {
    execFileSync(process.execPath, ["--check", full], { stdio: "inherit" });
  }
}

for (const rel of HYGIENE_FILES) {
  const source = fs.readFileSync(path.join(ROOT, rel), "utf8");
  checkSourceHygiene(rel, source);
  if (
    (rel === "custom_components/scenic_zha/frontend/scenic-zha-loader.js"
      || rel === "frontend/src/store.ts")
    && !REGISTRY_DEPS_RE.test(source)
  ) {
    throw new Error(`Missing \`static registryDependencies = []\` in ${rel}`);
  }
}

const harnessRel = "tests/harness/index.html";
const html = fs.readFileSync(path.join(ROOT, harnessRel), "utf8");
const scriptRe = /<script\b([^>]*)>([\s\S]*?)<\/script>/gi;
let match;
let inlineCount = 0;
while ((match = scriptRe.exec(html)) !== null) {
  const attrs = match[1];
  if (/\bsrc\s*=/i.test(attrs) || /\btype\s*=\s*["']?module\b/i.test(attrs)) continue;
  const code = match[2];
  new vm.Script(code, { filename: harnessRel });
  checkSourceHygiene(`${harnessRel} inline script #${inlineCount + 1}`, code);
  inlineCount++;
}
if (inlineCount === 0) {
  throw new Error(`No inline scripts found in ${harnessRel}`);
}

console.log(`JS syntax & hygiene OK (${CHECK_FILES.length} files, ${inlineCount} inline scripts)`);
