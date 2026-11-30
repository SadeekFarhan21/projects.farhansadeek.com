import type { APIRoute } from "astro";
import path from "node:path";
import config from "@/config";
import { getPosts, orderedTags, postUrl } from "@/utils/posts";
import { postText, oneLine } from "@/lib/plain.mjs";

// /projects.txt: every published write-up, newest first, as plain text: an
// index, then each post's Markdown with diagrams replaced by their alt text
// and charts by their data. Readable with curl and easy for scripts and LLMs.
export const GET: APIRoute = async () => {
  const posts = await getPosts();
  const base = config.url;
  const dataDir = path.resolve("public/data");
  const url = (p: (typeof posts)[number]) => base + postUrl(p);
  // UTC calendar dates, as the Hexo-built file had them
  const day = (d: Date) => d.toISOString().slice(0, 10);

  const lines = [
    `# ${config.title}`,
    "",
    oneLine(config.description),
    "",
    `Author: ${config.author}`,
    `Site: ${base}/`,
    `Feed: ${base}/atom.xml`,
    `Source: ${config.codeUrl}`,
    `Projects: ${posts.length}`,
    "",
    "## Index",
    "",
  ];
  posts.forEach((p, i) => {
    lines.push(`${i + 1}. ${oneLine(p.data.title)} (${day(p.data.date)})`);
    lines.push(`   ${url(p)}`);
    if (p.data.description) lines.push(`   ${oneLine(p.data.description)}`);
  });
  lines.push("");
  for (const p of posts) {
    lines.push("", "=".repeat(80), "");
    lines.push(`# ${oneLine(p.data.title)}`, "");
    lines.push(`Date: ${day(p.data.date)}`);
    lines.push(`URL: ${url(p)}`);
    if (p.data.tags.length) lines.push(`Tags: ${orderedTags(p.data.tags).join(", ")}`);
    if (p.data.code) lines.push(`Code: ${p.data.code}`);
    if (p.data.description) lines.push(`Summary: ${oneLine(p.data.description)}`);
    lines.push("", postText(p.body ?? "", base, dataDir), "");
  }
  return new Response(lines.join("\n"), { headers: { "Content-Type": "text/plain; charset=utf-8" } });
};
