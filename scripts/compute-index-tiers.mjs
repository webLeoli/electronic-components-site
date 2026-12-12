#!/usr/bin/env node
/**
 * Backfill / recompute `Product.indexTier` (1, 2, 3) across the entire catalogue
 * using set-based SQL (A1).
 *
 * Tier 1:
 *   - Category slug in ('fpgas', 'cplds', 'plds', 'fpga-config-proms', 'fpgas-with-mcu')
 *   - OR Category slug = 'soc' AND specs JSON contains Architecture matching /FPGA/i
 * Tier 2:
 *   - Not Tier 1 AND lower(coalesce(lifecycle, status, '')) in ('obsolete', 'lastbuy', 'last_time_buy', 'last time buy', 'nrnd', 'eol')
 * Tier 3:
 *   - Everything else
 *
 * Does NOT touch `contentUpdatedAt` or `updatedAt` (metadata-only housekeeping).
 *
 * Usage:
 *   node scripts/compute-index-tiers.mjs
 *   node scripts/compute-index-tiers.mjs --dry-run
 */
import 'dotenv/config';
import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();
const dryRun = process.argv.includes('--dry-run');

async function main() {
  console.log(`[compute-index-tiers] Starting (${dryRun ? 'DRY RUN' : 'APPLY'})...`);

  const preview = await prisma.$queryRawUnsafe(`
    WITH computed AS (
      SELECT
        p.id,
        CASE
          WHEN LOWER(COALESCE(c.slug, '')) IN ('fpgas', 'cplds', 'plds', 'fpga-config-proms', 'fpgas-with-mcu')
            THEN 1
          WHEN LOWER(COALESCE(c.slug, '')) = 'soc'
            AND p.specs IS NOT NULL
            AND p.specs ~* '"architecture"\\s*:\\s*"[^"]*fpga[^"]*"'
            THEN 1
          WHEN LOWER(COALESCE(NULLIF(TRIM(p.lifecycle), ''), NULLIF(TRIM(p.status), ''), ''))
               IN ('obsolete', 'lastbuy', 'last_time_buy', 'last time buy', 'nrnd', 'eol')
            THEN 2
          ELSE 3
        END AS new_tier
      FROM "Product" p
      LEFT JOIN "Category" c ON c.id = p."categoryId"
    )
    SELECT new_tier AS tier, COUNT(*)::int AS count
    FROM computed
    GROUP BY new_tier
    ORDER BY new_tier
  `);

  console.log('[compute-index-tiers] Computed tier distribution:');
  for (const row of preview) {
    console.log(`  Tier ${row.tier}: ${row.count.toLocaleString()}`);
  }

  if (dryRun) {
    console.log('[compute-index-tiers] Dry run complete; no rows modified.');
    return;
  }

  const updated = await prisma.$executeRawUnsafe(`
    WITH computed AS (
      SELECT
        p.id,
        CASE
          WHEN LOWER(COALESCE(c.slug, '')) IN ('fpgas', 'cplds', 'plds', 'fpga-config-proms', 'fpgas-with-mcu')
            THEN 1
          WHEN LOWER(COALESCE(c.slug, '')) = 'soc'
            AND p.specs IS NOT NULL
            AND p.specs ~* '"architecture"\\s*:\\s*"[^"]*fpga[^"]*"'
            THEN 1
          WHEN LOWER(COALESCE(NULLIF(TRIM(p.lifecycle), ''), NULLIF(TRIM(p.status), ''), ''))
               IN ('obsolete', 'lastbuy', 'last_time_buy', 'last time buy', 'nrnd', 'eol')
            THEN 2
          ELSE 3
        END AS new_tier
      FROM "Product" p
      LEFT JOIN "Category" c ON c.id = p."categoryId"
    )
    UPDATE "Product" p
    SET "indexTier" = c.new_tier
    FROM computed c
    WHERE p.id = c.id
      AND p."indexTier" IS DISTINCT FROM c.new_tier
  `);

  console.log(`[compute-index-tiers] Updated ${updated.toLocaleString()} rows.`);
}

main()
  .catch((err) => {
    console.error('[compute-index-tiers] Error:', err);
    process.exitCode = 1;
  })
  .finally(async () => {
    await prisma.$disconnect();
  });
