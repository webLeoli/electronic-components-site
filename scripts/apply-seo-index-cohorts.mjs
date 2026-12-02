/**
 * Preview or apply the Search-driven product indexing cohorts.
 *
 * Safe default: dry-run. Applying requires both explicit switches:
 *   node scripts/apply-seo-index-cohorts.mjs --apply-evidence --apply-sitemap
 * After a 14-day measurement window, add --apply-index in a separate run.
 *
 * The schema migration must be deployed before apply mode. Dry-run works
 * against the pre-migration schema and makes no persistent database changes.
 */
import { config } from 'dotenv';
import fs from 'node:fs';
import path from 'node:path';
import { PrismaClient, Prisma } from '@prisma/client';

const envEq = process.argv.find(a => a.startsWith('--env='));
const envIdx = process.argv.indexOf('--env');
const envPath = envEq ? envEq.split('=').slice(1).join('=') : (envIdx >= 0 ? process.argv[envIdx + 1] : null);
config({ path: envPath || '.env', override: true, quiet: true });

const prisma = new PrismaClient();
const args = process.argv.slice(2);
const APPLY_EVIDENCE = args.includes('--apply-evidence');
const APPLY_INDEX = args.includes('--apply-index');
const APPLY_SITEMAP = args.includes('--apply-sitemap');
const evidenceArg = args.find(arg => arg.startsWith('--evidence='));
const EVIDENCE_FILE = path.resolve(evidenceArg?.split('=')[1] || 'output/gsc/product-evidence.json');
const CORE_THRESHOLD = Number(args.find(arg => arg.startsWith('--core='))?.split('=')[1] || 48);
const NONCORE_THRESHOLD = Number(args.find(arg => arg.startsWith('--noncore='))?.split('=')[1] || 75);
const IMPRESSION_FLOOR = Number(args.find(arg => arg.startsWith('--impressions='))?.split('=')[1] || 5);
const BATCH_SIZE = Number(args.find(arg => arg.startsWith('--batch='))?.split('=')[1] || 25_000);

if (!fs.existsSync(EVIDENCE_FILE)) throw new Error(`Evidence file not found: ${EVIDENCE_FILE}`);
const evidence = JSON.parse(fs.readFileSync(EVIDENCE_FILE, 'utf8'));
if (!Array.isArray(evidence)) throw new Error('Evidence must be a JSON array');
for (const row of evidence) {
  if (!row.partNumber || !Number.isFinite(row.clicks) || !Number.isFinite(row.impressions)) {
    throw new Error('Invalid evidence row');
  }
}

async function hasCohortColumns() {
  const rows = await prisma.$queryRaw`
    SELECT COUNT(*)::int AS count
      FROM information_schema.columns
     WHERE table_schema = current_schema()
       AND table_name = 'Product'
       AND column_name IN ('seoClicks', 'seoImpressions', 'seoLastSeenAt', 'indexOverride', 'sitemapEligible', 'seoExperimentGroup')
  `;
  return rows[0]?.count === 6;
}

async function loadEvidenceTemp() {
  await prisma.$executeRawUnsafe(`
    CREATE TEMP TABLE IF NOT EXISTS "SeoEvidenceTemp" (
      "partNumber" TEXT PRIMARY KEY,
      "clicks" INTEGER NOT NULL,
      "impressions" INTEGER NOT NULL
    ) ON COMMIT PRESERVE ROWS
  `);
  await prisma.$executeRawUnsafe(`TRUNCATE TABLE "SeoEvidenceTemp"`);
  for (let i = 0; i < evidence.length; i += 1000) {
    const values = evidence.slice(i, i + 1000).map(row =>
      Prisma.sql`(${row.partNumber}, ${row.clicks}, ${row.impressions})`
    );
    await prisma.$executeRaw(
      Prisma.sql`INSERT INTO "SeoEvidenceTemp" ("partNumber", "clicks", "impressions") VALUES ${Prisma.join(values)}`
    );
  }
}

function decisionSql(withColumns) {
  const clicks = withColumns
    ? Prisma.sql`GREATEST(p."seoClicks", COALESCE(e."clicks", 0))`
    : Prisma.sql`COALESCE(e."clicks", 0)`;
  const impressions = withColumns
    ? Prisma.sql`GREATEST(p."seoImpressions", COALESCE(e."impressions", 0))`
    : Prisma.sql`COALESCE(e."impressions", 0)`;
  const override = withColumns
    ? Prisma.sql`WHEN p."indexOverride" IS NOT NULL THEN p."indexOverride"`
    : Prisma.empty;
  return Prisma.sql`
    CASE
      WHEN p."duplicateOfId" IS NOT NULL THEN FALSE
      ${override}
      WHEN ${clicks} > 0 OR ${impressions} >= ${IMPRESSION_FLOOR} THEN TRUE
      WHEN p."isProgrammableLogic" = TRUE AND p."qualityScore" >= ${CORE_THRESHOLD} THEN TRUE
      WHEN p."isProgrammableLogic" = FALSE AND p."qualityScore" >= ${NONCORE_THRESHOLD} THEN TRUE
      ELSE FALSE
    END
  `;
}

async function preview(withColumns) {
  const decision = decisionSql(withColumns);
  const rows = await prisma.$queryRaw(Prisma.sql`
    SELECT
      COUNT(*)::int AS total,
      COUNT(*) FILTER (WHERE p."indexable")::int AS current_indexable,
      ${withColumns
        ? Prisma.sql`COUNT(*) FILTER (WHERE p."sitemapEligible")::int`
        : Prisma.sql`COUNT(*) FILTER (WHERE p."indexable")::int`} AS current_sitemap,
      COUNT(*) FILTER (WHERE ${decision})::int AS proposed_indexable,
      COUNT(*) FILTER (WHERE p."indexable" AND NOT (${decision}))::int AS to_noindex,
      COUNT(*) FILTER (WHERE NOT p."indexable" AND (${decision}))::int AS to_index,
      COUNT(*) FILTER (WHERE ${decision} AND p."isProgrammableLogic")::int AS core_kept,
      COUNT(*) FILTER (WHERE ${decision} AND NOT p."isProgrammableLogic")::int AS noncore_kept,
      COUNT(*) FILTER (
        WHERE ${decision}
          AND (COALESCE(e."clicks", 0) > 0 OR COALESCE(e."impressions", 0) >= ${IMPRESSION_FLOOR})
      )::int AS gsc_protected
    FROM "Product" p
    LEFT JOIN "SeoEvidenceTemp" e ON e."partNumber" = p."partNumber"
  `);
  return rows[0];
}

async function snapshot() {
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const file = path.resolve(`backups/seo-index-snapshot-${stamp}.jsonl`);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const stream = fs.createWriteStream(file, { encoding: 'utf8', mode: 0o600 });
  let cursor = 0;
  for (;;) {
    const rows = await prisma.product.findMany({
      where: { id: { gt: cursor } },
      orderBy: { id: 'asc' },
      take: BATCH_SIZE,
      select: { id: true, indexable: true, sitemapEligible: true, indexOverride: true },
    });
    if (!rows.length) break;
    cursor = rows.at(-1).id;
    for (const row of rows) stream.write(`${JSON.stringify(row)}\n`);
  }
  await new Promise((resolve, reject) => stream.end(error => error ? reject(error) : resolve()));
  return file;
}

async function applyEvidence() {
  const now = new Date();
  let changed = 0;
  for (let i = 0; i < evidence.length; i += 1000) {
    const values = evidence.slice(i, i + 1000).map(row =>
      Prisma.sql`(${row.partNumber}, ${row.clicks}, ${row.impressions})`
    );
    changed += await prisma.$executeRaw(Prisma.sql`
      UPDATE "Product" p
         SET "seoClicks" = GREATEST(p."seoClicks", v.clicks),
             "seoImpressions" = GREATEST(p."seoImpressions", v.impressions),
             "seoLastSeenAt" = ${now}
        FROM (VALUES ${Prisma.join(values)}) AS v("partNumber", clicks, impressions)
       WHERE p."partNumber" = v."partNumber"
         AND (p."seoClicks" < v.clicks OR p."seoImpressions" < v.impressions OR p."seoLastSeenAt" IS NULL)
    `);
  }
  return changed;
}

async function applyIndex() {
  const bounds = await prisma.product.aggregate({ _min: { id: true }, _max: { id: true } });
  let changed = 0;
  const decision = decisionSql(true);
  for (let start = bounds._min.id; start <= bounds._max.id; start += BATCH_SIZE) {
    const end = start + BATCH_SIZE;
    changed += await prisma.$executeRaw(Prisma.sql`
      UPDATE "Product" p
         SET "indexable" = ${decision}
        FROM "SeoEvidenceTemp" e
       WHERE p."partNumber" = e."partNumber"
         AND p."id" >= ${start} AND p."id" < ${end}
         AND p."indexable" IS DISTINCT FROM (${decision})
    `);
    // Rows without GSC evidence need the same decision; a second bounded update
    // avoids a nullable join changing the CASE semantics.
    const noEvidenceDecision = Prisma.sql`
      CASE
        WHEN p."duplicateOfId" IS NOT NULL THEN FALSE
        WHEN p."indexOverride" IS NOT NULL THEN p."indexOverride"
        WHEN p."seoClicks" > 0 OR p."seoImpressions" >= ${IMPRESSION_FLOOR} THEN TRUE
        WHEN p."isProgrammableLogic" = TRUE AND p."qualityScore" >= ${CORE_THRESHOLD} THEN TRUE
        WHEN p."isProgrammableLogic" = FALSE AND p."qualityScore" >= ${NONCORE_THRESHOLD} THEN TRUE
        ELSE FALSE
      END
    `;
    changed += await prisma.$executeRaw(Prisma.sql`
      UPDATE "Product" p
         SET "indexable" = ${noEvidenceDecision}
       WHERE p."id" >= ${start} AND p."id" < ${end}
         AND NOT EXISTS (SELECT 1 FROM "SeoEvidenceTemp" e WHERE e."partNumber" = p."partNumber")
         AND p."indexable" IS DISTINCT FROM (${noEvidenceDecision})
    `);
    process.stdout.write(`\rApplied through id ${end.toLocaleString()}`);
  }
  process.stdout.write('\n');
  return changed;
}

async function applySitemap() {
  const bounds = await prisma.product.aggregate({ _min: { id: true }, _max: { id: true } });
  let changed = 0;
  const decision = Prisma.sql`
    CASE
      WHEN p."duplicateOfId" IS NOT NULL THEN FALSE
      WHEN p."indexOverride" IS NOT NULL THEN p."indexOverride"
      WHEN p."seoClicks" > 0 OR p."seoImpressions" >= ${IMPRESSION_FLOOR} THEN TRUE
      WHEN p."isProgrammableLogic" = TRUE AND p."qualityScore" >= ${CORE_THRESHOLD} THEN TRUE
      WHEN p."isProgrammableLogic" = FALSE AND p."qualityScore" >= ${NONCORE_THRESHOLD} THEN TRUE
      ELSE FALSE
    END
  `;
  for (let start = bounds._min.id; start <= bounds._max.id; start += BATCH_SIZE) {
    const end = start + BATCH_SIZE;
    changed += await prisma.$executeRaw(Prisma.sql`
      UPDATE "Product" p
         SET "sitemapEligible" = ${decision}
       WHERE p."id" >= ${start} AND p."id" < ${end}
         AND p."sitemapEligible" IS DISTINCT FROM (${decision})
    `);
    process.stdout.write(`\rSitemap cohort applied through id ${end.toLocaleString()}`);
  }
  process.stdout.write('\n');
  return changed;
}

async function persistPolicy(activePhase) {
  const settings = {
    seo_cohort_policy_active: 'true',
    seo_cohort_phase: activePhase,
    seo_core_quality_threshold: String(CORE_THRESHOLD),
    seo_noncore_quality_threshold: String(NONCORE_THRESHOLD),
    seo_gsc_impression_floor: String(IMPRESSION_FLOOR),
    seo_cohort_applied_at: new Date().toISOString(),
  };
  await prisma.$transaction(Object.entries(settings).map(([key, value]) =>
    prisma.adminSetting.upsert({
      where: { key },
      create: { key, value },
      update: { value },
    })
  ));
}

try {
  const columnsExist = await hasCohortColumns();
  await loadEvidenceTemp();
  const before = await preview(columnsExist);
  console.log(JSON.stringify({
    mode: APPLY_EVIDENCE || APPLY_SITEMAP || APPLY_INDEX ? 'apply' : 'dry-run',
    policy: { coreThreshold: CORE_THRESHOLD, nonCoreThreshold: NONCORE_THRESHOLD, impressionFloor: IMPRESSION_FLOOR },
    evidenceRows: evidence.length,
    cohortColumnsInstalled: columnsExist,
    preview: before,
  }, null, 2));

  if (APPLY_EVIDENCE || APPLY_SITEMAP || APPLY_INDEX) {
    if (!columnsExist) throw new Error('Deploy prisma/migrations/20260831_seo_index_cohorts before apply mode');
    const snapshotFile = await snapshot();
    console.log(`Rollback snapshot: ${snapshotFile}`);
    if (APPLY_EVIDENCE) console.log(`Evidence rows updated: ${await applyEvidence()}`);
    if (APPLY_SITEMAP) console.log(`Sitemap flags changed: ${await applySitemap()}`);
    if (APPLY_INDEX) console.log(`Index flags changed: ${await applyIndex()}`);
    await persistPolicy(APPLY_INDEX ? 'index' : APPLY_SITEMAP ? 'sitemap' : 'evidence');
    console.log('Final:', JSON.stringify(await preview(true), null, 2));
  }
} finally {
  await prisma.$disconnect();
}
