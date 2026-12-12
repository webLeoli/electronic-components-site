#!/usr/bin/env node
/**
 * Audit and clean up hardcoded stale catalogue statistics in database records
 * (Category.seoDesc, BlogPost.content, BlogPost.seoDesc, BlogPost.excerpt) (B2).
 *
 * Scans for stale counts: 717, 720K, 145K, 226K, 322, 320+, 380+, 24,896.
 * In --apply mode, refreshes Category.seoDesc for categories with hardcoded stale
 * numbers (such as /category/fpgas containing "24,896") using live DB counts,
 * and replaces stale manufacturer/catalogue counts in BlogPost text with live counts.
 *
 * Usage:
 *   node scripts/cleanup-hardcoded-stats.mjs --dry-run
 *   node scripts/cleanup-hardcoded-stats.mjs --apply
 */
import 'dotenv/config';
import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();
const apply = process.argv.includes('--apply');

const STALE_REGEX = /\b(717(?:,000|K)?\+?|\b720K\+?|145K\+?|226K\+?|322\b|320\+|380\+|24,896|24896)\b/gi;

function formatStat(n) {
  if (n >= 1_000_000) return `${(Math.floor(n / 100_000) / 10).toFixed(1)}M+`;
  if (n >= 100_000) return `${Math.floor(n / 10_000) * 10}K+`;
  if (n >= 1_000) return `${Math.floor(n / 1_000).toLocaleString('en-US')}K+`;
  return String(n);
}

async function main() {
  console.log(`[cleanup-hardcoded-stats] Mode: ${apply ? 'APPLY' : 'DRY RUN'}`);

  const [totalProducts, mfrRows] = await Promise.all([
    prisma.product.count({ where: { duplicateOfId: null, catalogState: 'active' } }),
    prisma.$queryRawUnsafe(`
      SELECT COUNT(*)::int AS cnt
      FROM "Manufacturer" m
      INNER JOIN (
        SELECT DISTINCT "manufacturer" FROM "Product"
        WHERE "duplicateOfId" IS NULL AND "catalogState" = 'active'
      ) p ON p."manufacturer" = m.name
    `),
  ]);
  const totalLabel = formatStat(totalProducts);
  const mfrLabel = `${mfrRows?.[0]?.cnt || 275}`;
  console.log(`[cleanup-hardcoded-stats] Live totals: products=${totalProducts.toLocaleString()} (${totalLabel}), manufacturers=${mfrLabel}`);

  // 1. Categories
  const categories = await prisma.category.findMany({
    select: { id: true, slug: true, name: true, seoDesc: true },
  });
  let catHits = 0;
  for (const cat of categories) {
    if (!cat.seoDesc || !STALE_REGEX.test(cat.seoDesc)) continue;
    STALE_REGEX.lastIndex = 0;
    catHits++;
    const liveCount = await prisma.product.count({
      where: { categoryId: cat.id, duplicateOfId: null, catalogState: 'active' },
    });
    const updated = cat.seoDesc
      .replace(/\b24,896\b/g, liveCount.toLocaleString('en-US'))
      .replace(/\b(?:717(?:,000|K)?\+?|720K\+?)\b/gi, totalLabel)
      .replace(/\b(?:322|320\+|380\+)\b/g, mfrLabel);
    console.log(`  [Category] /category/${cat.slug}:`);
    console.log(`    OLD: ${cat.seoDesc}`);
    console.log(`    NEW: ${updated}`);
    if (apply && updated !== cat.seoDesc) {
      await prisma.category.update({ where: { id: cat.id }, data: { seoDesc: updated } });
    }
  }

  // 2. BlogPosts
  const posts = await prisma.blogPost.findMany({
    select: { id: true, slug: true, content: true, seoDesc: true, excerpt: true },
  });
  let postHits = 0;
  for (const post of posts) {
    const fields = ['content', 'seoDesc', 'excerpt'];
    const updates = {};
    for (const f of fields) {
      const val = post[f];
      if (!val || !STALE_REGEX.test(val)) continue;
      STALE_REGEX.lastIndex = 0;
      const next = val
        .replace(/\b(?:717(?:,000|K)?\+?|720K\+?)\b/gi, totalLabel)
        .replace(/\b(?:322|320\+|380\+)\b(?=\s+(?:manufacturers?|brands?|OEMs?|suppliers?))/gi, mfrLabel);
      if (next !== val) updates[f] = next;
    }
    if (Object.keys(updates).length > 0) {
      postHits++;
      console.log(`  [BlogPost] /blog/${post.slug}: matched fields [${Object.keys(updates).join(', ')}]`);
      if (apply) {
        await prisma.blogPost.update({ where: { id: post.id }, data: updates });
      }
    }
  }

  console.log(`[cleanup-hardcoded-stats] Done. Categories matched: ${catHits}, BlogPosts matched: ${postHits}.`);
}

main()
  .catch((err) => {
    console.error('[cleanup-hardcoded-stats] Error:', err);
    process.exitCode = 1;
  })
  .finally(async () => {
    await prisma.$disconnect();
  });
