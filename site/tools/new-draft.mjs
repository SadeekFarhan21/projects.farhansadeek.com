#!/usr/bin/env node
// Start a draft: `pnpm new my-project` writes src/content/drafts/my-project.md
// with the front matter every post carries. Drafts are never built; publish
// them with `pnpm run publish my-project` (tools/publish.mjs).
import { existsSync, writeFileSync, mkdirSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const site = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const slug = (process.argv[2] || "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
if (!slug) {
  console.error("Usage: pnpm new <slug>");
  process.exit(1);
}
const dir = path.join(site, "src", "content", "drafts");
const file = path.join(dir, `${slug}.md`);
if (existsSync(file)) {
  console.error(`Already exists: ${path.relative(site, file)}`);
  process.exit(1);
}
mkdirSync(dir, { recursive: true });
writeFileSync(
  file,
  `---
title: ""
tab_title: ""
code: https://github.com/SadeekFarhan21/projects.farhansadeek.com/tree/main/${slug}
tags:
  -
description: >-

---

`,
);
console.log(`Draft: ${path.relative(site, file)}  ->  /posts/${slug}/ once published`);
