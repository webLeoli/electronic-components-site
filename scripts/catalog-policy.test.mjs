import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeProductPath, safeDecode, lifecyclePresentation, rfqProduct, safeCatalogDescription } from '../src/lib/catalog-policy.js';
import { parseListingPage, buildPageList } from '../src/lib/pagination.js';

test('ordering codes preserve slash, plus, ampersand, spaces, Unicode and literal percent escapes', () => {
  const cases = [
    ['/product/altera/A/B', '/product/altera/A%2FB'],
    ['/product/ALTerA/A%2fb%2bc%26d%20e', '/product/altera/A%2Fb%2Bc%26d%20e'],
    ['/product/altera/A+B', '/product/altera/A%2BB'],
    ['/product/altera/A%252F', '/product/altera/A%252F'],
    ['/product/altera/A%20B', '/product/altera/A%20B'],
    ['/product/altera/器件', '/product/altera/%E5%99%A8%E4%BB%B6'],
  ];
  for (const [from, to] of cases) {
    assert.equal(normalizeProductPath(from), to);
    assert.equal(normalizeProductPath(to), to);
  }
  assert.equal(safeDecode('A%ZZ'), 'A%ZZ');
});

test('uncertain discontinued and mature families never claim Active', () => {
  assert.equal(lifecyclePresentation({ status: 'active', lifecycle: 'Obsolete/Discontinued (approx., family-level)', lifecycleConfidence: 'low' }).status, 'unknown');
  assert.equal(lifecyclePresentation({ status: 'active', lifecycle: 'Mature (in production, legacy node) (approx., family-level)', lifecycleConfidence: 'medium' }).status, 'mature');
  assert.equal(lifecyclePresentation({ status: 'active', lifecycle: 'Not assessed' }).text, '');
  assert.equal(lifecyclePresentation({ status: 'active', lifecycle: 'Not applicable (non-chip)' }).status, null);
});

test('PDN G replacements retain the distinction between owner policy and official discontinuance', () => {
  const p = lifecyclePresentation({ lifecycle: 'Obsolete/Discontinued', lifecycleConfidence: 'high', lifecycleBasis: 'G-suffix replacement named in PDN2007 for 5SGXMA3E3H29I3N; family treated as obsolete (owner policy)' });
  assert.equal(p.status, 'obsolete');
  assert.match(p.text, /catalogue policy/);
  assert.doesNotMatch(p.text, /discontinued per/);
});

test('supplier-feed quantities and prices are never treated as verified inventory', () => {
  const p = rfqProduct({ stock: 10000, minPrice: 99, leadTime: 'In Stock', partNumber: 'A' });
  assert.equal(p.stock, 0); assert.equal(p.minPrice, null); assert.equal(p.leadTime, null);
  const original = { description: 'Part A is currently in active production.', stock: 10000 };
  assert.equal(rfqProduct(original).description, null);
  assert.equal(original.description, 'Part A is currently in active production.');
  assert.equal(safeCatalogDescription('Industrial controller, 3.3 V.'), 'Industrial controller, 3.3 V.');
});

test('category pages beyond 99 are accepted, invalid forms rejected, and deep pages have direct navigation', () => {
  assert.equal(parseListingPage('5073'), 5073);
  for (const input of ['01', '0', '-1', '2foo', '1.5', ['2'], '9007199254740992']) assert.equal(parseListingPage(input), null);
  const first = buildPageList(1, 5073);
  assert.ok(first.includes(1001)); assert.ok(first.includes(5001));
  assert.ok(buildPageList(5001, 5073).includes(5071));
});
