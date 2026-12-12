#!/usr/bin/env node
/**
 * Audit script for B3: list all active non-duplicate products in Tier 1
 * programmable-logic categories whose manufacturer is NOT a recognized
 * programmable-logic vendor (e.g., Kingston eMMC misclassified under /category/fpgas).
 *
 * Outputs a summary table to stdout and writes detailed records to
 * `output/tier1-misclassified-audit.json` for manual review and reclassification.
 *
 * Usage:
 *   node scripts/audit-tier1-misclassified.mjs
 */
import 'dotenv/config';
import fs from 'node:fs';
import path from 'node:path';
import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();

const TIER1_SLUGS = ['fpgas', 'cplds', 'plds', 'fpga-config-proms', 'fpgas-with-mcu'];

const PL_VENDOR_PATTERNS = [
  /xilinx/i,
  /\bamd\b/i,
  /altera/i,
  /\bintel\b/i,
  /lattice/i,
  /microchip/i,
  /microsemi/i,
  /actel/i,
  /atmel/i,
  /cypress/i,
  /infineon/i, // Cypress config PROMs / legacy PLDs
  /quicklogic/i,
  /efinix/i,
  /gowin/i,
  /achronix/i,
  /siliconblue/i,
  /vantis/i,
  /anlogic/i,
  /pango/i,
  /cologne chip/i,
  /flex logix/i,
];

function isProgrammableLogicVendor(manufacturer) {
  const name = String(manufacturer || '').trim();
  if (!name) return false;
  return PL_VENDOR_PATTERNS.some((re) => re.test(name));
}

async function main() {
  console.log('[audit-tier1-misclassified] Scanning Tier 1 categories...');

  const rows = await prisma.product.findMany({
    where: {
      catalogState: 'active',
      duplicateOfId: null,
      category: { slug: { in: TIER1_SLUGS } },
    },
    select: {
      id: true,
      partNumber: true,
      manufacturer: true,
      description: true,
      category: { select: { slug: true, name: true } },
    },
    orderBy: [{ manufacturer: 'asc' }, { partNumber: 'asc' }],
  });

  const flagged = rows.filter((r) => !isProgrammableLogicVendor(r.manufacturer));
  console.log(`[audit-tier1-misclassified] Total Tier 1 rows scanned: ${rows.length.toLocaleString()}`);
  console.log(`[audit-tier1-misclassified] Flagged non-PL-vendor rows: ${flagged.length.toLocaleString()}`);

  const byGroup = new Map();
  for (const r of flagged) {
    const key = `${r.category.slug} :: ${r.manufacturer}`;
    if (!byGroup.has(key)) byGroup.set(key, { category: r.category.slug, manufacturer: r.manufacturer, count: 0, samples: [] });
    const g = byGroup.get(key);
    g.count++;
    if (g.samples.length < 5) g.samples.push(r.partNumber);
  }

  const summary = Array.from(byGroup.values()).sort((a, b) => b.count - a.count);
  console.log('\nTop flagged (category :: manufacturer):');
  for (const s of summary.slice(0, 40)) {
    console.log(`  [${s.category}] ${s.manufacturer}: ${s.count} (e.g. ${s.samples.join(', ')})`);
  }

  const outDir = path.resolve('output');
  fs.mkdirSync(outDir, { recursive: true });
  const outPath = path.join(outDir, 'tier1-misclassified-audit.json');
  fs.writeFileSync(
    outPath,
    JSON.stringify({ generatedAt: new Date().toISOString(), totalScanned: rows.length, flaggedCount: flagged.length, summary, rows: flagged }, null, 2),
    'utf8'
  );
  console.log(`\n[audit-tier1-misclassified] Full report written to ${outPath}`);
}

main()
  .catch((err) => {
    console.error('[audit-tier1-misclassified] Error:', err);
    process.exitCode = 1;
  })
  .finally(async () => {
    await prisma.$disconnect();
  });
