// Turns a post's Markdown into the HTML the site has always served. This is
// the pipeline the Hexo build ran, kept as-is so no write-up changes when the
// site moved to Astro:
//
//   1. fenced code is highlighted with highlight.js through hexo-util, into
//      <figure class="highlight lang"> (styled in src/styles/code.css), and
//      held aside so Markdown never sees it
//   2. markdown-it renders the rest: raw HTML allowed, no smart quotes,
//      $...$ and $$...$$ to MathML at build time with Temml (temml.css), and
//      an id on every h2..h6 for the contents list and in-page links
//   3. the post filters: citations inline, diagram aspect ratios, tables in
//      a scroll box, and external links opening in a new tab
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import MarkdownIt from "markdown-it";
import texmath from "markdown-it-texmath";
import temml from "temml";
// hexo-util is CommonJS: take its default export, then the functions
import hexoUtil from "hexo-util";
const { highlight, slugize, isExternalLink } = hexoUtil;

export const SITE_URL = "https://projects.farhansadeek.com";

// The other farhansadeek.com sites open in the same tab, like the site bar;
// photos (a separate app) is left out so it opens in a new tab
const SAME_TAB_HOSTS = [
  "farhansadeek.com",
  "www.farhansadeek.com",
  "writing.farhansadeek.com",
  "academic.farhansadeek.com",
  "notes.farhansadeek.com",
  "research.farhansadeek.com",
];

// ---------------------------------------------------------------- code
const rBacktick =
  /^((?:(?:[^\S\r\n]*>){0,3}|[-*+]|[0-9]+\.)[^\S\r\n]*)(`{3,}|~{3,})[^\S\r\n]*((?:.*?[^`\s])?)[^\S\r\n]*\n((?:[\s\S]*?\n)?)(?:(?:[^\S\r\n]*>){0,3}[^\S\r\n]*)\2[^\S\r\n]?(\n+|$)/gm;
const rLangCaption = /([^\s]+)\s*(.+)?/;
const rAllOptions = /([^\s]+)\s+(.+?)\s+(https?:\/\/\S+|\/\S+)\s*(.+)?/;
const rComment = /(<!--[\s\S]*?-->)/g;
const escapeBraces = s => s.replace(/{/g, "&#123;").replace(/}/g, "&#125;");

function codeBlocks(markdown, stash) {
  if (!markdown.includes("```") && !markdown.includes("~~~")) return markdown;
  const comments = [];
  let m;
  rComment.lastIndex = 0;
  while ((m = rComment.exec(markdown)) !== null) comments.push([m.index, m.index + m[0].length]);

  return markdown.replace(rBacktick, (all, start, _fence, args, body, end, at) => {
    // A fence inside an HTML comment stays as written
    if (comments.some(([a, b]) => a < at && b > at + all.length)) return escapeBraces(all);
    let content = body.replace(/\n$/, "");
    let lang;
    let caption;
    const head = (args || "").split("=").shift();
    if (head) {
      const match = rAllOptions.exec(head) || rLangCaption.exec(head);
      if (match) {
        lang = match[1];
        if (match[2]) {
          caption = `<span>${match[2]}</span>`;
          if (match[3]) caption += `<a href="${match[3]}">${match[4] ? match[4] : "link"}</a>`;
        }
      }
    }
    if (start.includes(">")) {
      const depth = start.split(">").length - 1;
      content = content.replace(new RegExp(`^([^\\S\\r\\n]*>){0,${depth}}([^\\S\\r\\n]|$)`, "mg"), "");
    }
    const html = highlight(content, {
      lang,
      caption,
      gutter: false,
      wrap: true,
      autoDetect: false,
      firstLine: 1,
      mark: [],
    });
    stash.push(escapeBraces(html));
    return `${start}<!--code￼${stash.length - 1}-->${end}`;
  });
}

// ------------------------------------------------------------ markdown
function anchors(md) {
  let seen = {};
  const original = md.renderer.rules.heading_open;
  md.renderer.rules.heading_open = function (tokens, idx, options, env, self) {
    if (Number(tokens[idx].tag.slice(1)) >= 2) {
      const title = tokens[idx + 1].children.reduce((acc, t) => acc + t.content, "");
      let slug = slugize(title, { transform: 1, separator: "-" });
      if (Object.prototype.hasOwnProperty.call(seen, slug)) {
        seen[slug] += 1;
        slug = `${slug}-${seen[slug]}`;
      } else {
        seen[slug] = 1;
      }
      tokens[idx].attrs = tokens[idx].attrs || [];
      tokens[idx].attrs.push(["id", slug]);
    }
    return original
      ? original.call(this, tokens, idx, options, env, self)
      : self.renderToken(tokens, idx, options);
  };
  md.core.ruler.push("clear_anchor_title_store", () => {
    seen = {};
  });
}

const md = new MarkdownIt("default", {
  html: true,
  xhtmlOut: false,
  breaks: false,
  linkify: false,
  typographer: false,
});
// Temml renders an unknown command as red text (#b22222) instead of throwing,
// so look for red in a new post's math after building
md.use(texmath, { engine: temml, delimiters: "dollars", katexOptions: { throwOnError: false } });
md.use(anchors);

// -------------------------------------------------------- post filters

// Citation markers are written as <sup>[[3]](#ref-3)</sup>. Each becomes an
// inline <a class="cite" href="#ref-3">[3]</a> at body size; a run of them
// is held to the word before it by a no-break space and to each other by word
// joiners, so it never wraps onto a line of its own. The list under the
// References heading gets class="references".
const CITE_RUN = /(?:<sup>\s*<a href="#ref-\d+">\[\d+\]<\/a>\s*<\/sup>)+/g;
const CITE_ONE = /<a href="#ref-(\d+)">\[\d+\]<\/a>/g;
const REFS = /(<h2 id="references">[\s\S]*?<\/h2>\s*)<ol>/;
function citations(html) {
  return html
    .replace(CITE_RUN, (run, offset, all) => {
      const cites = [...run.matchAll(CITE_ONE)]
        .map(m => `<a class="cite" href="#ref-${m[1]}">[${m[1]}]</a>`)
        .join("&#8288;");
      const gap = /\s/.test(all[offset - 1] || " ") ? "" : "&nbsp;";
      return gap + cites;
    })
    .replace(REFS, '$1<ol class="references">');
}

// Each Excalidraw diagram (<figure class="excal">) gets its aspect ratio as
// --excal-ar, so figures.css sizes it to the picture before the image loads
const EXCAL = /<figure class="excal"([^>]*)>([\s\S]*?<img\b[^>]*?\bwidth="(\d+)"[^>]*?\bheight="(\d+)")/g;
function diagramRatios(html) {
  return html.replace(EXCAL, (match, attrs, rest, w, h) => {
    if (/\bstyle=/.test(attrs) || !+w || !+h) return match;
    return `<figure class="excal"${attrs} style="--excal-ar: ${(w / h).toFixed(4)}">${rest}`;
  });
}

// Each diagram is drawn twice, for the dark page and the light one
// (tools/excalidraw/palette.json): <name>.webp and <name>-light.webp, or
// .svg for the clickable ones. A post names the dark picture; here the light
// one is put beside it, and figures.css shows the one for the page's theme.
// (the site builds from its own folder, site/)
const DIAGRAMS = join(process.cwd(), "public", "img", "diagrams");
const EXCAL_LINK = /<a href="\/img\/diagrams\/([a-z0-9-]+)\.webp" class="excal-link"([^>]*)>(<img\b[^>]*>)<\/a>/g;
const EXCAL_SVG = /(<figure class="excal excal-interactive" data-diagram="([a-z0-9-]+)"[^>]*>)<svg class="excal-svg"([\s\S]*?<\/svg>)/g;
function diagramThemes(html) {
  return html
    .replace(EXCAL_LINK, (match, name, attrs, img) => {
      if (!existsSync(join(DIAGRAMS, `${name}-light.webp`))) return match;
      const light = img.replaceAll(`/img/diagrams/${name}.webp`, `/img/diagrams/${name}-light.webp`);
      return (
        `<a href="/img/diagrams/${name}.webp" class="excal-link excal-dark"${attrs}>${img}</a>` +
        `<a href="/img/diagrams/${name}-light.webp" class="excal-link excal-light"${attrs}>${light}</a>`
      );
    })
    .replace(EXCAL_SVG, (match, open, name, rest) => {
      const file = join(DIAGRAMS, `${name}-light.svg`);
      if (!existsSync(file)) return match;
      // The light drawing, with the dark one's label (its alt text)
      const label = /^[^>]*?\saria-label="[^"]*"/.exec(rest)?.[0].match(/aria-label="[^"]*"/)?.[0] ?? "";
      const light = readFileSync(file, "utf8").replace('class="excal-svg"', `class="excal-svg excal-light" ${label}`);
      return `${open}<svg class="excal-svg excal-dark"${rest}${light}`;
    });
}

// Markdown tables scroll inside a labelled box (code renders as a <table>
// inside figure.highlight and is left alone: only tables with a <thead>)
const TABLE = /<table>(\s*<thead>[\s\S]*?<\/table>)/g;
function tableLabel(html) {
  const head = /<thead>[\s\S]*?<\/thead>/.exec(html);
  if (!head) return "Table";
  const cells = [...head[0].matchAll(/<th[^>]*>([\s\S]*?)<\/th>/g)]
    .map(m => m[1].replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim())
    .filter(Boolean)
    .slice(0, 3);
  const text = cells.join(", ").replace(/"/g, "&quot;");
  return text ? `Table: ${text}` : "Table";
}
function wrapTables(html) {
  return html.replace(
    TABLE,
    (match, rest) => `<div class="table-wrap" role="region" aria-label="${tableLabel(rest)}"><table>${rest}</div>`
  );
}

const A_TAG = /<a\s[^<>]*?href=["']((?:https?:|\/\/)[^<>"']+)["'][^<>]*>/gi;
export function externalLinks(html) {
  return html.replace(A_TAG, (tag, href) => {
    if (!isExternalLink(href, SITE_URL, SAME_TAB_HOSTS) || /target=/i.test(tag)) return tag;
    if (/rel=/i.test(tag)) {
      tag = tag.replace(/rel=["']([^<>"']*)["']/i, (relStr, rel) =>
        rel.includes("noopener") ? relStr : `rel="${rel} noopener"`
      );
      return tag.replace("href=", 'target="_blank" href=');
    }
    return tag.replace("href=", 'target="_blank" rel="noopener" href=');
  });
}

/** Render a post body (front matter already removed) to HTML. */
export function renderPost(markdown) {
  const stash = [];
  const text = codeBlocks(markdown, stash);
  let html = md.render(text);
  html = html.replace(/(?:<|&lt;)!--code￼(\d+)--(?:>|&gt;)/g, (_, i) => stash[Number(i)]);
  html = citations(html);
  html = diagramThemes(diagramRatios(html));
  html = wrapTables(html);
  html = externalLinks(html);
  return html;
}

/** The h2/h3 headings of rendered HTML, for the contents list. */
export function headingsOf(html) {
  const out = [];
  for (const m of html.matchAll(/<h([23]) id="([^"]+)"[^>]*>([\s\S]*?)<\/h\1>/g)) {
    const text = m[3]
      .replace(/<[^>]+>/g, "")
      .replace(/&amp;/g, "&")
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">")
      .replace(/&quot;/g, '"')
      .replace(/&#39;/g, "'")
      .trim();
    out.push({ depth: Number(m[1]), slug: m[2], text });
  }
  return out;
}

/**
 * Minutes to read: words of running text at 230 a minute, at least 1. The
 * References section and everything after it, figures, code, math and
 * citation markers don't count.
 */
export function readMinutes(html) {
  const plain = String(html || "")
    .replace(/<h2[^>]*id="references"[\s\S]*$/, " ")
    .replace(/<(script|style|svg|figure|pre|math|eqn|eq)\b[\s\S]*?<\/\1>/g, " ")
    .replace(/<a class="cite"[^>]*>[\s\S]*?<\/a>/g, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&(#x?[0-9a-f]+|[a-z]+);/gi, " ");
  const words = (plain.match(/[A-Za-z0-9_'-]+/g) || []).length;
  return Math.max(1, Math.round(words / 230));
}
