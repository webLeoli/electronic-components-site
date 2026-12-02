import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { catalogDb } from './catalog-db.mjs';
import { honestHtml as honest } from './catalog-http-checks.mjs';

const db = catalogDb();
const args = process.argv.slice(2);
const option = (name, fallback) => args.includes(name) ? args[args.indexOf(name) + 1] : fallback;
const batchId = option('--batch', 'interim_20261013');
const out = option('--out', 'output/catalog-clean');
const origin = 'http://127.0.0.1:3014';
const report = { redirects: 0, redirectTargets: 0, keepSamples: 0, pages: [], sitemapProducts: 0, sitemapShards: 0 };
const get = async path => {
  const response = await fetch(`${origin}${path}`, { redirect: 'manual', signal: AbortSignal.timeout(90000) });
  return { status: response.status, location: response.headers.get('location'), body: await response.text() };
};
try {
  const redirects = await db.catalogRedirect.findMany();
  const old = new Set(redirects.map(r => r.oldPath));
  for (const r of redirects) {
    const response = await get(r.oldPath);
    assert.equal(response.status, 301, r.oldPath);
    assert.equal(new URL(response.location, origin).pathname, r.newPath, r.oldPath);
    report.redirects++;
  }
  const targets = [...new Set(redirects.map(r => r.newPath))];
  // Bounded concurrency avoids turning local verification into a DB stress test.
  for (let i = 0; i < targets.length; i += 4) {
    await Promise.all(targets.slice(i, i + 4).map(async path => {
      const response = await get(path); assert.equal(response.status, 200, path); honest(response.body, path); report.redirectTargets++;
    }));
  }
  const keep = await db.$queryRawUnsafe(`WITH candidates AS MATERIALIZED (
    SELECT url, payload FROM "CatalogStaging" WHERE "batchId"=$1 AND kind='parts_clean' AND payload->>'action'='keep'
    ORDER BY md5(url) LIMIT 500
  ) SELECT s.url FROM candidates s
    JOIN "Manufacturer" m ON m.slug=s.payload->>'manufacturer_clean' JOIN "Product" p ON p."partNumber"=s.payload->>'part_number_clean' AND p.manufacturer=m.name
    WHERE p."duplicateOfId" IS NULL AND p."catalogState"='active' ORDER BY md5(s.url) LIMIT 200`, batchId);
  assert.equal(keep.length, 200, 'Keep sample must contain 200 reachable records');
  for (let i = 0; i < keep.length; i += 4) {
    await Promise.all(keep.slice(i, i + 4).map(async r => {
      const path = new URL(r.url).pathname; const response = await get(path);
      assert.equal(response.status, 200, path); honest(response.body, path); report.keepSamples++;
    }));
  }
  for (const path of ['/', '/product/altera/EP20K60EQI208-2X', '/product/adlink-technology/HPCI-14S%2FATX', '/product/altera/5SGXEA7K2F40C2', '/product/altera/5SGXMA3E3H29I3N', '/product/altera/10AS066H2F34I2SGES', '/product/netlist/H26M41208HPRI', '/manufacturer/amd', '/manufacturer/sk-hynix', '/series/altera-stratix-v']) {
    const r = await get(path); assert.equal(r.status, 200, path); honest(r.body, path);
    if (path.includes('5SGX')) {
      assert.match(r.body, /Obsolete/); assert.match(r.body, /PDN200[79]/);
      const productLd = [...r.body.matchAll(/<script type="application\/ld\+json">([^<]+)<\/script>/g)].map(m => JSON.parse(m[1])).find(ld => ld['@type'] === 'Product');
      assert.equal(productLd.additionalProperty.find(p => p.name === 'Lifecycle Status').value, 'Obsolete');
    }
    if (path.includes('SGES')) assert.match(r.body, /Engineering Sample \(ES\)/);
    report.pages.push(path);
  }
  const batch = await db.catalogBatch.findUnique({ where: { id: batchId } });
  if (batchId === 'interim_20261018') {
    const path = '/product/micron-technology/ECF620AAACN-C1-Y3-ES';
    const r = await get(path); assert.equal(r.status, 200); honest(r.body, path);
    assert.match(r.body, /Engineering Sample \(ES\)/); report.pages.push(path);
  }
  for (const held of batch.manifest.heldRedirects || []) {
    const path = new URL(held.url).pathname;
    const r = await get(path); assert.equal(r.status, 200, path); honest(r.body, path);
    assert.ok(!old.has(path), 'A held merge must not become a redirect');
    report.pages.push(path);
  }
  // A decoded slash and a lowercase encoded slash must both 301 to one canonical path.
  for (const [from, to] of [['/product/adlink-technology/HPCI-14S/ATX', '/product/adlink-technology/HPCI-14S%2FATX'], ['/product/adlink-technology/HPCI-14S%2fATX', '/product/adlink-technology/HPCI-14S%2FATX']]) {
    const r = await get(from); assert.equal(r.status, 301); assert.equal(new URL(r.location, origin).pathname, to);
  }
  const maxCategory = await db.$queryRawUnsafe(`WITH RECURSIVE descendants AS (
    SELECT id AS root, id FROM "Category" UNION ALL SELECT d.root, c.id FROM descendants d JOIN "Category" c ON c."parentId"=d.id
    ) SELECT c.slug, COUNT(*)::int AS count FROM descendants d JOIN "Category" c ON c.id=d.root JOIN "Product" p ON p."categoryId"=d.id
    WHERE p."catalogState"='active' AND p."duplicateOfId" IS NULL GROUP BY c.slug ORDER BY count DESC LIMIT 1`);
  const last = Math.ceil(maxCategory[0].count / 20); assert.ok(last > 99);
  const lastPath = `/category/${maxCategory[0].slug}?page=${last}`;
  const lastResponse = await get(lastPath); assert.equal(lastResponse.status, 200, lastPath);
  honest(lastResponse.body, lastPath);
  assert.match(lastResponse.body, /href="\/product\//);
  assert.ok(lastResponse.body.includes(`?page=${last}`));
  assert.equal((await get(`/category/${maxCategory[0].slug}?page=999999`)).status, 404);
  report.categoryLastPage = lastPath;
  const index = await get('/sitemap.xml'); assert.equal(index.status, 200);
  const sitemaps = [...index.body.matchAll(/<loc>([^<]+)<\/loc>/g)].map(m => new URL(m[1]).pathname);
  const dates = new Set(), seen = new Set();
  for (const path of sitemaps.filter(p => /products-\d+\.xml/.test(p))) {
    const r = await get(path); assert.equal(r.status, 200, path);
    assert.ok(Buffer.byteLength(r.body, 'utf8') <= 50 * 1024 * 1024);
    const urls = [...r.body.matchAll(/<loc>([^<]+)<\/loc>/g)].map(m => m[1].replaceAll('&amp;', '&'));
    assert.ok(urls.length <= 50000);
    for (const url of urls) {
      assert.ok(!seen.has(url), `Duplicate sitemap URL: ${url}`); seen.add(url);
      assert.ok(!old.has(new URL(url).pathname), `Redirect URL in sitemap: ${url}`);
    }
    for (const match of r.body.matchAll(/<lastmod>([^<]+)<\/lastmod>/g)) {
      assert.ok(!Number.isNaN(Date.parse(match[1])));
      assert.ok(Date.parse(match[1]) <= Date.now() + 60000, `Future sitemap lastmod: ${match[1]}`);
      dates.add(match[1]);
    }
    report.sitemapProducts += urls.length; report.sitemapShards++;
  }
  const expected = await db.product.count({ where: { catalogState: 'active', duplicateOfId: null, indexable: true, OR: [{ indexOverride: null }, { indexOverride: true }] } });
  assert.equal(report.sitemapProducts, expected); assert.ok(dates.size > 1);
  report.distinctLastmod = dates.size;
  report.allPassed = true;
  await writeFile(`${out}/http-verification.json`, JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
} finally { await db.$disconnect(); }
