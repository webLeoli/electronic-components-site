import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { config } from 'dotenv';
import { computeQualityScore, DEFAULT_INDEX_THRESHOLD } from '../src/lib/quality-score.js';
import { DISTRIBUTOR_BRANDS, isDistributorBrand } from '../src/lib/manufacturer-canonical.js';

const DEFAULT_ENV_FILE = 'output/catalog-clean/20261018/sandbox.env';

const UNCATEGORIZED_CATEGORY_RULES = [
  { test: /^(CH340|FT232)/i, slug: 'uarts' },
  { test: /^(TJA1|UJA1|MC33903)/i, slug: 'drivers-receivers-transceivers' },
  { test: /^(SX12|RTL87)/i, slug: 'telecom-ics' },
  { test: /^SiT\d/i, slug: 'programmable-timers-oscillators' },
  { test: /^XL6009/i, slug: 'dc-dc-switching-regulators' },
  { test: /^UC3842/i, slug: 'dc-dc-switching-controllers' },
  { test: /^SGM2036/i, slug: 'linear-regulators-ldo' },
  { test: /^SGM8541/i, slug: 'op-amps' },
  { test: /^(MPU-6050|ICM-42688)/i, slug: 'sensor-detector-interfaces' },
  { test: /^UT8Q/i, slug: 'sram' },
  { test: /^(UT28F|M25P)/i, slug: 'flash-memory' },
  { test: /^AM27C/i, slug: 'eprom' },
  { test: /^(UT699|ALLWINNER-)/i, slug: 'microprocessors' },
  { test: /^LPC2368/i, slug: 'microcontrollers' },
  { test: /^TSC21020/i, slug: 'dsp' },
  { test: /^WS2812/i, slug: 'led-drivers' },
];

export async function applyRound6PractitionerSeo(prisma, options = {}) {
  const dryRun = Boolean(options.dryRun);
  const distributorList = Array.from(DISTRIBUTOR_BRANDS);

  // 1. Demote zero-demand distributor reseller rows (Rochester Electronics et al.)
  // while keeping rows that earned search clicks or >= 5 impressions.
  const demoteWhere = {
    catalogState: 'active',
    duplicateOfId: null,
    indexable: true,
    manufacturer: { in: distributorList },
    seoClicks: 0,
    seoImpressions: { lt: 5 },
  };

  let rochesterDemoted = 0;
  if (dryRun) {
    rochesterDemoted = await prisma.product.count({ where: demoteWhere });
  } else {
    const res = await prisma.product.updateMany({
      where: demoteWhere,
      data: { indexable: false, sitemapEligible: false },
    });
    rochesterDemoted = res.count;
  }

  // 2. Fix all indexable active rows with categoryId IS NULL
  const uncategorized = await prisma.product.findMany({
    where: {
      catalogState: 'active',
      duplicateOfId: null,
      indexable: true,
      categoryId: null,
    },
    select: { id: true, partNumber: true },
  });

  const targetSlugs = [...new Set(UNCATEGORIZED_CATEGORY_RULES.map(r => r.slug))];
  const cats = await prisma.category.findMany({
    where: { slug: { in: targetSlugs } },
    select: { id: true, slug: true },
  });
  const catIdBySlug = new Map(cats.map(c => [c.slug, c.id]));

  let uncategorizedAssigned = 0;
  let uncategorizedDemoted = 0;
  const assignBuckets = new Map();
  const demoteIds = [];

  for (const row of uncategorized) {
    const rule = UNCATEGORIZED_CATEGORY_RULES.find(r => r.test.test(row.partNumber));
    const catId = rule ? catIdBySlug.get(rule.slug) : null;
    if (catId) {
      if (!assignBuckets.has(catId)) assignBuckets.set(catId, []);
      assignBuckets.get(catId).push(row.id);
      uncategorizedAssigned += 1;
    } else {
      demoteIds.push(row.id);
      uncategorizedDemoted += 1;
    }
  }

  if (!dryRun) {
    for (const [catId, ids] of assignBuckets.entries()) {
      await prisma.product.updateMany({
        where: { id: { in: ids } },
        data: { categoryId: catId },
      });
    }
    if (demoteIds.length > 0) {
      await prisma.product.updateMany({
        where: { id: { in: demoteIds } },
        data: { indexable: false, sitemapEligible: false },
      });
    }
  }

  // 3. Recompute qualityScore across programmable-logic rows (~31K rows) using the
  // rebalanced scorer (avoids touching 500K non-PL rows' 25+ indexes), and rescue
  // real OEM programmable-logic parts that meet the rebalanced threshold or hold GSC impressions.
  const plRows = await prisma.product.findMany({
    where: {
      catalogState: 'active',
      duplicateOfId: null,
      isProgrammableLogic: true,
    },
    select: {
      id: true,
      partNumber: true,
      manufacturer: true,
      description: true,
      specs: true,
      minPrice: true,
      datasheet: true,
      imageUrl: true,
      packageType: true,
      mountType: true,
      status: true,
      isProgrammableLogic: true,
      pnSyntax: true,
      qualityScore: true,
      indexable: true,
      indexOverride: true,
      seoClicks: true,
      seoImpressions: true,
      category: { select: { name: true, slug: true, parent: { select: { name: true } } } },
    },
  });

  const changedIds = [];
  const changedScores = [];
  const rescuedPlIds = [];
  for (const row of plRows) {
    const { score } = computeQualityScore(row);
    if (score !== row.qualityScore) {
      changedIds.push(row.id);
      changedScores.push(score);
    }

    if (
      !row.indexable &&
      !isDistributorBrand(row.manufacturer) &&
      row.indexOverride !== false &&
      !['invalid', 'partial'].includes(row.pnSyntax) &&
      (score >= DEFAULT_INDEX_THRESHOLD || (row.seoClicks || 0) > 0 || (row.seoImpressions || 0) >= 1)
    ) {
      rescuedPlIds.push(row.id);
    }
  }

  if (!dryRun && changedIds.length > 0) {
    for (let i = 0; i < changedIds.length; i += 5000) {
      await prisma.$executeRawUnsafe(
        `UPDATE "Product" p
         SET "qualityScore" = v.score
         FROM unnest($1::int[], $2::int[]) AS v(id, score)
         WHERE p.id = v.id`,
        changedIds.slice(i, i + 5000),
        changedScores.slice(i, i + 5000),
      );
    }
  }

  let plRescued = 0;
  if (dryRun) {
    plRescued = rescuedPlIds.length;
  } else {
    for (let i = 0; i < rescuedPlIds.length; i += 2500) {
      const res = await prisma.product.updateMany({
        where: { id: { in: rescuedPlIds.slice(i, i + 2500) } },
        data: { indexable: true, sitemapEligible: true },
      });
      plRescued += res.count;
    }
  }

  // 4. Keep published blog meta description within 160-char SERP budget
  let blogMetaUpdated = 0;
  if (!dryRun) {
    const stmUpdate = await prisma.blogPost.updateMany({
      where: { slug: 'stm32f103-vs-stm32f407-comparison' },
      data: {
        seoDesc: 'STM32F103 vs STM32F407 compared across core, memory, peripherals, power, and migration pitfalls—plus verified B2B sourcing for legacy builds.',
      },
    });
    blogMetaUpdated = stmUpdate.count;
  }

  const remainingUncat = dryRun
    ? 0
    : await prisma.product.count({
      where: { catalogState: 'active', duplicateOfId: null, indexable: true, categoryId: null },
    });

  return {
    dryRun,
    rochesterDemoted,
    uncategorizedTotal: uncategorized.length,
    uncategorizedAssigned,
    uncategorizedDemoted,
    remainingUncat,
    plTotal: plRows.length,
    plRescored: changedIds.length,
    plRescued,
    blogMetaUpdated,
  };
}

async function runCli() {
  const envEq = process.argv.find(a => a.startsWith('--env='));
  const envIdx = process.argv.indexOf('--env');
  const envPath = envEq ? envEq.split('=').slice(1).join('=') : (envIdx >= 0 ? process.argv[envIdx + 1] : null);
  const dryRun = process.argv.includes('--dry-run');
  config({ path: envPath || DEFAULT_ENV_FILE, override: true, quiet: true });

  const { default: prisma } = await import('../src/lib/db.js');
  const summary = await applyRound6PractitionerSeo(prisma, { dryRun });
  console.log(JSON.stringify({ ok: true, ...summary }, null, 2));
  await prisma.$disconnect();
}

const isEntrypoint = process.argv[1] && path.resolve(fileURLToPath(import.meta.url)) === path.resolve(process.argv[1]);
if (isEntrypoint) {
  runCli().catch(err => {
    console.error(err);
    process.exit(1);
  });
}
