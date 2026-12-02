import 'dotenv/config';
import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();
const partNumbers = process.argv.slice(2);

if (partNumbers.includes('--summary')) {
  const [summary, groups, settings] = await Promise.all([
    prisma.$queryRawUnsafe(`
      SELECT
        COUNT(*)::int AS total,
        COUNT(*) FILTER (WHERE "indexable")::int AS indexable,
        COUNT(*) FILTER (WHERE "sitemapEligible" = false)::int AS sitemap_excluded,
        COUNT(*) FILTER (WHERE "sitemapEligible" = true OR ("sitemapEligible" IS NULL AND "indexable"))::int AS sitemap_effective,
        COUNT(*) FILTER (WHERE NOT "isProgrammableLogic" AND "indexable" AND "qualityScore" < 75)::int AS weak_noncore_indexable,
        COUNT(*) FILTER (WHERE "isProgrammableLogic" AND "indexable")::int AS core_indexable
      FROM "Product"
    `),
    prisma.$queryRawUnsafe(`
      SELECT COALESCE("seoExperimentGroup", 'none') AS group_name, COUNT(*)::int AS count
      FROM "Product" GROUP BY 1 ORDER BY 1
    `),
    prisma.$queryRawUnsafe(`
      SELECT key, value FROM "AdminSetting"
      WHERE key LIKE 'seo_%' OR key = 'quality_index_threshold'
      ORDER BY key
    `),
  ]);
  console.log(JSON.stringify({ summary: summary[0], groups, settings }, null, 2));
} else if (!partNumbers.length) {
  console.error('Usage: node scripts/audit-index-samples.mjs PART_NUMBER ...');
  process.exitCode = 1;
} else {
  const columns = await prisma.$queryRawUnsafe(`
    SELECT column_name
    FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'Product'
  `);
  const available = new Set(columns.map(({ column_name }) => column_name));
  const wanted = [
    'id', 'partNumber', 'manufacturer', 'description', 'packageType', 'status',
    'stock', 'minPrice', 'specs', 'datasheet', 'qualityScore', 'indexable',
    'sitemapEligible', 'seoClicks', 'seoImpressions', 'isProgrammableLogic',
    'indexOverride', 'duplicateOfId', 'categoryId',
  ].filter(column => available.has(column));
  const placeholders = partNumbers.map((_, index) => `$${index + 1}`).join(', ');
  const selected = wanted.map(column => `"${column}"`).join(', ');
  const rows = await prisma.$queryRawUnsafe(
    `SELECT ${selected} FROM "Product" WHERE "partNumber" IN (${placeholders}) ORDER BY "partNumber"`,
    ...partNumbers,
  );

  console.log(JSON.stringify({ availableColumns: wanted, rows }, (_, value) =>
    typeof value === 'bigint' ? value.toString() : value, 2));
}

await prisma.$disconnect();
