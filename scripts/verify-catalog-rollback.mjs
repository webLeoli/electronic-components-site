import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { writeFile } from 'node:fs/promises';
import { catalogDb } from './catalog-db.mjs';

const db = catalogDb();
const envFile = process.argv[process.argv.indexOf('--env') + 1];
if (!process.argv.includes('--env')) throw new Error('Explicit sandbox environment required');
const batchId = `rollback_smoke_${Date.now()}`;
const fields = { id: true, productType: true, lifecycleBasis: true, engineeringSample: true, contentUpdatedAt: true, updatedAt: true };
const reviewBefore = await db.catalogReview.findFirst({ where: { decision: null }, orderBy: { url: 'asc' } });
assert.ok(reviewBefore);
const newReviewUrl = `https://fpgacenter.com/product/rollback-fixture/${batchId}`;
const touched = [reviewBefore.url, newReviewUrl];
try {
  const before = await db.product.findMany({ where: { catalogState: 'active', duplicateOfId: null }, select: fields, take: 3, orderBy: { id: 'asc' } });
  assert.equal(before.length, 3);
  await db.$transaction(async tx => {
    await tx.catalogBatch.create({ data: { id: batchId, digest: 'local-rollback-fixture', manifest: { fixture: true }, appliedAt: new Date() } });
    await tx.catalogReview.update({ where: { url: reviewBefore.url }, data: { batchId, payload: { fixture: true } } });
    await tx.catalogReview.create({ data: { url: newReviewUrl, batchId, payload: { fixture: true } } });
    const [queue] = await tx.$queryRawUnsafe(`SELECT md5(jsonb_agg(to_jsonb(q) ORDER BY url)::text) AS hash FROM "CatalogReview" q WHERE url=ANY($1::text[])`, touched);
    await tx.catalogBatch.update({ where: { id: batchId }, data: { manifest: { fixture: true, reviewQueueBefore: [JSON.parse(JSON.stringify(reviewBefore))], reviewTouched: touched, reviewQueueAfterHash: queue.hash } } });
    for (const row of before) {
      const after = await tx.product.update({ where: { id: row.id }, data: { productType: 'Rollback verification fixture', lifecycleBasis: null, engineeringSample: !row.engineeringSample, contentUpdatedAt: new Date() }, select: fields });
      const { id, ...oldData } = row;
      const { id: newId, ...newData } = after;
      assert.equal(newId, id);
      await tx.catalogChangeLog.create({ data: { batchId, productId: id, url: `local-rollback-fixture:${id}`, oldData: JSON.parse(JSON.stringify(oldData)), newData: JSON.parse(JSON.stringify(newData)) } });
    }
    await tx.$executeRawUnsafe(`UPDATE "CatalogChangeLog" SET
      "oldData" = "oldData" || jsonb_build_object('contentUpdatedAt', ("oldData"->>'contentUpdatedAt')::timestamp(3), 'updatedAt', ("oldData"->>'updatedAt')::timestamp(3)),
      "newData" = "newData" || jsonb_build_object('contentUpdatedAt', ("newData"->>'contentUpdatedAt')::timestamp(3), 'updatedAt', ("newData"->>'updatedAt')::timestamp(3))
      WHERE "batchId"=$1`, batchId);
  });
  // A later human review decision must survive rollback attempts too.
  await db.catalogReview.update({ where: { url: newReviewUrl }, data: { decision: 'fixture-human-decision' } });
  const queueBlocked = spawnSync(process.execPath, ['scripts/rollback-catalog-clean.mjs', '--env', envFile, '--batch', batchId, '--apply'], { encoding: 'utf8', windowsHide: true });
  assert.notEqual(queueBlocked.status, 0);
  assert.match(queueBlocked.stderr, /Review queue edited/);
  await db.catalogReview.update({ where: { url: newReviewUrl }, data: { decision: null } });
  // A real later product edit must block rollback instead of overwriting it.
  const first = before[0];
  const expectedFixture = await db.product.findUnique({ where: { id: first.id }, select: fields });
  await db.product.update({ where: { id: first.id }, data: { productType: 'Later edit must survive' } });
  const blocked = spawnSync(process.execPath, ['scripts/rollback-catalog-clean.mjs', '--env', envFile, '--batch', batchId, '--apply'], { encoding: 'utf8', windowsHide: true });
  assert.notEqual(blocked.status, 0);
  assert.match(blocked.stderr, /Refusing to overwrite/);
  // Restore the test's later edit to the exact logged state, then roll back.
  await db.product.update({ where: { id: first.id }, data: { productType: expectedFixture.productType, updatedAt: expectedFixture.updatedAt } });
  const restored = spawnSync(process.execPath, ['scripts/rollback-catalog-clean.mjs', '--env', envFile, '--batch', batchId, '--apply'], { encoding: 'utf8', windowsHide: true });
  assert.equal(restored.status, 0, restored.stderr.slice(-1500));
  const after = await db.product.findMany({ where: { id: { in: before.map(r => r.id) } }, select: fields, orderBy: { id: 'asc' } });
  assert.deepEqual(after, before);
  assert.equal(await db.catalogChangeLog.count({ where: { batchId } }), 0);
  assert.deepEqual(await db.catalogReview.findUnique({ where: { url: reviewBefore.url } }), reviewBefore);
  assert.equal(await db.catalogReview.findUnique({ where: { url: newReviewUrl } }), null);
  const report = { allPassed: true, restoredRecords: before.length, laterEditProtected: true, reviewDecisionProtected: true, reviewQueueRestored: true, nullableValuesAndDatesRestored: true };
  const outIndex = process.argv.indexOf('--out');
  const out = outIndex < 0 ? 'output/catalog-clean' : process.argv[outIndex + 1];
  await writeFile(`${out}/rollback-verification.json`, JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report));
} finally { await db.$disconnect(); }
