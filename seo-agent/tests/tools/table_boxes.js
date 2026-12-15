// Where does a browser put the cells of each table? Used by the tests as an independent reading of
// table structure: Chromium lays the HTML out, and this prints every cell's box.
//
//   node table_boxes.js <file.html> [<file.html> ...]      -> JSON on stdout
//
// The pages are untrusted input: scripts are off and nothing is fetched from the network.
const fs = require('fs');
const { chromium } = require('playwright');

// Fixed layout gives every column a width of its own and every row a height of its own, even where no
// cell begins in it. With the default layout such a column collapses to nothing and cannot be seen.
const STYLE = '<style>table{border-collapse:collapse;table-layout:fixed;width:2200px}tr{height:26px}' +
  'td,th{border:1px solid #000;padding:2px;overflow:hidden;white-space:nowrap}td *,th *{display:inline}</style>';

(async () => {
  const browser = await chromium.launch();
  const context = await browser.newContext({ javaScriptEnabled: false, viewport: { width: 2400, height: 1200 } });
  await context.route('**/*', (route) => route.abort());
  const page = await context.newPage();
  const out = {};
  for (const file of process.argv.slice(2)) {
    const html = fs.readFileSync(file, 'utf8');
    await page.setContent(STYLE + html,
      { waitUntil: 'domcontentloaded' });
    out[file] = await page.evaluate(() => {
      const inCell = (el) => { for (let p = el.parentElement; p; p = p.parentElement) { if (p.tagName === 'TD' || p.tagName === 'TH') return true; } return false; };
      const own = (table, el) => el.closest('table') === table;
      return [...document.querySelectorAll('table')].filter((t) => !inCell(t)).map((table) => {
        // every cell of the table's own header and body sections, in document order
        return [...table.querySelectorAll('thead td, thead th, tbody td, tbody th')].filter((c) => own(table, c)).map((c) => {
          const b = c.getBoundingClientRect();
          return [b.left, b.top, b.right, b.bottom, c.textContent];
        });
      });
    });
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { console.error(String(err)); process.exit(1); });
