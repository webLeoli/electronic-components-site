import { writeFile, rename } from 'node:fs/promises';
import { catalogDb } from './catalog-db.mjs';

export async function exportCatalogDisplay(db) {
  const rows = await db.$queryRawUnsafe(`SELECT s.url FROM "CatalogStaging" s JOIN "CatalogReview" q ON q.url=s.url AND q."batchId"=s."batchId"
    JOIN "CatalogBatch" b ON b.id=s."batchId"
    WHERE s.kind='parts_clean' AND s.payload->>'reason_codes' LIKE '%LC_SITE_ACTIVE_BUT_OBSOLETE%'
      AND q.decision IS NULL AND b."appliedAt" IS NOT NULL AND b."rolledBackAt" IS NULL ORDER BY s.url`);
  const paths = rows.map(r => new URL(r.url).pathname);
  const file = 'src/data/catalog-review-lifecycle.js';
  await writeFile(`${file}.tmp`, `// Generated from unresolved review records; presentation only.\nexport default ${JSON.stringify(paths, null, 2)};\n`);
  await rename(`${file}.tmp`, file);
  console.log(JSON.stringify({ reviewLifecycleNeutral: paths.length }));
}

if (process.argv[1]?.endsWith('catalog-display-export.mjs')) {
  const db = catalogDb();
  try { await exportCatalogDisplay(db); } finally { await db.$disconnect(); }
}
