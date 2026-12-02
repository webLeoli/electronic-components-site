import assert from 'node:assert/strict';

export function honestHtml(body, path = '') {
  // Next emits this digest for an intentional client-rendered Suspense child.
  // Numeric/other digests still indicate failed server rendering.
  const digest = [...body.matchAll(/data-dgst="([^"]+)"/g)].map(m => m[1]).find(d => d !== 'BAILOUT_TO_CLIENT_SIDE_RENDERING');
  assert.equal(digest, undefined, `${path}: Page must render without server errors`);
  assert.equal(/An error occurred in the Server Components render|Application error: a server-side exception/i.test(body), false, `${path}: Server error text`);
  const claim = body.match(/currently in active production|inventoryLevel|schema\.org\/InStock|\d[\d,]*\s+(?:units|pcs)\s+(?:in stock|In Stock)|Unit Price From|Reference unit price/i);
  assert.equal(claim?.[0], undefined, `${path}: Unverified stock, pricing or production claim`);
}
