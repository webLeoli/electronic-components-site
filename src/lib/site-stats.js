import { unstable_cache } from 'next/cache';
import prisma from './db.js';
import { isDistributorBrand } from './manufacturer-canonical.js';
import { FALLBACK_CATEGORIES } from './fallbacks.js';
import { formatInt } from './text.js';

/**
 * Unified rounding rule for public catalogue statistics (B1):
 *   - >= 1,000,000 -> floor to 0.1M+ (e.g. 1.2M+)
 *   - >= 100,000   -> floor to nearest 10K+ (e.g. 491,234 -> "490K+")
 *   - >= 1,000     -> floor to nearest 1K+  (e.g. 23,624 -> "23K+")
 *   - < 1,000      -> exact integer         (e.g. 275 -> "275")
 */
export function formatStatCount(value) {
  const n = Number(value);
  if (!Number.isFinite(n) || n <= 0) return '0';
  if (n >= 1_000_000) {
    return `${(Math.floor(n / 100_000) / 10).toFixed(1)}M+`;
  }
  if (n >= 100_000) {
    return `${Math.floor(n / 10_000) * 10}K+`;
  }
  if (n >= 1_000) {
    return `${Math.floor(n / 1_000).toLocaleString('en-US')}K+`;
  }
  return formatInt(n);
}

const FALLBACK_STATS = {
  totalProducts: 490000,
  totalManufacturers: 275,
  fpgaCount: 23000,
  cpldCount: 4000,
  rootCategories: FALLBACK_CATEGORIES,
  categoryCountsBySlug: {},
};

/**
 * Single cached source of truth for site-wide catalogue statistics (B1).
 * Counts active, non-duplicate products and non-distributor OEM manufacturers.
 */
export const getSiteStats = unstable_cache(
  async () => {
    try {
      const [allCategories, totalProducts, mfrRows] = await Promise.all([
        prisma.category.findMany({
          select: {
            id: true,
            name: true,
            slug: true,
            icon: true,
            parentId: true,
            sortOrder: true,
            _count: {
              select: {
                products: {
                  where: { duplicateOfId: null, catalogState: 'active' },
                },
              },
            },
          },
        }),
        prisma.product.count({
          where: { duplicateOfId: null, catalogState: 'active' },
        }),
        prisma.$queryRawUnsafe(`
          SELECT m.name
          FROM "Manufacturer" m
          INNER JOIN (
            SELECT DISTINCT "manufacturer"
            FROM "Product"
            WHERE "duplicateOfId" IS NULL AND "catalogState" = 'active'
          ) p ON p."manufacturer" = m.name
        `),
      ]);

      const totalManufacturers = (mfrRows || []).filter(m => !isDistributorBrand(m.name)).length;

      const byParent = new Map();
      const catById = new Map();
      for (const cat of allCategories) {
        catById.set(cat.id, cat);
        const pid = cat.parentId || '__root__';
        if (!byParent.has(pid)) byParent.set(pid, []);
        byParent.get(pid).push(cat);
      }

      const sumCache = new Map();
      function sumProducts(catId) {
        if (sumCache.has(catId)) return sumCache.get(catId);
        const cat = catById.get(catId);
        let total = cat?._count?.products || 0;
        for (const child of byParent.get(catId) || []) {
          total += sumProducts(child.id);
        }
        sumCache.set(catId, total);
        return total;
      }

      const categoryCountsBySlug = {};
      for (const cat of allCategories) {
        categoryCountsBySlug[cat.slug] = sumProducts(cat.id);
      }

      const rootCategories = (byParent.get('__root__') || [])
        .sort((a, b) => (a.sortOrder ?? 99) - (b.sortOrder ?? 99))
        .slice(0, 12)
        .map(cat => ({
          name: cat.name,
          slug: cat.slug,
          icon: cat.icon,
          _count: { products: sumProducts(cat.id) },
        }));

      return {
        totalProducts: totalProducts || FALLBACK_STATS.totalProducts,
        totalManufacturers: totalManufacturers || FALLBACK_STATS.totalManufacturers,
        fpgaCount: categoryCountsBySlug.fpgas || FALLBACK_STATS.fpgaCount,
        cpldCount: categoryCountsBySlug.cplds || FALLBACK_STATS.cpldCount,
        rootCategories: rootCategories.length > 0 ? rootCategories : FALLBACK_CATEGORIES,
        categoryCountsBySlug,
      };
    } catch (e) {
      console.error('[site-stats] Failed to fetch catalogue stats:', e.message);
      return FALLBACK_STATS;
    }
  },
  ['site-stats-v1'],
  { revalidate: 3600, tags: ['site-stats', 'homepage'] }
);
