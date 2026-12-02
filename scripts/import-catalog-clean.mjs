import { createReadStream } from 'node:fs';
import { readFile, writeFile, rename } from 'node:fs/promises';
import { createInterface } from 'node:readline';
import { createHash } from 'node:crypto';
import { resolve } from 'node:path';
import { catalogDb } from './catalog-db.mjs';
import { canonicalManufacturer, manufacturerSlug } from '../src/lib/manufacturer-canonical.js';
import { exportCatalogDisplay } from './catalog-display-export.mjs';

const args = process.argv.slice(2);
const dir = resolve(args[args.indexOf('--prepared') + 1] && args.includes('--prepared') ? args[args.indexOf('--prepared') + 1] : 'output/catalog-clean/prepared');
const apply = args.includes('--apply');
const manifest = JSON.parse(await readFile(`${dir}/manifest.json`, 'utf8'));
manifest.timestampTimezone = 'UTC';
const redirects = JSON.parse(await readFile(`${dir}/redirects.json`, 'utf8'));
if (manifest.joinRate < .99) throw new Error('URL join gate failed');
for (const [name, expected] of Object.entries(manifest.preparedFiles)) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(`${dir}/${name}`)) hash.update(chunk);
  if (hash.digest('hex') !== expected) throw new Error(`Prepared file altered: ${name}`);
}
async function* batches(file, size = 1000) {
  const lines = createInterface({ input: createReadStream(file), crlfDelay: Infinity });
  let batch = [];
  for await (const line of lines) {
    if (!line) continue;
    batch.push(JSON.parse(line));
    if (batch.length >= size) { yield batch; batch = []; }
  }
  if (batch.length) yield batch;
}

const db = catalogDb(args);
const batchId = manifest.batchId;
const fields = ['partNumber', 'manufacturer', 'categoryId', 'status', 'catalogState', 'productType', 'catalogFamily', 'lifecycle', 'lifecycleConfidence', 'lifecycleBasis', 'pdnReplacement', 'engineeringSample', 'pnSyntax', 'catalogContent', 'duplicateOfId', 'indexable', 'sitemapEligible', 'contentUpdatedAt', 'updatedAt'];
try {
  const prior = await db.catalogBatch.findUnique({ where: { id: batchId } });
  if (prior && prior.digest !== manifest.digest) throw new Error('Batch ID reused with different data; choose a new versioned batch ID.');
  if (prior?.appliedAt && !prior.rolledBackAt) {
    console.log(JSON.stringify({ batchId, alreadyApplied: true, changed: 0 }));
  } else if (!apply) {
    console.log(JSON.stringify({ dryRun: true, batchId, ...manifest }));
  } else {
    const existingCounts = prior ? await db.$queryRawUnsafe('SELECT kind, COUNT(*)::int AS count FROM "CatalogStaging" WHERE "batchId" = $1 GROUP BY kind', batchId) : [];
    const stagedReady = existingCounts.length === Object.keys(manifest.counts).length && existingCounts.every(r => manifest.counts[r.kind] === r.count);
    await db.catalogBatch.upsert({ where: { id: batchId }, create: { id: batchId, digest: manifest.digest, manifest }, update: { manifest } });
    let staged = 0;
    if (stagedReady) {
      staged = Object.values(manifest.counts).reduce((sum, n) => sum + n, 0);
      console.log(`Reused ${staged} validated staging rows`);
    }
    for await (const rows of batches(`${dir}/staging.jsonl`)) {
      if (stagedReady) break;
      await db.$executeRawUnsafe(`INSERT INTO "CatalogStaging" ("batchId", kind, url, payload)
        SELECT $1, r.kind, r.url, r.payload FROM jsonb_to_recordset($2::jsonb) AS r(kind text, url text, payload jsonb)
        ON CONFLICT ("batchId", kind, url) DO UPDATE SET payload = EXCLUDED.payload`, batchId, JSON.stringify(rows));
      staged += rows.length;
      if (staged % 100000 === 0) console.log(`Staged ${staged} rows`);
    }
    const stagedCounts = await db.$queryRawUnsafe('SELECT kind, COUNT(*)::int AS count FROM "CatalogStaging" WHERE "batchId" = $1 GROUP BY kind', batchId);
    if (stagedCounts.some(r => manifest.counts[r.kind] !== r.count) || stagedCounts.length !== Object.keys(manifest.counts).length) throw new Error('Staging count gate failed');
    const changed = await db.$transaction(async (tx) => {
      await tx.$executeRawUnsafe('SELECT pg_advisory_xact_lock(20261014)');
      await tx.$executeRawUnsafe("SET LOCAL TIME ZONE 'UTC'");
      await tx.$executeRawUnsafe('LOCK TABLE "Product" IN SHARE ROW EXCLUSIVE MODE');
      await tx.$executeRawUnsafe('CREATE TEMP TABLE catalog_plan (url text PRIMARY KEY, "productId" int UNIQUE, "expectedPartNumber" text, "expectedManufacturer" text, action text, fields jsonb) ON COMMIT DROP');
      for await (const rows of batches(`${dir}/plan.jsonl`)) {
        await tx.$executeRawUnsafe(`INSERT INTO catalog_plan SELECT r.url, r."productId", r."expectedPartNumber", r."expectedManufacturer", r.action, r.update
          FROM jsonb_to_recordset($1::jsonb) AS r(url text, "productId" int, "expectedPartNumber" text, "expectedManufacturer" text, action text, update jsonb)`, JSON.stringify(rows));
      }
      await tx.$executeRawUnsafe('ANALYZE catalog_plan');
      await tx.$executeRawUnsafe("SET LOCAL work_mem = '256MB'");
      await tx.$executeRawUnsafe("SET LOCAL maintenance_work_mem = '512MB'");
      const stale = await tx.$queryRawUnsafe(`SELECT COUNT(*)::int AS count FROM catalog_plan c LEFT JOIN "Product" p ON p.id = c."productId"
        WHERE p.id IS NULL OR p."partNumber" <> c."expectedPartNumber" OR p.manufacturer <> c."expectedManufacturer"`);
      if (stale[0].count) throw new Error(`Inventory changed after preparation (${stale[0].count} rows); export and prepare again`);
      const unsafe = await tx.$queryRawUnsafe(`SELECT COUNT(*)::int AS count FROM catalog_plan WHERE action = 'review'`);
      if (unsafe[0].count) throw new Error('Review record found in automatic mutation plan');
      for (const [slug, name] of Object.entries(manifest.newManufacturers)) {
        await tx.manufacturer.upsert({ where: { slug }, create: { slug, name, description: slug === 'amd'
          ? 'AMD historical semiconductor devices. Verify the exact ordering code and current factory status before sourcing.'
          : 'SK hynix memory devices. Verify the exact ordering code, package and factory documentation before sourcing.' }, update: {} });
      }
      await tx.category.upsert({ where: { slug: 'boards-modules-accessories' },
        create: { name: 'Boards, Modules & Accessories', slug: 'boards-modules-accessories', sortOrder: 100 }, update: {} });
      await tx.$executeRawUnsafe(`UPDATE catalog_plan c SET fields = (fields - '_categorySlug') || jsonb_build_object('categoryId', cat.id)
        FROM "Category" cat WHERE cat.slug = c.fields->>'_categorySlug'`);
      const unresolved = await tx.$queryRawUnsafe(`SELECT COUNT(*)::int AS count FROM catalog_plan WHERE fields ? '_categorySlug'`);
      if (unresolved[0].count) throw new Error('Category target does not exist');
      const urls = new Map();
      for (const r of redirects) if (r.targetProductId) urls.set(r.targetUrl, r.targetProductId);
      for (const [url, id] of urls) {
        const p = await tx.product.findUnique({ where: { id }, select: { id: true } });
        if (!p) throw new Error(`Canonical product missing: ${url}`);
      }
      // A rename can collide with the manufacturer + PN constraint; retain the
      // old row as a merged record instead of attempting an unsafe overwrite.
      const collisions = await tx.$queryRawUnsafe(`SELECT c."productId" AS source, target.id AS target, target."partNumber", target.manufacturer
        FROM catalog_plan c JOIN "Product" target ON target."partNumber" = c.fields->>'partNumber'
        AND target.manufacturer = COALESCE(c.fields->>'manufacturer', c."expectedManufacturer")
        WHERE c.fields ? 'partNumber' AND target.id <> c."productId"`);
      await tx.$executeRawUnsafe(`UPDATE catalog_plan c SET fields = (fields - 'partNumber' - 'manufacturer') ||
        jsonb_build_object('catalogState', 'merged', 'duplicateOfId', target.id, 'indexable', false, 'sitemapEligible', false)
        FROM "Product" target WHERE c.fields ? 'partNumber' AND target."partNumber" = c.fields->>'partNumber'
          AND target.manufacturer = COALESCE(c.fields->>'manufacturer', c."expectedManufacturer") AND target.id <> c."productId"`);
      for (const collision of collisions) {
        const candidates = await tx.product.findMany({ where: { OR: [{ id: collision.target }, { duplicateOfId: collision.source }] },
          select: { id: true, partNumber: true, manufacturer: true } });
        for (const p of candidates) {
          const fields = p.id === collision.target ? { duplicateOfId: null, catalogState: 'active' } : { duplicateOfId: collision.target };
          const url = `https://fpgacenter.com/product/${manufacturerSlug(canonicalManufacturer(p.manufacturer))}/${encodeURIComponent(p.partNumber)}`;
          await tx.$executeRawUnsafe(`INSERT INTO catalog_plan VALUES ($1, $2, $3, $4, 'fix', $5::jsonb)
            ON CONFLICT ("productId") DO UPDATE SET fields = catalog_plan.fields || EXCLUDED.fields`, url, p.id, p.partNumber, p.manufacturer, JSON.stringify(fields));
        }
      }
      // Validate the projected target graph before performing any expensive
      // product/index write. The key includes the manufacturer, as the URL does.
      await tx.$executeRawUnsafe(`CREATE TEMP TABLE catalog_future ON COMMIT DROP AS
        SELECT p.id, COALESCE(c.fields->>'partNumber', p."partNumber") AS "partNumber",
          COALESCE(c.fields->>'manufacturer', p.manufacturer) AS manufacturer,
          COALESCE(c.fields->>'catalogState', p."catalogState") AS state,
          CASE WHEN c.fields ? 'duplicateOfId' THEN (c.fields->>'duplicateOfId')::int ELSE p."duplicateOfId" END AS duplicate
        FROM "Product" p LEFT JOIN catalog_plan c ON c."productId"=p.id`);
      await tx.$executeRawUnsafe('CREATE INDEX ON catalog_future (manufacturer, "partNumber")');
      for (const r of redirects.filter(x => x.type !== 'delete')) {
        const segments = new URL(r.targetUrl).pathname.split('/');
        const maker = await tx.manufacturer.findUnique({ where: { slug: segments[2] }, select: { name: true } });
        if (!maker) throw new Error(`Projected manufacturer missing: ${r.targetUrl}`);
        const future = await tx.$queryRawUnsafe('SELECT * FROM catalog_future WHERE manufacturer=$1 AND "partNumber"=$2', maker.name, decodeURIComponent(segments.slice(3).join('/')));
        if (future.length !== 1 || future[0].state !== 'active' || future[0].duplicate != null) throw new Error(`Projected redirect target is not canonical: ${r.targetUrl}`);
        if (r.type.startsWith('duplicate')) {
          await tx.$executeRawUnsafe(`UPDATE catalog_plan SET fields = (fields - '_canonicalUrl') || jsonb_build_object('duplicateOfId', $2::int) WHERE url=$1`, r.sourceUrl, future[0].id);
        }
      }
      const badFields = await tx.$queryRawUnsafe(`SELECT COUNT(*)::int AS count FROM catalog_plan, LATERAL jsonb_object_keys(fields) k
        WHERE NOT k = ANY($1::text[])`, fields);
      if (badFields[0].count) throw new Error('Unsupported update field');
      await tx.$executeRawUnsafe('ALTER TABLE catalog_plan ADD COLUMN previous jsonb');
      const snapshot = `jsonb_build_object(${fields.map(k => `'${k}', p."${k}"`).join(', ')})`;
      await tx.$executeRawUnsafe(`UPDATE catalog_plan c SET previous = ${snapshot} FROM "Product" p WHERE p.id = c."productId"`);
      // Log only actual differences. This prevents housekeeping from moving
      // sitemap lastmod, and makes a second batch with identical values a no-op.
      await tx.$executeRawUnsafe(`DELETE FROM catalog_plan c WHERE NOT EXISTS
        (SELECT 1 FROM jsonb_each(c.fields) e WHERE c.previous->e.key IS DISTINCT FROM e.value)`);
      await tx.$executeRawUnsafe(`UPDATE catalog_plan SET fields = fields || jsonb_build_object('contentUpdatedAt', CURRENT_TIMESTAMP::timestamp(3), 'updatedAt', CURRENT_TIMESTAMP::timestamp(3))`);
      await tx.$executeRawUnsafe(`INSERT INTO "CatalogChangeLog" ("batchId", "productId", url, "oldData", "newData")
        SELECT $1, c."productId", c.url,
          (SELECT jsonb_object_agg(k, c.previous->k) FROM jsonb_object_keys(c.fields) k), c.fields
        FROM catalog_plan c`, batchId);
      const assignments = fields.map(k => `"${k}" = CASE WHEN c.fields ? '${k}' THEN n."${k}" ELSE p."${k}" END`).join(', ');
      // Updating a content date prevents HOT updates, and re-inserting the
      // unchanged description into trigram GIN indexes dominates this batch.
      // Rebuild those derived indexes in the same transaction; all definitions
      // are captured verbatim, and a failure rolls both indexes and data back.
      const ginIndexes = await tx.$queryRawUnsafe(`SELECT indexname, indexdef FROM pg_indexes
        WHERE schemaname=current_schema() AND tablename='Product' AND indexdef LIKE '%USING gin%'`);
      for (const index of ginIndexes) {
        if (!/^[A-Za-z0-9_]+$/.test(index.indexname)) throw new Error('Unexpected index name');
        await tx.$executeRawUnsafe(`DROP INDEX "${index.indexname}"`);
      }
      const updates = await tx.$executeRawUnsafe(`UPDATE "Product" p SET ${assignments}
        FROM catalog_plan c, LATERAL jsonb_populate_record(NULL::"Product", c.fields) n WHERE p.id = c."productId"`);
      for (const index of ginIndexes) await tx.$executeRawUnsafe(index.indexdef);
      await tx.$executeRawUnsafe(`INSERT INTO "CatalogProductUrl" (url, "productId", source) SELECT url, "productId", $1 FROM catalog_plan
        ON CONFLICT (url) DO UPDATE SET "productId" = EXCLUDED."productId"`, batchId);
      for (const r of redirects) {
        // Match the final URL against the real, updated record, including
        // rename collisions and changes already present before this batch.
        if (r.type !== 'delete') {
          const parts = r.targetUrl.split('/');
          const pn = decodeURIComponent(parts.slice(5).join('/'));
          const maker = await tx.manufacturer.findUnique({ where: { slug: parts[4] }, select: { name: true } });
          const target = maker ? await tx.product.findUnique({ where: { manufacturer_partNumber: { manufacturer: maker.name, partNumber: pn } }, select: { id: true, manufacturer: true, catalogState: true, duplicateOfId: true } }) : null;
          const slug = target && manufacturerSlug(canonicalManufacturer(target.manufacturer));
          if (!target || slug !== parts[4] || target.catalogState !== 'active' || target.duplicateOfId) throw new Error(`Redirect target is not canonical: ${r.targetUrl}`);
        } else {
          const slug = r.newPath.split('/').at(-1);
          if (!await tx.manufacturer.findUnique({ where: { slug } })) throw new Error('Delete redirect manufacturer missing');
        }
        const old = await tx.catalogRedirect.findUnique({ where: { oldPath: r.oldPath } });
        if (old && old.newPath !== r.newPath) throw new Error('Existing redirect differs; reconcile before importing');
        if (!old) await tx.catalogRedirect.create({ data: { oldPath: r.oldPath, newPath: r.newPath, source: batchId } });
      }
      const all = await tx.catalogRedirect.findMany();
      const sources = new Set(all.map(r => r.oldPath));
      if (all.some(r => r.oldPath === r.newPath || sources.has(r.newPath))) throw new Error('Redirect chain/self-reference');
      // Version the queue without approving any human proposal. Keep the prior
      // queue and an exact post-import hash so rollback can restore metadata too.
      const incoming = await tx.catalogStaging.findMany({ where: { batchId, kind: 'review_list' }, select: { url: true } });
      const coveredPrevious = await tx.$queryRawUnsafe(`SELECT q.url FROM "CatalogReview" q JOIN "CatalogStaging" s ON s.url=q.url
        WHERE s."batchId"=$1 AND s.kind='parts_clean'`, batchId);
      const reviewTouched = [...new Set([...coveredPrevious.map(r => r.url), ...incoming.map(r => r.url), ...(manifest.heldRedirects || []).map(r => r.url)])].sort();
      const reviewBefore = await tx.catalogReview.findMany({ where: { url: { in: reviewTouched } }, orderBy: { url: 'asc' } });
      await tx.$executeRawUnsafe(`UPDATE "CatalogReview" SET decision='superseded'
        WHERE decision IS NULL AND EXISTS (SELECT 1 FROM "CatalogStaging" s WHERE s."batchId"=$1 AND s.kind='parts_clean' AND s.payload->>'action'<>'review' AND s.url="CatalogReview".url)
          AND NOT (url = ANY($2::text[]))`, batchId, (manifest.heldRedirects || []).map(r => r.url));
      await tx.$executeRawUnsafe(`INSERT INTO "CatalogReview" (url, "batchId", payload)
        SELECT url, $1, payload FROM "CatalogStaging" WHERE "batchId" = $1 AND kind = 'review_list'
        ON CONFLICT (url) DO UPDATE SET "batchId" = EXCLUDED."batchId", payload = EXCLUDED.payload,
          decision=CASE WHEN "CatalogReview".decision='superseded' THEN NULL ELSE "CatalogReview".decision END`, batchId);
      for (const payload of manifest.heldRedirects || []) {
        await tx.catalogReview.upsert({ where: { url: payload.url }, create: { url: payload.url, batchId, payload }, update: { batchId, payload } });
      }
      const [queue] = await tx.$queryRawUnsafe(`SELECT md5(COALESCE(jsonb_agg(to_jsonb(q) ORDER BY url), '[]'::jsonb)::text) AS hash FROM "CatalogReview" q WHERE url=ANY($1::text[])`, reviewTouched);
      await tx.catalogBatch.update({ where: { id: batchId }, data: { appliedAt: new Date(), rolledBackAt: null,
        manifest: { ...manifest, reviewQueueBefore: reviewBefore, reviewTouched, reviewQueueAfterHash: queue.hash } } });
      return updates;
    }, { timeout: 3600000, maxWait: 30000 });
    console.log(JSON.stringify({ batchId, staged, changed }));
    // Refresh planner statistics after a bulk update and index rebuild. New
    // cloned databases have no autovacuum counters yet, so this cannot wait for
    // the normal automatic threshold before the first build or preview.
    if (changed) await db.$executeRawUnsafe('ANALYZE "Product"');
  }
  if (apply) {
    // Older prepared plans used timestamptz JSON values. Normalize the log to
    // the database's timestamp(3) representation so rollback comparisons are
    // exact, without changing any product or its visible dates.
    await db.$executeRawUnsafe(`UPDATE "CatalogChangeLog" SET "newData" = "newData" || jsonb_build_object(
      'contentUpdatedAt', ("newData"->>'contentUpdatedAt')::timestamp(3), 'updatedAt', ("newData"->>'updatedAt')::timestamp(3))
      WHERE "batchId"=$1 AND "newData" ? 'updatedAt' AND "newData" IS DISTINCT FROM
        "newData" || jsonb_build_object('contentUpdatedAt', ("newData"->>'contentUpdatedAt')::timestamp(3), 'updatedAt', ("newData"->>'updatedAt')::timestamp(3))`, batchId);
    const map = Object.fromEntries((await db.catalogRedirect.findMany({ orderBy: { oldPath: 'asc' } })).map(r => [r.oldPath, r.newPath]));
    const file = resolve('src/data/catalog-redirects.json');
    await writeFile(`${file}.tmp`, JSON.stringify(map, null, 2) + '\n');
    await rename(`${file}.tmp`, file);
    await exportCatalogDisplay(db);
  }
} finally { await db.$disconnect(); }
