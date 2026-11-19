import { defineConfig, fontProviders } from "astro/config";
import tailwindcss from "@tailwindcss/vite";

// Posts are rendered by src/lib/render.mjs (markdown-it, Temml, highlight.js),
// the pipeline the site used under Hexo, so Astro's own Markdown pipeline is
// not involved. Fonts and the page frame follow writing.farhansadeek.com.
export default defineConfig({
  site: "https://projects.farhansadeek.com",
  trailingSlash: "ignore",
  build: { format: "directory" },
  vite: {
    plugins: [tailwindcss()],
  },
  fonts: [
    {
      // Variable, so body text can sit at 550 like farhansadeek.com.
      name: "Quicksand",
      cssVariable: "--font-quicksand",
      provider: fontProviders.google(),
      fallbacks: ["sans-serif"],
      weights: ["300 700"],
      styles: ["normal"],
    },
    {
      name: "Azeret Mono",
      cssVariable: "--font-azeret-mono",
      provider: fontProviders.google(),
      fallbacks: ["monospace"],
      weights: ["100 900"],
      styles: ["normal", "italic"],
    },
  ],
});
