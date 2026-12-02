import assert from 'node:assert/strict';
import test from 'node:test';
import { linkNewerArticles, linkContextualResources } from '../src/lib/blog-discovery.js';

const site = 'https://fpgacenter.com';
const post = { id: 1, slug: 'speed-guide', title: 'Cyclone IV timing', tags: 'FPGA, Cyclone IV', publishedAt: '2026-04-01' };
const newer = { id: 2, slug: 'timing-comparison', title: 'C7 & C8 timing', tags: 'Cyclone IV', publishedAt: '2026-05-01' };
const html = '<p>Compare <strong>Cyclone IV</strong> devices.</p><h2>Examples</h2>';

test('a relevant later article gains a crawlable link near the matching paragraph', () => {
  const result = linkNewerArticles(html, post, [newer], site);
  assert.match(result, /<\/strong> devices\.<\/p><p class="blog-inline-reading">/);
  assert.match(result, /href="\/blog\/timing-comparison">C7 &amp; C8 timing<\/a>/);
  assert.ok(result.endsWith('<h2>Examples</h2>'));
  assert.equal(linkNewerArticles(result, post, [newer], site), result);
});

test('recognizes an explicit part or phrase in legacy untagged body copy', () => {
  const legacy = { ...post, title: 'Old board maintenance', tags: null, createdAt: post.publishedAt, publishedAt: null };
  assert.match(linkNewerArticles(html, legacy, [newer], site), /\/blog\/timing-comparison/);
});

test('generic topic, old, self, and existing author links are left alone', () => {
  const generic = { ...newer, title: 'FPGA sourcing guide', tags: 'FPGA, legacy sourcing' };
  assert.equal(linkNewerArticles(html, post, [generic, post, { ...newer, publishedAt: '2025-01-01' }], site), html);
  const authored = html + '<p><a href="https://www.fpgacenter.com/blog/timing-comparison/#table">Comparison</a></p>';
  assert.equal(linkNewerArticles(authored, post, [newer], site), authored);
});

test('caps automatic links at two and gives even a same-day new publication an entry', () => {
  const candidates = [2, 3, 4].map(id => ({ ...newer, id, slug: 'post-' + id, publishedAt: post.publishedAt }));
  const result = linkNewerArticles(html, post, candidates, site);
  assert.equal((result.match(/href=/g) || []).length, 2);
  assert.match(result, /href="\/blog\/post-4"/);
});

test('broad procurement tags and incidental example parts do not connect different device families', () => {
  const fifo = { ...post, title: 'FIFO memory sourcing', tags: 'FIFO, memory, obsolescence', relatedProducts: 'MAX487ECSA+T' };
  const rs485 = { ...newer, title: 'RS-485 transceiver sourcing', tags: 'RS-485, transceiver, obsolescence', relatedProducts: 'MAX487ECSA+T' };
  const body = '<p>FIFO depth affects buffering. Compare the part numbers before a last-time buy.</p>';
  assert.equal(linkNewerArticles(body, fifo, [rs485], site), body);
  const decoder = { ...newer, title: 'Altera part numbers', tags: 'Altera, FPGA, part numbers, MAX II' };
  assert.equal(linkNewerArticles(body, fifo, [decoder], site), body);
});

test('a newer guide comparing EEPROM endurance is relevant to an older flash and EEPROM guide', () => {
  const flash = { ...post, title: 'Flash and EEPROM sourcing', tags: 'flash, EEPROM, memory, endurance' };
  const fram = { ...newer, slug: 'fram-mram-sourcing', title: 'FRAM and MRAM when EEPROM endurance runs out', tags: 'FRAM, MRAM, endurance' };
  const body = '<p>EEPROM endurance limits the number of writes.</p>';
  assert.match(linkNewerArticles(body, flash, [fram], site), /class="blog-inline-reading".*\/blog\/fram-mram-sourcing/);
});

test('contextual resource linker connects isolated guides to core hubs and matrices idempotently', () => {
  const spartanPost = {
    slug: 'sourcing-xilinx-spartan-6-guide',
    title: 'Xilinx Spartan-6 Sourcing & Migration Guide',
    tags: 'Spartan-6, Xilinx, legacy',
  };
  const body = '<p>Intro paragraph.</p><p>Second paragraph covering XC6SLX9 packages.</p><p>Third paragraph.</p>';
  const linked = linkContextualResources(body, spartanPost, site);
  assert.match(linked, /href="\/fpga-sourcing\/xilinx-spartan-6"/);
  assert.match(linked, /href="\/fpga\/xc6slx9"/);
  assert.equal(linkContextualResources(linked, spartanPost, site), linked);
});
