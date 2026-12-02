/**
 * Create/apply/rollback a matched 5K-vs-5K sitemap-only SEO experiment.
 * Default is dry-run plan creation. No meta robots, content, URL or canonical
 * fields are changed.
 */
import { config } from 'dotenv';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { PrismaClient } from '@prisma/client';

const envEq = process.argv.find(a => a.startsWith('--env='));
const envIdx = process.argv.indexOf('--env');
const envPath = envEq ? envEq.split('=').slice(1).join('=') : (envIdx >= 0 ? process.argv[envIdx + 1] : null);
config({ path: envPath || '.env', override: true, quiet: true });

const prisma = new PrismaClient();
const args = process.argv.slice(2);
const APPLY = args.includes('--apply');
const ROLLBACK = args.includes('--rollback');
const SIZE = Number(args.find(a => a.startsWith('--size='))?.split('=')[1] || 5000);
const evidenceFile = path.resolve(args.find(a => a.startsWith('--evidence='))?.split('=')[1] || 'output/gsc/product-evidence.json');
const planArg = args.find(a => a.startsWith('--plan='));
const planFile = planArg ? path.resolve(planArg.split('=').slice(1).join('=')) : null;

async function hasColumns() {
  const rows = await prisma.$queryRawUnsafe(`
    SELECT COUNT(*)::int AS count FROM information_schema.columns
     WHERE table_schema=current_schema() AND table_name='Product'
       AND column_name IN ('sitemapEligible','seoExperimentGroup')
  `);
  return rows[0]?.count === 2;
}

function protectedParts() {
  const evidence = JSON.parse(fs.readFileSync(evidenceFile, 'utf8'));
  return new Set(evidence
    .filter(row => row.clicks > 0 || row.impressions >= 5)
    .map(row => row.partNumber));
}

async function createPlan() {
  const protectedSet = protectedParts();
  // 48-51 is the weakest currently-indexable non-core band with enough rows
  // for a matched test. Exact category, score and lifecycle form each stratum.
  const candidates = await prisma.$queryRawUnsafe(`
    SELECT "id", "partNumber", "categoryId", "qualityScore", "status"
      FROM "Product"
     WHERE "indexable" = true
       AND "isProgrammableLogic" = false
       AND "catalogState" = 'active'
       AND "duplicateOfId" IS NULL
       AND "qualityScore" >= 48 AND "qualityScore" < 52
       AND "datasheet" IS NULL AND "imageUrl" IS NULL
     ORDER BY md5("partNumber")
  `);
  const strata = new Map();
  for (const row of candidates) {
    if (protectedSet.has(row.partNumber)) continue;
    const key = `${row.categoryId ?? 'none'}|${row.qualityScore}|${row.status}`;
    if (!strata.has(key)) strata.set(key, []);
    strata.get(key).push(row);
  }
  const pairs = [];
  for (const [stratum, rows] of strata) {
    for (let i = 0; i + 1 < rows.length; i += 2) {
      // Hash parity alternates which matched member receives treatment, so id,
      // supplier ordering and category cannot systematically bias one group.
      const flip = parseInt(crypto.createHash('sha256').update(`${stratum}:${i}`).digest('hex').slice(0, 2), 16) % 2;
      pairs.push({ stratum, treatment: rows[i + flip], control: rows[i + (1 - flip)] });
    }
  }
  pairs.sort((a, b) => crypto.createHash('sha1').update(a.stratum).digest('hex')
    .localeCompare(crypto.createHash('sha1').update(b.stratum).digest('hex')));
  const selected = pairs.slice(0, SIZE);
  if (selected.length < SIZE) throw new Error(`Only ${selected.length} matched pairs available; requested ${SIZE}`);
  const createdAt = new Date().toISOString();
  const plan = {
    version: 1,
    createdAt,
    policy: 'noncore, score 48-51, no datasheet/image, no GSC click or >=5 impressions',
    size: selected.length,
    treatment: selected.map(pair => pair.treatment),
    control: selected.map(pair => pair.control),
  };
  const stamp = createdAt.replace(/[:.]/g, '-');
  const output = path.resolve(`output/gsc/pilots/sitemap-pilot-${stamp}.json`);
  fs.mkdirSync(path.dirname(output), { recursive: true });
  fs.writeFileSync(output, JSON.stringify(plan, null, 2), { encoding: 'utf8', mode: 0o600 });
  return { plan, output, candidates: candidates.length, protected: protectedSet.size };
}

async function updateGroup(ids, data) {
  let changed = 0;
  for (let i = 0; i < ids.length; i += 1000) {
    changed += (await prisma.product.updateMany({ where: { id: { in: ids.slice(i, i + 1000) } }, data })).count;
  }
  return changed;
}

try {
  let plan, output, candidateCount, protectedCount;
  if (planFile) {
    plan = JSON.parse(fs.readFileSync(planFile, 'utf8'));
    output = planFile;
  } else {
    ({ plan, output, candidates: candidateCount, protected: protectedCount } = await createPlan());
  }
  console.log(JSON.stringify({
    mode: ROLLBACK ? 'rollback' : APPLY ? 'apply' : 'dry-run',
    plan: output,
    candidateCount,
    protectedCount,
    treatment: plan.treatment.length,
    control: plan.control.length,
    cohortColumnsInstalled: await hasColumns(),
  }, null, 2));

  if (APPLY || ROLLBACK) {
    if (!(await hasColumns())) throw new Error('Deploy the SEO cohort migration before applying the pilot');
    const treatmentIds = plan.treatment.map(row => row.id);
    const controlIds = plan.control.map(row => row.id);
    if (ROLLBACK) {
      console.log('Treatment restored:', await updateGroup(treatmentIds, { sitemapEligible: null, seoExperimentGroup: null }));
      console.log('Control cleared:', await updateGroup(controlIds, { sitemapEligible: null, seoExperimentGroup: null }));
    } else {
      const active = await prisma.product.count({ where: { seoExperimentGroup: { not: null } } });
      if (active > 0) throw new Error(`${active} products already belong to an active SEO experiment; rollback it first`);
      console.log('Treatment excluded from sitemap:', await updateGroup(treatmentIds, { sitemapEligible: false, seoExperimentGroup: 'sitemap-treatment' }));
      console.log('Control retained:', await updateGroup(controlIds, { sitemapEligible: null, seoExperimentGroup: 'sitemap-control' }));
      await prisma.adminSetting.upsert({
        where: { key: 'seo_sitemap_pilot' },
        create: { key: 'seo_sitemap_pilot', value: JSON.stringify({ plan: output, startedAt: new Date().toISOString(), size: plan.size }) },
        update: { value: JSON.stringify({ plan: output, startedAt: new Date().toISOString(), size: plan.size }) },
      });
    }
  }
} finally {
  await prisma.$disconnect();
}
