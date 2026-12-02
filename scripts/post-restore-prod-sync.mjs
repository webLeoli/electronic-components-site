import { config } from 'dotenv';
import { isDistributorBrand } from '../src/lib/manufacturer-canonical.js';
import { syncGscRound5 } from './sync-gsc-round5.mjs';
import { applyRound6PractitionerSeo } from './apply-round6-practitioner-seo.mjs';

const envEq = process.argv.find(a => a.startsWith('--env='));
const envIdx = process.argv.indexOf('--env');
const envPath = envEq ? envEq.split('=').slice(1).join('=') : (envIdx >= 0 ? process.argv[envIdx + 1] : null);
config({ path: envPath || '.env', override: true, quiet: true });

async function syncBlogRelatedProducts(prisma) {
  const publishedPosts = await prisma.blogPost.findMany({
    where: { status: 'published' },
    select: { id: true, slug: true, relatedProducts: true },
  });
  const updated = [];

  for (const post of publishedPosts) {
    const tokens = (post.relatedProducts || '').split(',').map(s => s.trim()).filter(Boolean);
    if (tokens.length === 0) continue;

    const rows = await prisma.product.findMany({
      where: { partNumber: { in: tokens }, catalogState: 'active', duplicateOfId: null, indexable: true },
      select: { partNumber: true, manufacturer: true },
    });
    const validOemSet = new Set(rows.filter(r => !isDistributorBrand(r.manufacturer)).map(r => r.partNumber));
    if (tokens.every(t => validOemSet.has(t))) continue;

    const updatedTokens = [];
    const seen = new Set();
    for (const token of tokens) {
      if (validOemSet.has(token)) {
        if (!seen.has(token)) {
          seen.add(token);
          updatedTokens.push(token);
        }
        continue;
      }
      let replacement = null;
      for (const prefixLen of [5, 4, 3]) {
        if (token.length < prefixLen) continue;
        const prefix = token.slice(0, prefixLen);
        const candidates = await prisma.product.findMany({
          where: {
            partNumber: { startsWith: prefix },
            catalogState: 'active',
            duplicateOfId: null,
            indexable: true,
          },
          select: { partNumber: true, manufacturer: true },
          orderBy: [{ qualityScore: 'desc' }, { partNumber: 'asc' }],
          take: 25,
        });
        const found = candidates.find(c => !isDistributorBrand(c.manufacturer) && !seen.has(c.partNumber));
        if (found) {
          replacement = found.partNumber;
          break;
        }
      }
      if (replacement) {
        seen.add(replacement);
        updatedTokens.push(replacement);
      }
    }

    const nextCsv = updatedTokens.join(',');
    if (nextCsv && nextCsv !== (post.relatedProducts || '')) {
      await prisma.blogPost.update({ where: { id: post.id }, data: { relatedProducts: nextCsv } });
      updated.push(post.slug);
    }
  }
  return updated;
}

async function ensurePilotSetting(prisma) {
  const treatmentCount = await prisma.product.count({
    where: { seoExperimentGroup: 'sitemap-treatment', catalogState: 'active', duplicateOfId: null },
  });
  const controlCount = await prisma.product.count({
    where: { seoExperimentGroup: 'sitemap-control', catalogState: 'active', duplicateOfId: null },
  });
  if (treatmentCount === 0 && controlCount === 0) return { synced: false, treatmentCount, controlCount };

  const existing = await prisma.adminSetting.findUnique({ where: { key: 'seo_sitemap_pilot' } });
  if (existing) return { synced: false, alreadyPresent: true, treatmentCount, controlCount };

  await prisma.adminSetting.create({
    data: {
      key: 'seo_sitemap_pilot',
      value: JSON.stringify({
        plan: 'output/gsc/pilots/sitemap-pilot-2026-08-30T18-26-26-189Z.json',
        startedAt: new Date().toISOString(),
        size: treatmentCount,
      }),
    },
  });
  return { synced: true, treatmentCount, controlCount };
}

async function main() {
  const { default: prisma } = await import('../src/lib/db.js');
  const blogPostsUpdated = await syncBlogRelatedProducts(prisma);
  const pilotSetting = await ensurePilotSetting(prisma);
  const round5Sync = await syncGscRound5(prisma);
  const round6Sync = await applyRound6PractitionerSeo(prisma);
  console.log(JSON.stringify({ ok: true, blogPostsUpdated, pilotSetting, round5Sync, round6Sync }, null, 2));
  await prisma.$disconnect();
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
