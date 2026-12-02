import { createReadStream } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { createInterface } from 'node:readline';
import { createHash } from 'node:crypto';
import { catalogDb } from './catalog-db.mjs';

const args = process.argv.slice(2);
if (!args.includes('--apply')) throw new Error('--apply is required for local content import');
const root = 'output/catalog-clean/pilot';
const report = JSON.parse(await readFile(`${root}/gate-report.json`, 'utf8'));
if (!report.seriesPassed) throw new Error('Series content gate failed');
if (report.seriesDigest !== createHash('sha256').update(await readFile('src/data/stratix-v-series.json')).digest('hex')) throw new Error('Series changed after validation');
const hash = createHash('sha256');
for await (const chunk of createReadStream(`${root}/content.jsonl`)) hash.update(chunk);
if (hash.digest('hex') !== report.contentDigest) throw new Error('Content changed after validation');
const rows = [];
const reader = createInterface({ input: createReadStream(`${root}/content.jsonl`), crlfDelay: Infinity });
for await (const line of reader) rows.push(JSON.parse(line));
if (rows.length !== report.generated) throw new Error('Content count gate failed');
for (const row of rows) {
  if (row.content.state === 'approved' && row.content.findings.some(([sev]) => ['FAIL', 'WARN'].includes(sev))) throw new Error('Unsafe content approval');
}
const batchId = 'stratix_v_content_20261014';
const db = catalogDb(args);
try {
  const prior = await db.catalogBatch.findUnique({ where: { id: batchId } });
  if (prior && prior.digest !== report.contentDigest) throw new Error('Content batch digest changed');
  if (prior?.appliedAt && !prior.rolledBackAt) {
    console.log(JSON.stringify({ batchId, alreadyApplied: true, changed: 0 }));
  } else {
    const changed = await db.$transaction(async (tx) => {
      await tx.$executeRawUnsafe('SELECT pg_advisory_xact_lock(20261014)');
      await tx.$executeRawUnsafe("SET LOCAL TIME ZONE 'UTC'");
      await tx.$executeRawUnsafe('LOCK TABLE "Product" IN SHARE ROW EXCLUSIVE MODE');
      await tx.$executeRawUnsafe('CREATE TEMP TABLE pilot_plan ("partNumber" text PRIMARY KEY, url text, content jsonb) ON COMMIT DROP');
      await tx.$executeRawUnsafe(`INSERT INTO pilot_plan SELECT r."partNumber", r.url, r.content
        FROM jsonb_to_recordset($1::jsonb) r("partNumber" text, url text, content jsonb)`, JSON.stringify(rows));
      const matched = await tx.$queryRawUnsafe(`SELECT COUNT(*)::int AS count FROM pilot_plan c JOIN "Product" p ON p."partNumber"=c."partNumber" AND p.manufacturer='Altera' WHERE p."catalogState" = 'active' AND p."pnSyntax" = 'valid'`);
      if (matched[0].count !== rows.length) throw new Error('Pilot URL/device count mismatch');
      await tx.$executeRawUnsafe(`INSERT INTO "CatalogChangeLog" ("batchId", "productId", url, "oldData", "newData")
        SELECT $1, p.id, c.url,
          jsonb_build_object('catalogContent', p."catalogContent", 'contentUpdatedAt', p."contentUpdatedAt", 'updatedAt', p."updatedAt"),
          jsonb_build_object('catalogContent', c.content, 'contentUpdatedAt', CASE WHEN c.content->>'state' = 'approved' THEN CURRENT_TIMESTAMP::timestamp(3) ELSE p."contentUpdatedAt" END, 'updatedAt', CURRENT_TIMESTAMP::timestamp(3))
        FROM pilot_plan c JOIN "Product" p ON p."partNumber"=c."partNumber" AND p.manufacturer='Altera' WHERE p."catalogContent" IS DISTINCT FROM c.content`, batchId);
      const changed = await tx.$executeRawUnsafe(`UPDATE "Product" p SET "catalogContent" = c.content,
        "contentUpdatedAt" = CASE WHEN c.content->>'state' = 'approved' THEN CURRENT_TIMESTAMP ELSE p."contentUpdatedAt" END, "updatedAt" = CURRENT_TIMESTAMP
        FROM pilot_plan c WHERE p."partNumber" = c."partNumber" AND p.manufacturer='Altera' AND p."catalogContent" IS DISTINCT FROM c.content`);
      await tx.catalogBatch.upsert({ where: { id: batchId }, create: { id: batchId, digest: report.contentDigest, manifest: report, appliedAt: new Date() }, update: { appliedAt: new Date(), rolledBackAt: null } });
      return changed;
    }, { timeout: 180000 });
    console.log(JSON.stringify({ batchId, changed, states: report.states }));
  }
} finally { await db.$disconnect(); }
