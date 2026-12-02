import 'dotenv/config';
import fs from 'node:fs';
import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();
const input = process.argv[2];
const apply = process.argv.includes('--apply');
const limit = Number(process.argv.find(arg => arg.startsWith('--limit='))?.split('=')[1] || 50);
if (!input) throw new Error('Usage: node scripts/mark-priority-content-updated.mjs priority.json [--limit=50] [--apply]');

const report = JSON.parse(fs.readFileSync(input, 'utf8'));
const selected = report.selected.slice(0, limit).filter(row => row.partNumber && !row.duplicateOfId);
const parts = selected.map(row => row.partNumber);
const matched = await prisma.product.count({ where: { partNumber: { in: parts } } });
console.log(JSON.stringify({ mode: apply ? 'apply' : 'dry-run', requested: parts.length, matched, parts }, null, 2));

if (apply) {
  if (matched !== parts.length) throw new Error(`Refusing partial update: matched ${matched} of ${parts.length}`);
  const result = await prisma.product.updateMany({
    where: { partNumber: { in: parts } },
    data: { contentUpdatedAt: new Date() },
  });
  console.log(`Updated content timestamps: ${result.count}`);
}

await prisma.$disconnect();
