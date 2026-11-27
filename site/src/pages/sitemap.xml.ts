import type { APIRoute } from "astro";
import config from "@/config";
import { getPosts, postUrl } from "@/utils/posts";

// /sitemap.xml: the home page, the tag index and every write-up, as the Hexo
// site listed them (tag and archive pages are noindex and left out).
export const GET: APIRoute = async () => {
  const posts = await getPosts();
  const newest = posts[0]?.data.date.toISOString();
  const urls = [
    ...posts.map(p => ({ loc: config.url + postUrl(p), lastmod: (p.data.updated ?? p.data.date).toISOString() })),
    { loc: `${config.url}/tags/`, lastmod: newest },
    { loc: `${config.url}/`, lastmod: newest },
  ];
  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.map(u => `  <url>\n    <loc>${u.loc}</loc>${u.lastmod ? `\n    <lastmod>${u.lastmod}</lastmod>` : ""}\n  </url>`).join("\n")}
</urlset>
`;
  return new Response(xml, { headers: { "Content-Type": "application/xml; charset=utf-8" } });
};
