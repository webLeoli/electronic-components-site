import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { config } from 'dotenv';
import { isDistributorBrand, manufacturerSlug } from '../src/lib/manufacturer-canonical.js';

const DEFAULT_ENV_FILE = 'output/catalog-clean/20261018/sandbox.env';
const DEFAULT_DEMAND_FILE = 'output/gsc/search-demand-2026-11-28.json';

const PROTECTED_PILOT_EXCLUSIONS = [
  'TX517IZCQ',
  '2SP0430V2A0C-XXXX (2)(3)(4)',
];

const RESTORE_FPGA_PARTS = [
  'EP4SGX180DF29C2XG',
];

const ROCHESTER_BING_CLICKED_PARTS = [
  'GVT71128E36T-8I',
  'MC14028BFL2',
  'UPC2925HB-AZ',
  'TLK1201ARCP',
  'VT223AFCR-ADJ',
  'XACT89100GA',
];

const BLOG_META_UPDATES = [
  {
    slug: 'eol-nrnd-obsolete-ic-lifecycle-explained',
    seoTitle: 'NRND vs EOL vs Obsolete Meaning: IC Lifecycle & LTB Guide',
    seoDesc: 'Clear comparison of Active, NRND, LTB, EOL, and Obsolete IC lifecycle statuses, PCN/PDN timelines, and BOM replacement steps for engineers and buyers.',
  },
  {
    slug: 'idea-std-1010-counterfeit-detection-guide',
    seoTitle: 'IDEA-STD-1010-B: Counterfeit IC Inspection Checklist & Guide',
    seoDesc: 'IDEA-STD-1010-B visual inspection, X-ray, decapsulation, and DPA counterfeit detection checklist for electronic component procurement and QA teams.',
  },
];

function hasNonEmptySpecs(specsStr) {
  if (!specsStr) return false;
  try {
    const parsed = JSON.parse(specsStr);
    return Boolean(parsed && typeof parsed === 'object' && Object.keys(parsed).length > 0);
  } catch {
    return false;
  }
}

export async function syncGscRound5(prisma, options = {}) {
  const dryRun = Boolean(options.dryRun);
  const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
  const demandPath = path.resolve(repoRoot, options.demandPath || DEFAULT_DEMAND_FILE);
  const payload = fs.existsSync(demandPath)
    ? JSON.parse(fs.readFileSync(demandPath, 'utf8'))
    : { items: [], window: {} };
  const items = Array.isArray(payload.items) ? payload.items : [];

  const partNumbers = [...new Set(items.map(i => String(i.partNumber || '').trim()).filter(Boolean))];
  const dbRows = partNumbers.length > 0
    ? await prisma.product.findMany({
      where: {
        partNumber: { in: partNumbers, mode: 'insensitive' },
        catalogState: 'active',
        duplicateOfId: null,
      },
      select: {
        id: true,
        partNumber: true,
        manufacturer: true,
        indexable: true,
        sitemapEligible: true,
        seoExperimentGroup: true,
        seoClicks: true,
        seoImpressions: true,
        seoLastSeenAt: true,
        specs: true,
      },
    })
    : [];

  const rowsByPartUpper = new Map();
  for (const row of dbRows) {
    const key = row.partNumber.toUpperCase();
    if (!rowsByPartUpper.has(key)) rowsByPartUpper.set(key, []);
    rowsByPartUpper.get(key).push(row);
  }

  const lastSeenDate = new Date(`${payload.window?.gscEnd || '2026-11-28'}T00:00:00.000Z`);
  let demandRowsUpdated = 0;
  let demandRowsMatched = 0;

  for (const item of items) {
    const key = String(item.partNumber || '').trim().toUpperCase();
    const candidates = rowsByPartUpper.get(key) || [];
    if (candidates.length === 0) continue;

    // Match the exact slug first, else prefer non-distributor OEM row.
    const exactSlug = String(item.manufacturerSlug || '').toLowerCase();
    const matched = candidates.filter(c => manufacturerSlug(c.manufacturer) === exactSlug);
    const targets = matched.length > 0
      ? matched
      : candidates.filter(c => !isDistributorBrand(c.manufacturer)).slice(0, 1);
    const finalTargets = targets.length > 0 ? targets : candidates.slice(0, 1);

    const targetClicks = Number(item.clicks || 0);
    const targetImpr = Number(item.impressions || 0);

    for (const row of finalTargets) {
      demandRowsMatched += 1;
      const nextClicks = Math.max(row.seoClicks || 0, targetClicks);
      const nextImpr = Math.max(row.seoImpressions || 0, targetImpr);
      const needsLastSeen = !row.seoLastSeenAt || new Date(row.seoLastSeenAt) < lastSeenDate;

      if (nextClicks !== (row.seoClicks || 0) || nextImpr !== (row.seoImpressions || 0) || needsLastSeen) {
        if (!dryRun) {
          await prisma.product.update({
            where: { id: row.id },
            data: {
              seoClicks: nextClicks,
              seoImpressions: nextImpr,
              seoLastSeenAt: needsLastSeen ? lastSeenDate : row.seoLastSeenAt,
            },
          });
        }
        demandRowsUpdated += 1;
      }
    }
  }

  // Restore proven-demand Altera FPGA SKU to indexable + sitemapEligible
  let fpgaRestored = 0;
  for (const pn of RESTORE_FPGA_PARTS) {
    const rows = rowsByPartUpper.get(pn.toUpperCase()) || await prisma.product.findMany({
      where: { partNumber: pn, catalogState: 'active', duplicateOfId: null },
      select: { id: true, indexable: true, sitemapEligible: true },
    });
    for (const row of rows) {
      if (!row.indexable || row.sitemapEligible === false) {
        if (!dryRun) {
          await prisma.product.update({
            where: { id: row.id },
            data: { indexable: true, sitemapEligible: true },
          });
        }
        fpgaRestored += 1;
      }
    }
  }

  // Protect proven-demand SKUs from sitemap exclusion pilot
  let pilotProtected = 0;
  const pilotRows = await prisma.product.findMany({
    where: {
      partNumber: { in: PROTECTED_PILOT_EXCLUSIONS },
      catalogState: 'active',
      duplicateOfId: null,
    },
    select: { id: true, sitemapEligible: true, seoExperimentGroup: true },
  });
  for (const row of pilotRows) {
    if (row.sitemapEligible === false || row.seoExperimentGroup !== null) {
      if (!dryRun) {
        await prisma.product.update({
          where: { id: row.id },
          data: { sitemapEligible: true, seoExperimentGroup: null },
        });
      }
      pilotProtected += 1;
    }
  }

  // Restore unique, non-empty-spec Rochester Electronics rows with Bing clicks
  let rochesterRestored = 0;
  const rochesterRows = await prisma.product.findMany({
    where: {
      partNumber: { in: ROCHESTER_BING_CLICKED_PARTS },
      catalogState: 'active',
      duplicateOfId: null,
    },
    select: { id: true, partNumber: true, manufacturer: true, indexable: true, specs: true },
  });
  for (const row of rochesterRows) {
    if (!isDistributorBrand(row.manufacturer)) continue;
    if (!hasNonEmptySpecs(row.specs)) continue;
    if (!row.indexable) {
      if (!dryRun) {
        await prisma.product.update({
          where: { id: row.id },
          data: { indexable: true },
        });
      }
      rochesterRestored += 1;
    }
  }

  // Update high-impression/CTR-critical BlogPost SEO metadata
  const blogUpdated = [];
  for (const update of BLOG_META_UPDATES) {
    const post = await prisma.blogPost.findUnique({
      where: { slug: update.slug },
      select: { id: true, seoTitle: true, seoDesc: true },
    });
    if (!post) continue;
    if (post.seoTitle !== update.seoTitle || post.seoDesc !== update.seoDesc) {
      if (!dryRun) {
        await prisma.blogPost.update({
          where: { id: post.id },
          data: { seoTitle: update.seoTitle, seoDesc: update.seoDesc },
        });
      }
      blogUpdated.push(update.slug);
    }
  }

  return {
    dryRun,
    demandItemsTotal: items.length,
    demandRowsMatched,
    demandRowsUpdated,
    fpgaRestored,
    pilotProtected,
    rochesterRestored,
    blogUpdated,
  };
}

async function runCli() {
  const envEq = process.argv.find(a => a.startsWith('--env='));
  const envIdx = process.argv.indexOf('--env');
  const envPath = envEq ? envEq.split('=').slice(1).join('=') : (envIdx >= 0 ? process.argv[envIdx + 1] : null);
  const dryRun = process.argv.includes('--dry-run');
  config({ path: envPath || DEFAULT_ENV_FILE, override: true, quiet: true });

  const { default: prisma } = await import('../src/lib/db.js');
  const summary = await syncGscRound5(prisma, { dryRun });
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
