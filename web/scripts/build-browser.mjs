import { build } from "esbuild";
import { cp, mkdir, rm } from "node:fs/promises";
import { resolve } from "node:path";

const root = resolve(import.meta.dirname, "..");
const publicDir = resolve(root, "public");
const assetsDir = resolve(publicDir, "assets");
const sourceDir = resolve(root, "src");

await mkdir(assetsDir, { recursive: true });
await rm(resolve(assetsDir, "chunks"), { recursive: true, force: true });
for (const file of ["browser-app.js", "webllm-worker.js", "pdf.worker.min.mjs"]) {
  await rm(resolve(assetsDir, file), { force: true });
}

await build({
  entryPoints: {
    "browser-app": resolve(sourceDir, "browser-app.js"),
    "webllm-worker": resolve(sourceDir, "webllm-worker.js"),
  },
  outdir: assetsDir,
  entryNames: "[name]",
  chunkNames: "chunks/[name]-[hash]",
  assetNames: "assets/[name]-[hash]",
  bundle: true,
  splitting: true,
  format: "esm",
  platform: "browser",
  target: ["es2022"],
  minify: true,
  sourcemap: false,
  legalComments: "none",
  logLevel: "info",
});

const pdfjsBuild = resolve(root, "node_modules/pdfjs-dist/build");
await cp(resolve(pdfjsBuild, "pdf.worker.min.mjs"), resolve(assetsDir, "pdf.worker.min.mjs"));
await cp(resolve(root, "node_modules/pdfjs-dist/LICENSE"), resolve(assetsDir, "LICENSE.pdfjs.txt"));
console.log("Browser app, WebLLM worker, and PDF.js worker generated for static hosting.");
