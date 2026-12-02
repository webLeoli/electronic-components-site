import test from 'node:test';
import assert from 'node:assert/strict';
import { honestHtml } from './catalog-http-checks.mjs';

test('intentional Next client rendering is accepted, failed server rendering is rejected', () => {
  const html = '<template data-dgst="BAILOUT_TO_CLIENT_SIDE_RENDERING"></template><h1>Catalogue</h1>';
  assert.doesNotThrow(() => honestHtml(html));
  assert.throws(() => honestHtml(html + '<template data-dgst="24871321"></template>'), /server errors/);
  assert.throws(() => honestHtml('Application error: a server-side exception'), /Server error text/);
});

test('a client-rendering marker does not exempt unverified inventory claims', () => {
  assert.throws(() => honestHtml('<template data-dgst="BAILOUT_TO_CLIENT_SIDE_RENDERING"></template>10,000 units in stock'), /Unverified/);
});
