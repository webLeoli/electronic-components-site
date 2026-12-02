import { gzipSync, gunzipSync } from 'node:zlib';

// A 50,000-URL shard exceeds Next's 2 MB Data Cache item limit as JSON.
// Store compressed text in that cache; the public XML remains unchanged.
export function packSitemapEntries(entries) {
  return gzipSync(JSON.stringify(entries)).toString('base64');
}

export function unpackSitemapEntries(payload) {
  return JSON.parse(gunzipSync(Buffer.from(payload, 'base64')).toString('utf8'));
}
