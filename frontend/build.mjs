// Bundles frontend/src/*.ts ES modules into the committed classic IIFE
// custom_components/scenic_zha/frontend/scenic-zha.js (zero build for HACS users).
//
// Usage:
//   npm run build:frontend   # rebuild bundle
//   npm run check:frontend   # verify committed bundle matches frontend/src/

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import * as esbuild from "esbuild";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");
const ENTRY = path.join(ROOT, "frontend/src/index.ts");
const OUTFILE = path.join(ROOT, "custom_components/scenic_zha/frontend/scenic-zha.js");
const CHECK = process.argv.includes("--check");

const BANNER = [
  "// GENERATED FILE — do not edit directly.",
  "// Edit modules under frontend/src/ and run `npm run build:frontend`.",
].join("\n");

const result = await esbuild.build({
  entryPoints: [ENTRY],
  bundle: true,
  format: "iife",
  platform: "browser",
  target: ["es2022"],
  minify: false,
  charset: "utf8",
  legalComments: "inline",
  conditions: ["production"],
  write: false,
  banner: { js: BANNER },
});

const raw = result.outputFiles[0].text.replace(/\r\n/g, "\n");
const output = raw.endsWith("\n") ? raw : `${raw}\n`;

if (CHECK) {
  const existing = fs.existsSync(OUTFILE)
    ? fs.readFileSync(OUTFILE, "utf8").replace(/\r\n/g, "\n")
    : "";
  if (existing !== output) {
    console.error("custom_components/scenic_zha/frontend/scenic-zha.js is out of date. Run: npm run build:frontend");
    process.exit(1);
  }
  console.log("Frontend bundle is up to date");
} else {
  fs.writeFileSync(OUTFILE, output, "utf8");
  const lines = output.split("\n").length - 1;
  console.log(`Built ${path.relative(ROOT, OUTFILE)} (${Buffer.byteLength(output, "utf8")} bytes, ${lines} lines)`);
}
