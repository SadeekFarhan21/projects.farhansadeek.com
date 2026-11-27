// Plain-text views of the posts: /search.json (every post's rendered HTML as
// text) and /projects.txt (the Markdown with diagrams and charts turned into
// text). Ported from the Hexo site's scripts/search-plain.js and
// scripts/projects-txt.js.
import fs from "node:fs";
import path from "node:path";

const NAMED = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", hellip: "…", mdash: "—", ndash: "–", rsquo: "’", lsquo: "‘", rdquo: "”", ldquo: "“", times: "×", minus: "−" };

function unescapeHTML(s) {
  return s.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (m, e) => {
    if (e[0] === "#") {
      const code = e[1] === "x" || e[1] === "X" ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
      try {
        return String.fromCodePoint(code);
      } catch {
        return m;
      }
    }
    return Object.prototype.hasOwnProperty.call(NAMED, e.toLowerCase()) ? NAMED[e.toLowerCase()] : m;
  });
}

// MathML elements that do not read sensibly once flattened to text
const COMPLEX_MATH = /<(mfrac|msqrt|mroot|msub|msup|msubsup|munder|mover|munderover|mtable|mmultiscripts)\b/;
const mathText = html => unescapeHTML(html.replace(/<[^>]+>/g, "")).replace(/\s+/g, " ").trim();

/** A post's rendered HTML as search text. */
export function toPlainText(html) {
  const s = String(html || "")
    .replace(/<(script|style|svg|noscript|template)\b[\s\S]*?<\/\1>/gi, " ")
    .replace(/<!--[\s\S]*?-->/g, " ")
    .replace(/<figure\b[\s\S]*?<\/figure>/gi, " ")
    .replace(/(?:&nbsp;|&#8288;)?<a\b[^>]*href="#ref[^"]*"[^>]*>[\s\S]*?<\/a>/gi, "")
    .replace(/<eqn\b[^>]*>[\s\S]*?<\/eqn>/gi, " [equation] ")
    .replace(/<eq\b[^>]*>([\s\S]*?)<\/eq>/gi, (m, inner) => {
      const text = mathText(inner);
      return !COMPLEX_MATH.test(inner) && text.length <= 24 ? text : "[math]";
    })
    .replace(/<math\b[\s\S]*?<\/math>/gi, " [math] ")
    .replace(/<\/?(p|div|li|ul|ol|h[1-6]|tr|td|th|table|blockquote|pre|br|hr|section|dt|dd)\b[^>]*>/gi, " ")
    .replace(/<[^>]+>/g, "");
  return unescapeHTML(s).replace(/\s+/g, " ").trim();
}

const oneLine = s => String(s || "").replace(/\s+/g, " ").trim();
const unescapeAttr = s =>
  String(s || "")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&");
const fmt = v => (typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 6 }) : String(v));

// A chart's JSON (public/data/<name>.json) as a short text block
function chartText(dataDir, name) {
  let d;
  try {
    d = JSON.parse(fs.readFileSync(path.join(dataDir, name + ".json"), "utf8"));
  } catch {
    return "";
  }
  if (!d.title) return "";
  const out = [`[Chart] ${oneLine(d.title)}`];
  if (d.subtitle) out.push(oneLine(d.subtitle));
  if (d.unit) out.push(`Unit: ${oneLine(d.unit)}`);
  if (Array.isArray(d.rows)) {
    d.rows.forEach(r => out.push(`- ${oneLine(r.label)}: ${fmt(r.value)}${r.detail ? ` (${oneLine(r.detail)})` : ""}`));
  }
  if (Array.isArray(d.series) && Array.isArray(d.categories)) {
    d.series.forEach(s => {
      const vals = d.categories.map((c, i) => `${oneLine(c)} ${fmt((s.values || [])[i])}`);
      out.push(`- ${oneLine(s.name)}: ${vals.join("; ")}`);
    });
  }
  if (Array.isArray(d.entities)) {
    const x = d.xLabel ? `${oneLine(d.xLabel)} ` : "x=";
    d.entities.forEach(e => {
      const pts = (e.points || []).map(p => `${x}${fmt(p.x)}: ${fmt(p.value)}`);
      out.push(`- ${oneLine(e.name)}: ${pts.join("; ")}`);
    });
  }
  if (d.caption) out.push(oneLine(d.caption));
  return out.join("\n");
}

/** A post's Markdown with site-only HTML turned into text. Fenced code is left alone. */
export function postText(markdown, base, dataDir) {
  return markdown
    .split(/(^```[\s\S]*?^```)/m)
    .map((part, i) => {
      if (i % 2) return part;
      return part
        .replace(/<figure\b[^>]*data-figure="chart:([^"]+)"[^>]*>\s*<\/figure>/g, (m, name) => chartText(dataDir, name))
        .replace(/<figure\b[^>]*class="excal[^"]*"[\s\S]*?<\/figure>/g, m => {
          const alt = m.match(/\balt="([^"]*)"/) || m.match(/\baria-label="([^"]*)"/);
          return alt ? `[Diagram] ${oneLine(unescapeAttr(alt[1]))}` : "";
        })
        .replace(/<figure\b[\s\S]*?<\/figure>/g, "")
        .replace(/!\[([^\]]*)\]\([^)]*\)/g, (m, alt) => (alt ? `[Image] ${oneLine(alt)}` : ""))
        .replace(/<sup>\s*\[\[(\d+)\]\]\(#ref-\d+\)\s*<\/sup>/g, "[$1]")
        .replace(/<span id="ref-\d+"><\/span>/g, "")
        .replace(/<\/?(sup|sub)>/g, "")
        .replace(/\]\(\//g, `](${base}/`);
    })
    .join("")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export { oneLine };
