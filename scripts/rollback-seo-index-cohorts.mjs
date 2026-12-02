/** Restore indexable/sitemapEligible flags from a rollout snapshot. */
import 'dotenv/config';
import fs from 'node:fs';
import readline from 'node:readline';
import { PrismaClient, Prisma } from '@prisma/client';

const prisma = new PrismaClient();
const args = process.argv.slice(2);
const fileArg = args.find(arg => arg.startsWith('--snapshot='));
const APPLY = args.includes('--apply');
if (!fileArg) throw new Error('Usage: node scripts/rollback-seo-index-cohorts.mjs --snapshot=backups/file.jsonl [--apply]');
const file = fileArg.split('=').slice(1).join('=');
if (!fs.existsSync(file)) throw new Error(`Snapshot not found: ${file}`);

let rows = 0;
let changed = 0;
let batch = [];

async function flush() {
  if (!batch.length) return;
  if (APPLY) {
    const values = batch.map(row => Prisma.sql`(${row.id}, ${row.indexable}, ${row.sitemapEligible})`);
    changed += await prisma.$executeRaw(Prisma.sql`
      UPDATE "Product" p
         SET "indexable" = v.indexable,
             "sitemapEligible" = v."sitemapEligible"
        FROM (VALUES ${Prisma.join(values)}) AS v(id, indexable, "sitemapEligible")
       WHERE p."id" = v.id
         AND (p."indexable" IS DISTINCT FROM v.indexable
           OR p."sitemapEligible" IS DISTINCT FROM v."sitemapEligible")
    `);
  }
  rows += batch.length;
  batch = [];
}

try {
  const input = readline.createInterface({ input: fs.createReadStream(file, 'utf8'), crlfDelay: Infinity });
  for await (const line of input) {
    if (!line.trim()) continue;
    const row = JSON.parse(line);
    if (!Number.isInteger(row.id) || typeof row.indexable !== 'boolean' || typeof row.sitemapEligible !== 'boolean') {
      throw new Error(`Invalid snapshot row near line ${rows + batch.length + 1}`);
    }
    batch.push(row);
    if (batch.length >= 1000) await flush();
  }
  await flush();
  console.log(JSON.stringify({ mode: APPLY ? 'apply' : 'dry-run', snapshot: file, rows, changed }, null, 2));
  if (!APPLY) console.log('No database writes made. Add --apply to restore the flags.');
} finally {
  await prisma.$disconnect();
}
