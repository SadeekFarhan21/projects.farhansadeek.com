// Distill draws citation and footnote markers and KaTeX math inside shadow
// roots, in dark colours that disappear on the dark page. Page CSS can't reach in there, so
// add the colours to each shadow root once Distill has rendered it.
(() => {
  const css = `
    .citation, .citation-number, sup, sup span {
      color: #a3a3a3 !important;
      font-family: 'Quicksand', system-ui, -apple-system, sans-serif !important;
    }
    :host(:hover) .citation-number, :host(:hover) sup { color: #f5f5f5 !important; }
    span.katex { color: #e5e5e5 !important; }
  `;
  const patch = () => {
    for (const el of document.querySelectorAll('d-cite, d-footnote, d-math')) {
      const root = el.shadowRoot;
      if (!root || root.querySelector('style[data-dark]')) continue;
      const style = document.createElement('style');
      style.dataset.dark = '';
      style.textContent = css;
      root.appendChild(style);
    }
  };
  const start = () => {
    patch();
    // Distill renders citations after the bibliography loads
    new MutationObserver(patch).observe(document.body, { childList: true, subtree: true });
    setTimeout(patch, 1500);
  };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start, { once: true });
  } else {
    start();
  }
})();
