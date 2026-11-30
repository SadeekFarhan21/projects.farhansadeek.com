import type { APIRoute } from "astro";
import { getPosts, orderedTags, postUrl } from "@/utils/posts";
import { toPlainText } from "@/lib/plain.mjs";

// /search.json: every post as title, URL, plain text and tags, kept from the
// Hexo site for anything that reads it (the site's own search is Pagefind)
export const GET: APIRoute = async () => {
  const posts = await getPosts();
  const data = posts.map(post => ({
    title: post.data.title,
    url: postUrl(post),
    content: toPlainText(post.rendered?.html ?? ""),
    ...(post.data.tags.length && { tags: orderedTags(post.data.tags) }),
  }));
  return new Response(JSON.stringify(data), { headers: { "Content-Type": "application/json" } });
};
