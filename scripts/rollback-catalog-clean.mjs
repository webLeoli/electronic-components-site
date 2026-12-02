import { writeFile, rename } from 'node:fs/promises';
import { catalogDb } from './catalog-db.mjs';
import { exportCatalogDisplay } from './catalog-display-export.mjs';

const args = process.argv.slice(2);
if (!args.includes('--apply')) throw new Error('Use --apply with an explicit local environment');
const batchId = args[args.indexOf('--batch') + 1];
if (!args.includes('--batch') || !batchId) throw new Error('--batch is required');
const db = catalogDb(args);
try {
  const count = await db.$transaction(async (tx) => {
    await tx.$executeRawUnsafe('SELECT pg_advisory_xact_lock(20261014)');
    await tx.$executeRawUnsafe('LOCK TABLE "Product" IN SHARE ROW EXCLUSIVE MODE');
    const batch = await tx.catalogBatch.findUnique({ where: { id: batchId } });
    if (!batch?.appliedAt || batch.rolledBackAt) return 0;
    const queueState = batch.manifest;
    if (queueState.reviewQueueAfterHash) {
      const [queue] = await tx.$queryRawUnsafe(`SELECT md5(COALESCE(jsonb_agg(to_jsonb(q) ORDER BY url), '[]'::jsonb)::text) AS hash FROM "CatalogReview" q WHERE url=ANY($1::text[])`, queueState.reviewTouched);
      if (queue.hash !== queueState.reviewQueueAfterHash) throw new Error('Review queue edited since this batch; refusing to overwrite decisions.');
    }
    const stale = await tx.$queryRawUnsafe(`SELECT COUNT(*)::int AS count FROM "CatalogChangeLog" l JOIN "Product" p ON p.id = l."productId"
      WHERE l."batchId" = $1 AND EXISTS (SELECT 1 FROM jsonb_each(l."newData") e WHERE to_jsonb(p)->e.key IS DISTINCT FROM e.value)`, batchId);
    if (stale[0].count) throw new Error(`Refusing to overwrite ${stale[0].count} records edited since this batch. Roll back newer batches first.`);
    const fields = await tx.$queryRawUnsafe(`SELECT DISTINCT jsonb_object_keys("oldData") AS field FROM "CatalogChangeLog" WHERE "batchId" = $1`, batchId);
    const assignments = fields.map(({ field: k }) => {
      if (!/^[a-zA-Z]+$/.test(k)) throw new Error('Unexpected logged field');
      return `"${k}" = CASE WHEN l."oldData" ? '${k}' THEN old."${k}" ELSE p."${k}" END`;
    }).join(', ');
    const changed = assignments ? await tx.$executeRawUnsafe(`UPDATE "Product" p SET ${assignments}
      FROM "CatalogChangeLog" l, LATERAL jsonb_populate_record(NULL::"Product", l."oldData") old
      WHERE l."batchId" = $1 AND p.id = l."productId"`, batchId) : 0;
    await tx.catalogRedirect.deleteMany({ where: { source: batchId } });
    await tx.catalogProductUrl.deleteMany({ where: { source: batchId } });
    await tx.catalogChangeLog.deleteMany({ where: { batchId } });
    if (queueState.reviewQueueAfterHash) {
      await tx.catalogReview.deleteMany({ where: { url: { in: queueState.reviewTouched } } });
      if (queueState.reviewQueueBefore.length) await tx.$executeRawUnsafe(`INSERT INTO "CatalogReview" SELECT * FROM jsonb_populate_recordset(NULL::"CatalogReview", $1::jsonb)`, JSON.stringify(queueState.reviewQueueBefore));
    }
    await tx.catalogBatch.update({ where: { id: batchId }, data: { rolledBackAt: new Date() } });
    return changed;
  }, { timeout: 1200000 });
  const map = Object.fromEntries((await db.catalogRedirect.findMany({ orderBy: { oldPath: 'asc' } })).map(r => [r.oldPath, r.newPath]));
  await writeFile('src/data/catalog-redirects.json.tmp', JSON.stringify(map, null, 2) + '\n');
  await rename('src/data/catalog-redirects.json.tmp', 'src/data/catalog-redirects.json');
  await exportCatalogDisplay(db);
  console.log(JSON.stringify({ batchId, rolledBack: count }));
} finally { await db.$disconnect(); }
