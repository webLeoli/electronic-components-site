import assert from 'node:assert/strict';
import { PrismaClient } from '@prisma/client';
import { readFile, writeFile } from 'node:fs/promises';
import { createReadStream } from 'node:fs';
import { createInterface } from 'node:readline';
import { catalogDb } from './catalog-db.mjs';
import { lifecyclePresentation } from '../src/lib/catalog-policy.js';

const db = catalogDb();
const args = process.argv.slice(2);
const option = (name, fallback) => args.includes(name) ? args[args.indexOf(name) + 1] : fallback;
const backupUrl = new URL(process.env.DATABASE_URL); backupUrl.pathname = `/${option('--backup', 'fpgacenter_pre_catalog_20261014')}`;
const backup = new PrismaClient({ datasources: { db: { url: backupUrl.toString() } } });
const prepared = option('--prepared', 'output/catalog-clean/prepared');
const inventory = option('--inventory', 'output/catalog-clean');
const out = option('--out', 'output/catalog-clean');
const manifest = JSON.parse(await readFile(`${prepared}/manifest.json`, 'utf8'));
const batchId = manifest.batchId;
const scalar = (sql, ...values) => db.$queryRawUnsafe(sql, ...values).then(r => r[0].count);
try {
  const counts = await db.$queryRawUnsafe('SELECT kind, COUNT(*)::int AS count FROM "CatalogStaging" WHERE "batchId"=$1 GROUP BY kind', batchId);
  assert.deepEqual(Object.fromEntries(counts.map(r => [r.kind, r.count])), manifest.counts);
  const redirectRows = await db.catalogRedirect.findMany();
  assert.equal(redirectRows.length, manifest.redirects);
  const sources = new Set(redirectRows.map(r => r.oldPath));
  assert.ok(redirectRows.every(r => r.code === 301 && r.oldPath !== r.newPath && !sources.has(r.newPath)));
  const redirectPlan = JSON.parse(await readFile(`${prepared}/redirects.json`, 'utf8'));
  for (const row of redirectPlan.filter(r => r.type.startsWith('duplicate'))) {
    const segments = new URL(row.targetUrl).pathname.split('/');
    const maker = await db.manufacturer.findUnique({ where: { slug: segments[2] } });
    const target = await db.product.findUnique({ where: { manufacturer_partNumber: { manufacturer: maker.name, partNumber: decodeURIComponent(segments.slice(3).join('/')) } }, select: { id: true } });
    const binding = await db.catalogProductUrl.findUnique({ where: { url: row.sourceUrl } });
    const source = await db.product.findUnique({ where: { id: binding.productId }, select: { duplicateOfId: true } });
    assert.equal(source.duplicateOfId, target.id);
    assert.notEqual(binding.productId, target.id);
  }
  assert.equal(await scalar('SELECT COUNT(*)::int AS count FROM "Product" WHERE id="duplicateOfId"'), 0);
  const stratix = await scalar(`SELECT COUNT(*)::int AS count FROM "CatalogStaging" s JOIN "Product" p ON p."partNumber" = s.payload->>'part_number_clean' AND p.manufacturer='Altera'
    WHERE s."batchId"=$1 AND s.kind='stratix_v_lifecycle_patch' AND p.status='obsolete' AND p."lifecycleConfidence"='high'`, batchId);
  assert.equal(stratix, 3515);
  const wrongActive = await scalar(`SELECT COUNT(*)::int AS count FROM "CatalogStaging" s JOIN "Manufacturer" m ON m.slug=s.payload->>'manufacturer_clean' JOIN "Product" p ON p."partNumber" = s.payload->>'part_number_clean' AND p.manufacturer=m.name
    WHERE s."batchId"=$1 AND s.kind='parts_clean' AND s.payload->>'reason_codes' LIKE '%LC_SITE_ACTIVE_BUT_OBSOLETE%' AND p.status='active'`, batchId);
  const activeReviewRows = await db.$queryRawUnsafe(`SELECT p.* FROM "CatalogStaging" s JOIN "Manufacturer" m ON m.slug=s.payload->>'manufacturer_clean' JOIN "Product" p ON p."partNumber" = s.payload->>'part_number_clean' AND p.manufacturer=m.name
    WHERE s."batchId"=$1 AND s.kind='parts_clean' AND s.payload->>'reason_codes' LIKE '%LC_SITE_ACTIVE_BUT_OBSOLETE%' AND p.status='active'`, batchId);
  const wrongActiveDisplay = activeReviewRows.filter(p => lifecyclePresentation(p).status === 'active').length;
  assert.equal(wrongActiveDisplay, 0);
  const reviewCount = await db.catalogReview.count({ where: { batchId, decision: null } });
  assert.equal(reviewCount, manifest.counts.review_list + (manifest.heldRedirects || []).length);
  const reviewedAutomatically = await scalar(`SELECT COUNT(*)::int AS count FROM "CatalogChangeLog" l JOIN "CatalogReview" q USING (url) WHERE l."batchId"=$1 AND q."batchId"=$1`, batchId);
  assert.equal(reviewedAutomatically, 0);
  const reviews = await db.catalogReview.findMany({ where: { batchId }, select: { url: true, payload: true } });
  const reviewUrls = new Set(reviews.map(r => r.url));
  const matchedReviewUrls = new Set();
  const reviewIds = [];
  for await (const line of createInterface({ input: createReadStream(`${inventory}/inventory.jsonl`), crlfDelay: Infinity })) {
    const row = JSON.parse(line);
    if (reviewUrls.has(row.url)) { reviewIds.push(row.id); matchedReviewUrls.add(row.url); }
  }
  const movedReviewUrls = reviews.filter(r => !matchedReviewUrls.has(r.url));
  for (const review of movedReviewUrls) {
    // Malformed handoff URLs containing HTML apostrophe entities stay in the
    // queue. Locate the physical row only to prove it was not modified.
    const pn = review.payload.part_number_orig.replaceAll('&#x27;', "'");
    const maker = await backup.manufacturer.findUnique({ where: { slug: review.payload.manufacturer_orig }, select: { name: true } });
    let existing = maker ? await backup.product.findMany({ where: { partNumber: pn, manufacturer: maker.name }, select: { id: true } }) : [];
    if (!existing.length) existing = await backup.product.findMany({ where: { partNumber: pn }, select: { id: true } });
    assert.equal(existing.length, 1);
    reviewIds.push(existing[0].id);
  }
  assert.equal(reviewIds.length, reviewCount);
  const legacyColumns = { id: true, partNumber: true, manufacturer: true, description: true, categoryId: true, datasheet: true, packageType: true, mountType: true, status: true, minPrice: true, stock: true, moq: true, leadTime: true, specs: true, indexable: true, duplicateOfId: true, updatedAt: true, contentUpdatedAt: true };
  for (let offset = 0; offset < reviewIds.length; offset += 500) {
    const ids = reviewIds.slice(offset, offset + 500);
    const where = { id: { in: ids } };
    const rowHash = `SELECT id, md5(to_jsonb(p)::text) AS hash FROM "Product" p WHERE id=ANY($1::int[]) ORDER BY id`;
    const [before, after] = args.includes('--backup')
      ? await Promise.all([backup.$queryRawUnsafe(rowHash, ids), db.$queryRawUnsafe(rowHash, ids)])
      : await Promise.all([backup.product.findMany({ where, select: legacyColumns, orderBy: { id: 'asc' } }), db.product.findMany({ where, select: legacyColumns, orderBy: { id: 'asc' } })]);
    assert.deepEqual(after, before);
  }
  const es = await scalar(`SELECT COUNT(*)::int AS count FROM "CatalogStaging" s JOIN "Manufacturer" m ON m.slug=s.payload->>'manufacturer_clean' JOIN "Product" p ON p."partNumber"=s.payload->>'part_number_clean' AND p.manufacturer=m.name
    WHERE s."batchId"=$1 AND s.kind='es_parts' AND s.payload->>'action' <> 'review' AND p."engineeringSample"=true`, batchId);
  const pendingEs = await scalar(`SELECT COUNT(*)::int AS count FROM "CatalogStaging" WHERE "batchId"=$1 AND kind='es_parts' AND payload->>'action'='review'`, batchId);
  assert.equal(es, manifest.counts.es_parts - pendingEs);
  const nonchips = await scalar(`SELECT COUNT(*)::int AS count FROM "CatalogStaging" s JOIN "Manufacturer" m ON m.slug=s.payload->>'manufacturer_clean' JOIN "Product" p ON p."partNumber"=s.payload->>'part_number_clean' AND p.manufacturer=m.name
    JOIN "Category" c ON c.id=p."categoryId" WHERE s."batchId"=$1 AND s.kind='changes_category' AND s.payload->>'action'='fix' AND c.slug='boards-modules-accessories'`, batchId);
  const expectedNonchips = await scalar(`SELECT COUNT(*)::int AS count FROM "CatalogStaging" WHERE "batchId"=$1 AND kind='changes_category' AND payload->>'action'='fix'`, batchId);
  assert.equal(nonchips, expectedNonchips);
  const uncovered = await db.$queryRawUnsafe(`SELECT l.* FROM "CatalogChangeLog" l WHERE l."batchId"=$1 AND NOT EXISTS
    (SELECT 1 FROM "CatalogStaging" s WHERE s."batchId"=$1 AND s.kind='parts_clean' AND s.url=l.url)`, batchId);
  for (const row of uncovered) {
    assert.ok(redirectRows.some(r => r.newPath === new URL(row.url).pathname));
    assert.ok(Object.keys(row.newData).every(k => ['duplicateOfId', 'catalogState', 'contentUpdatedAt', 'updatedAt'].includes(k)));
    assert.equal(row.newData.duplicateOfId, null);
  }
  const changed = await db.catalogChangeLog.count({ where: { batchId } });
  assert.equal(await scalar(`SELECT COUNT(*)::int AS count FROM "CatalogChangeLog" WHERE "batchId"=$1 AND ("oldData" - 'updatedAt' - 'contentUpdatedAt') = ("newData" - 'updatedAt' - 'contentUpdatedAt')`, batchId), 0, 'Unchanged records must not receive new timestamps');
  const contentHashes = `SELECT id, md5("catalogContent"::text) AS hash FROM "Product" WHERE "catalogContent" IS NOT NULL ORDER BY id`;
  if (args.includes('--backup')) assert.deepEqual(await db.$queryRawUnsafe(contentHashes), await backup.$queryRawUnsafe(contentHashes), 'Unchanged pilot content must retain the prior gate results');
  const queueSuperseded = await db.catalogReview.count({ where: { decision: 'superseded' } });
  const indexable = await db.product.count({ where: { catalogState: 'active', duplicateOfId: null, indexable: true, OR: [{ indexOverride: null }, { indexOverride: true }] } });
  const report = { allPassed: true, totalProducts: await db.product.count(), changed, joinRate: manifest.joinRate, staging: manifest.counts, redirects: redirectRows.length, stratixObsolete: stratix,
    wrongActiveDisplay, activeReviewRowsInDatabase: wrongActive, reviewUntouched: reviewCount, reviewUrlMovedBeforeBatch: movedReviewUrls.length, engineeringSamplesLabelled: es, engineeringSamplesPendingReview: pendingEs, nonchipCategoryApplied: nonchips, indexableCanonicalProducts: indexable, existingRenameTargetsPromoted: uncovered.length, queueSuperseded };
  await writeFile(`${out}/database-verification.json`, JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
} finally { await db.$disconnect(); await backup.$disconnect(); }
