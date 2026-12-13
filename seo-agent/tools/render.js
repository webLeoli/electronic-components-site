// Render pages in a real browser and print the SEO signals the DOM ends up with,
// one JSON object per line. Used to cross-check the raw-HTML parser against what a
// JavaScript-executing crawler sees.  usage: node render.js URL [URL...]
const { chromium } = require('playwright');

(async () => {
  const proxy = process.env.HTTPS_PROXY ? { server: process.env.HTTPS_PROXY } : undefined;
  const browser = await chromium.launch({ proxy });
  const page = await browser.newPage({ userAgent: 'fpgacenter-seo-agent/0.1 (site-owner audit; render check)' });
  for (const url of process.argv.slice(2)) {
    try {
      const response = await page.goto(url, { waitUntil: 'networkidle', timeout: 45000 });
      const signals = await page.evaluate(() => {
        const attr = (sel, name) => document.querySelector(sel)?.getAttribute(name)?.replace(/\s+/g, ' ').trim() ?? null;
        const types = new Set();
        const walk = (n) => {
          if (Array.isArray(n)) n.forEach(walk);
          else if (n && typeof n === 'object') {
            [].concat(n['@type'] ?? []).forEach((t) => types.add(t));
            Object.values(n).forEach(walk);
          }
        };
        document.querySelectorAll('script[type="application/ld+json"]').forEach((s) => {
          try { walk(JSON.parse(s.textContent)); } catch (e) { /* counted by the parser */ }
        });
        const main = document.querySelector('main') ?? document.body;
        return {
          title: document.title.replace(/\s+/g, ' ').trim() || null,
          description: attr('meta[name="description"]', 'content'),
          robots: attr('meta[name="robots"]', 'content'),
          canonical: attr('link[rel="canonical"]', 'href'),
          h1: [...document.querySelectorAll('h1')].map((h) => h.textContent.replace(/\s+/g, ' ').trim()),
          jsonld: [...types].sort(),
          // every text node in the DOM, the way the parser counts (collapsed <details> included)
          dom_words: (() => {
            const skip = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'svg']);
            const walker = document.createTreeWalker(main, NodeFilter.SHOW_TEXT, {
              acceptNode: (n) => {
                for (let e = n.parentElement; e && e !== main.parentElement; e = e.parentElement) {
                  if (skip.has(e.tagName)) return NodeFilter.FILTER_REJECT;
                }
                return NodeFilter.FILTER_ACCEPT;
              },
            });
            const parts = [];
            while (walker.nextNode()) parts.push(walker.currentNode.nodeValue);
            return parts.join(' ').replace(/\s+/g, ' ').trim().split(' ').filter(Boolean).length;
          })(),
          // what a visitor sees without clicking anything
          visible_words: main.innerText.replace(/\s+/g, ' ').trim().split(' ').filter(Boolean).length,
        };
      });
      console.log(JSON.stringify({ url, status: response.status(), ...signals }));
    } catch (e) {
      console.log(JSON.stringify({ url, error: String(e).slice(0, 200) }));
    }
  }
  await browser.close();
})();
