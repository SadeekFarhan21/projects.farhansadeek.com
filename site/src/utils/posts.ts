import { getCollection, type CollectionEntry } from "astro:content";
import dayjs from "dayjs";
import utc from "dayjs/plugin/utc";
import timezone from "dayjs/plugin/timezone";
// hexo-util is CommonJS: take its default export, then the function
import hexoUtil from "hexo-util";
const { slugize } = hexoUtil;
import config from "@/config";

dayjs.extend(utc);
dayjs.extend(timezone);

export type Post = CollectionEntry<"posts">;

// A post's tags are listed in the order the site first meets each tag,
// reading posts by file name (the order Hexo listed them in)
let tagOrder: string[] = [];

/** Every published post, newest first. */
export async function getPosts(): Promise<Post[]> {
  const posts = await getCollection("posts");
  tagOrder = [];
  for (const post of [...posts].sort((a, b) => a.id.localeCompare(b.id))) {
    for (const tag of post.data.tags) if (!tagOrder.includes(tag)) tagOrder.push(tag);
  }
  return posts.sort((a, b) => b.data.date.getTime() - a.data.date.getTime());
}

/** A post's tags in the site's order. */
export const orderedTags = (tags: string[]) =>
  [...tags].sort((a, b) => tagOrder.indexOf(a) - tagOrder.indexOf(b));

export const postUrl = (post: Post) => `/posts/${post.id}/`;

/** A date in the site's zone, e.g. "Sep 13, 2026". */
export const formatDate = (date: Date, format = "MMM D, YYYY") =>
  dayjs(date).tz(config.timezone).format(format);

/** The year and month a post is filed under in the archive, in the site's zone. */
export const yearMonth = (date: Date) => {
  const d = dayjs(date).tz(config.timezone);
  return { year: d.year(), month: d.month() + 1 };
};

export const tagSlug = (tag: string) => slugize(tag, { transform: 1 });
export const tagUrl = (tag: string) => `/tags/${tagSlug(tag)}/`;

/** Tags shown on a post and in lists: languages hidden, at most maxTags. */
export function displayTags(tags: string[]): string[] {
  const hidden = new Set(config.hiddenTags.map(t => t.toLowerCase()));
  return orderedTags(tags)
    .filter(t => !hidden.has(t.toLowerCase()))
    .slice(0, config.maxTags);
}

/** Every tag with its posts (newest first), sorted by name. */
export function tagsOf(posts: Post[]) {
  const map = new Map<string, Post[]>();
  for (const post of posts) {
    for (const tag of post.data.tags) {
      if (!map.has(tag)) map.set(tag, []);
      map.get(tag)!.push(post);
    }
  }
  return [...map.entries()]
    .map(([name, list]) => ({ name, slug: tagSlug(name), posts: list }))
    .sort((a, b) => a.name.localeCompare(b.name, "en", { sensitivity: "accent" }));
}
