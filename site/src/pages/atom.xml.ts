import type { APIRoute } from "astro";
import config from "@/config";
import { getPosts, orderedTags, postUrl, tagUrl } from "@/utils/posts";

// The Atom feed at /atom.xml, as the Hexo site served it: the 20 newest
// write-ups with their full HTML.
const esc = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const cdata = (s: string) => `<![CDATA[${s.replace(/]]>/g, "]]]]><![CDATA[>")}]]>`;

export const GET: APIRoute = async () => {
  const posts = (await getPosts()).slice(0, 20);
  const base = config.url;
  const author = `<author>\n      <name>${esc(config.author)}</name>\n      <email>${esc(config.email)}</email>\n    </author>`;
  const updated = posts[0]?.data.date.toISOString() ?? new Date(0).toISOString();
  const entries = posts.map(post => {
    const url = base + postUrl(post);
    const date = post.data.date.toISOString();
    const categories = orderedTags(post.data.tags)
      .map(tag => `    <category term="${esc(tag)}" scheme="${base}${tagUrl(tag)}"/>`)
      .join("\n");
    return `  <entry>
    ${author}
${categories}
    <content>
      ${cdata(post.rendered?.html ?? "")}
    </content>
    <id>${url}</id>
    <link href="${url}"/>
    <published>${date}</published>
    <summary type="html">${esc(post.data.description)}</summary>
    <title>${esc(post.data.title)}</title>
    <updated>${(post.data.updated ?? post.data.date).toISOString()}</updated>
  </entry>`;
  });
  const xml = `<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <author>
    <name>${esc(config.author)}</name>
    <email>${esc(config.email)}</email>
  </author>
  <id>${base}/</id>
  <link href="${base}/" rel="alternate"/>
  <link href="${base}/atom.xml" rel="self"/>
  <rights>All rights reserved ${new Date().getFullYear()}, ${esc(config.author)}</rights>
  <subtitle>${esc(config.description)}</subtitle>
  <title>${esc(config.title)}</title>
  <updated>${updated}</updated>
${entries.join("\n")}
</feed>
`;
  return new Response(xml, { headers: { "Content-Type": "application/atom+xml; charset=utf-8" } });
};
