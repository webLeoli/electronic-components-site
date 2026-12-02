import test from 'node:test';
import assert from 'node:assert/strict';
import { packSitemapEntries, unpackSitemapEntries } from '../src/lib/sitemap-cache.js';

test('50,000 sitemap entries fit the Data Cache without losing URLs or dates', () => {
  const entries = Array.from({ length: 50000 }, (_, i) => ({
    url: `https://fpgacenter.com/product/altera/FPGA-${i}%2B%26%2F`,
    lastModified: new Date(1700000000000 + i * 60000).toISOString(),
    changeFrequency: i % 2 ? 'monthly' : 'weekly', priority: i % 2 ? 0.6 : 0.8,
  }));
  assert.ok(Buffer.byteLength(JSON.stringify(entries)) > 2 * 1024 * 1024);
  const packed = packSitemapEntries(entries);
  assert.ok(Buffer.byteLength(JSON.stringify(packed)) < 2 * 1024 * 1024);
  assert.deepEqual(unpackSitemapEntries(packed), entries);
});
