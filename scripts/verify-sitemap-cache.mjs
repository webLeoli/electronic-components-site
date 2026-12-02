import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { packSitemapEntries } from '../src/lib/sitemap-cache.js';

const args = process.argv.slice(2);
const out = args.includes('--out') ? args[args.indexOf('--out') + 1] : 'output/catalog-clean/20261018';
const previous = JSON.parse(await readFile(`${out}/http-verification.json`, 'utf8'));
assert.equal(previous.allPassed, true);
const decode = s => s.replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&quot;', '"').replaceAll('&apos;', "'").replaceAll('&amp;', '&');
const fetchXml = async path => {
  const start = performance.now();
  const r = await fetch(`http://127.0.0.1:3014${path}`, { signal: AbortSignal.timeout(90000) });
  assert.equal(r.status, 200, path);
  return { body: await r.text(), ms: Math.round(performance.now() - start) };
};
const seen = new Set(), dates = new Set(), shards = [];
for (let i = 1; i <= previous.sitemapShards; i++) {
  const path = `/sitemaps/products-${i}.xml`;
  const first = await fetchXml(path);
  const entries = [...first.body.matchAll(/<url>\s*<loc>(.*?)<\/loc>\s*<lastmod>(.*?)<\/lastmod>\s*<changefreq>(.*?)<\/changefreq>\s*<priority>(.*?)<\/priority>\s*<\/url>/g)].map(m => ({ url: decode(m[1]), lastModified: m[2], changeFrequency: m[3], priority: Number(m[4]) }));
  assert.ok(entries.length > 0 && entries.length <= 50000);
  assert.ok(Buffer.byteLength(first.body) <= 50 * 1024 * 1024);
  const payloadBytes = Buffer.byteLength(JSON.stringify(packSitemapEntries(entries)));
  assert.ok(payloadBytes < 2 * 1024 * 1024, `${path} exceeds the Data Cache limit`);
  for (const e of entries) {
    assert.ok(!seen.has(e.url)); seen.add(e.url); dates.add(e.lastModified);
    assert.ok(Date.parse(e.lastModified) <= Date.now() + 60000);
  }
  const second = await fetchXml(path);
  assert.equal(second.body, first.body, 'Cached XML must preserve every byte');
  shards.push({ path, urls: entries.length, cachePayloadBytes: payloadBytes, firstMs: first.ms, repeatMs: second.ms, xmlSha256: createHash('sha256').update(first.body).digest('hex') });
}
assert.equal(seen.size, previous.sitemapProducts);
assert.equal(dates.size, previous.distinctLastmod);
const report = { allPassed: true, sitemapProducts: seen.size, sitemapShards: shards.length, maxCachePayloadBytes: Math.max(...shards.map(s => s.cachePayloadBytes)), shards };
await writeFile(`${out}/sitemap-cache-verification.json`, JSON.stringify(report, null, 2));
console.log(JSON.stringify({ ...report, shards: undefined }));
