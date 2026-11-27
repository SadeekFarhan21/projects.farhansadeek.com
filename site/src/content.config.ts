import { defineCollection } from "astro:content";
import type { Loader } from "astro/loaders";
import { z } from "astro/zod";
import fs from "node:fs/promises";
import path from "node:path";
import yaml from "js-yaml";
import dayjs from "dayjs";
import utc from "dayjs/plugin/utc";
import timezone from "dayjs/plugin/timezone";
import { renderPost, headingsOf } from "./lib/render.mjs";
import config from "./config";

dayjs.extend(utc);
dayjs.extend(timezone);

/**
 * Published posts, one file each in src/content/posts (drafts wait in
 * src/content/drafts and are never built; tools/publish.mjs moves them). Each file is
 * front matter plus Markdown; the body is rendered by src/lib/render.mjs, not
 * Astro's Markdown pipeline. Dates are written as local New York time
 * ("2026-09-13 13:43:19"), as they were under Hexo.
 */
function postsLoader(dir: string): Loader {
  return {
    name: "projects-posts",
    async load({ store, parseData, generateDigest, logger, watcher }) {
      const base = path.resolve(dir);
      async function loadAll() {
        store.clear();
        let files: string[] = [];
        try {
          files = (await fs.readdir(base)).filter(f => f.endsWith(".md") && !f.startsWith("_"));
        } catch {
          return;
        }
        for (const file of files.sort()) {
          const raw = await fs.readFile(path.join(base, file), "utf8");
          const match = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(raw);
          if (!match) {
            logger.warn(`${file}: no front matter, skipped`);
            continue;
          }
          // CORE_SCHEMA keeps dates as strings, to be read in the site's zone
          const front = (yaml.load(match[1], { schema: yaml.CORE_SCHEMA }) ?? {}) as Record<string, unknown>;
          const body = raw.slice(match[0].length);
          const id = file.replace(/\.md$/, "");
          if (front.date != null) {
            front.date = dayjs.tz(String(front.date), config.timezone).toDate();
          }
          const data = await parseData({ id, data: front, filePath: path.join(dir, file) });
          const html = renderPost(body);
          store.set({
            id,
            data,
            body,
            filePath: path.join(dir, file),
            digest: generateDigest(raw),
            rendered: { html, metadata: { headings: headingsOf(html) } },
          });
        }
      }
      await loadAll();
      watcher?.add(base);
      watcher?.on("all", (_event, changed) => {
        if (path.resolve(changed).startsWith(base)) void loadAll();
      });
    },
  };
}

const schema = z.object({
  title: z.string(),
  // The browser tab's short name, when the headline would truncate there
  tab_title: z.string().optional(),
  description: z.string(),
  date: z.date(),
  updated: z.date().optional(),
  tags: z.array(z.string()).default([]),
  // Link to the project's code, shown as a GitHub mark in the post header
  code: z.string().optional(),
  layout: z.string().optional(),
});

const posts = defineCollection({ loader: postsLoader("src/content/posts"), schema });
export const collections = { posts };
