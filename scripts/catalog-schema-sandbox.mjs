import { readFile } from 'node:fs/promises';
import { catalogDb } from './catalog-db.mjs';

if (!process.argv.includes('--env')) throw new Error('Select the sandbox env explicitly.');
const p = catalogDb();
try {
  if (!new URL(process.env.DATABASE_URL).pathname.startsWith('/fpgacenter_catalog_')) throw new Error('Sandbox database required');
  const sql = await readFile('output/catalog-clean/schema-sync.sql', 'utf8');
  if (/\bDROP\b/i.test(sql)) throw new Error('Destructive schema diff rejected');
  await p.$transaction(async (tx) => {
    for (const statement of sql.split(';').map(x => x.trim()).filter(Boolean)) {
      await tx.$executeRawUnsafe(statement);
    }
    // The initial baseline diff predated composite product identity. Establish
    // the replacement constraint before removing the old global PN constraint.
    await tx.$executeRawUnsafe('CREATE UNIQUE INDEX IF NOT EXISTS "Product_manufacturer_partNumber_key" ON "Product"("manufacturer", "partNumber")');
    await tx.$executeRawUnsafe('CREATE INDEX IF NOT EXISTS "Product_partNumber_idx" ON "Product"("partNumber")');
    await tx.$executeRawUnsafe('DROP INDEX IF EXISTS "Product_partNumber_key"');
  }, { timeout: 180000 });
  console.log('Sandbox schema synchronized');
} finally { await p.$disconnect(); }
