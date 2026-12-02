import { comparisons } from '@/data/stratix-comparisons';
import prisma from '@/lib/db';
import { productPath, SITE_URL } from '@/lib/seo';
import { TIERS } from '@/lib/quality-score';
import { getFpgaSeries } from '@/lib/fpga-growth';
import { getAllBaseDevices } from '@/lib/fpga-base-devices';
import { getLiveSubsystems } from '@/lib/robotics-growth';
import { isDistributorBrand } from '@/lib/manufacturer-canonical';

const MAX_URLS_PER_SITEMAP = 50000;
const PRODUCTS_PER_SITEMAP = 50000;
// NULL means "no experiment decision": preserve the established indexable
// behaviour. Explicit false is the treatment group's sitemap-only exclusion.
const SITEMAP_PRODUCT_WHERE = {
  catalogState: 'active',
  duplicateOfId: null,
  indexable: true,
  AND: [
    { OR: [{ indexOverride: null }, { indexOverride: true }] },
    { OR: [{ sitemapEligible: null }, { sitemapEligible: true }] },
  ],
};
// Bump this whenever static-page content meaningfully changes (new pages added,
// sitewide nav/layout changes). A stale value makes new URLs enter the sitemap
// with a lastmod predating their existence, which teaches crawlers to distrust
// the field sitewide.
const COMPARISONS_UPDATED_AT = '2026-11-19T16:00:00.000Z';
const STATIC_CONTENT_DATE = '2026-12-01T14:00:00.000Z';

const STATIC_PAGES = [
  { path: '', changeFrequency: 'daily', priority: 1.0 },
  { path: '/category', changeFrequency: 'weekly', priority: 0.9 },
  { path: '/fpga-sourcing', changeFrequency: 'weekly', priority: 0.95 },
  { path: '/series/altera-stratix-v', changeFrequency: 'monthly', priority: 0.9 },
  { path: '/robotics-sourcing', changeFrequency: 'weekly', priority: 0.9 },
  { path: '/manufacturers', changeFrequency: 'weekly', priority: 0.8 },
  { path: '/tools', changeFrequency: 'monthly', priority: 0.6 },
  { path: '/tools/fpga-part-number-decoder', changeFrequency: 'monthly', priority: 0.7 },
  { path: '/blog', changeFrequency: 'weekly', priority: 0.7 },
  { path: '/about', changeFrequency: 'monthly', priority: 0.5 },
  { path: '/contact', changeFrequency: 'monthly', priority: 0.5 },
  { path: '/quality', changeFrequency: 'monthly', priority: 0.5 },
  { path: '/shipping', changeFrequency: 'monthly', priority: 0.5 },
];

function toIsoDate(value, fallback = STATIC_CONTENT_DATE) {
  if (value == null) return fallback;
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return fallback;
  return date.toISOString();
}

function normalizeSitemapId(id) {
  return String(id || '').replace(/\.xml$/i, '');
}

function getProductSitemapCount(productCount) {
  return Math.ceil(productCount / PRODUCTS_PER_SITEMAP);
}

// Catalogue aggregates can stay cached while the small blog index changes independently.
export async function getCatalogSitemaps() {
  const [productCount, customCount, categoryLastMod, manufacturerLastMod, productLastMod] =
    await Promise.all([
      getSitemapEligibleProductCount(),
      getCustomUrlCount(),
      getLatestDate('category'),
      getLatestDate('manufacturer'),
      getLatestDate('product'),
    ]);

  const sitemaps = [
    { id: 'static', lastModified: [STATIC_CONTENT_DATE, COMPARISONS_UPDATED_AT].sort().at(-1) },
    { id: 'categories', lastModified: categoryLastMod },
    { id: 'manufacturers', lastModified: manufacturerLastMod },
  ];

  if (customCount > 0) {
    sitemaps.push({ id: 'custom', lastModified: STATIC_CONTENT_DATE });
  }

  const productSitemapCount = getProductSitemapCount(productCount);
  for (let i = 1; i <= productSitemapCount; i++) {
    sitemaps.push({ id: `products-${i}`, lastModified: productLastMod });
  }

  return sitemaps;
}

export async function getBlogSitemapInfo() {
  const latest = await prisma.blogPost.findFirst({
    where: { status: 'published' },
    orderBy: { updatedAt: 'desc' },
    select: { updatedAt: true },
  });
  return { id: 'blog', lastModified: latest?.updatedAt?.toISOString() };
}

export async function getSitemapEntries(id) {
  const normalizedId = normalizeSitemapId(id);

  switch (normalizedId) {
    case 'static':
      return getStaticPages();
    case 'categories':
      return getCategoryPages();
    case 'manufacturers':
      return getManufacturerPages();
    case 'blog':
      return getBlogPages();
    case 'custom':
      return getCustomPages();
    default: {
      const match = normalizedId.match(/^products-(\d+)$/);
      if (!match) return [];

      const batchIndex = Number.parseInt(match[1], 10) - 1;
      return getProductPages(batchIndex);
    }
  }
}

export async function getSitemapSummary() {
  const [totalProducts, indexableProducts, submittedProducts, customUrlCount] = await Promise.all([
    safeProductCount({}),
    safeProductCount({ indexable: true }),
    getSitemapEligibleProductCount(),
    getCustomUrlCount(),
  ]);
  const productSitemaps = getProductSitemapCount(submittedProducts);

  return {
    totalProducts,
    indexableProducts,
    submittedProducts,
    excludedProducts: Math.max(0, totalProducts - indexableProducts),
    productsPerSitemap: PRODUCTS_PER_SITEMAP,
    maxUrlsPerSitemap: MAX_URLS_PER_SITEMAP,
    productSitemaps,
    staticSitemaps: 4 + (customUrlCount > 0 ? 1 : 0),
    customUrlCount,
    totalSitemaps: 4 + (customUrlCount > 0 ? 1 : 0) + productSitemaps,
  };
}

function getStaticPages() {
  const fpgaSeriesPages = getFpgaSeries().map(series => ({
    path: `/fpga-sourcing/${series.slug}`,
    changeFrequency: 'weekly',
    priority: 0.85,
  }));
  const roboticsSubsystemPages = getLiveSubsystems().map(subsystem => ({
    path: `/robotics-sourcing/${subsystem.slug}`,
    changeFrequency: 'weekly',
    priority: 0.8,
  }));

  const comparisonPages = comparisons.map(({ slug }) => ({
    path: '/compare/' + slug,
    lastModified: COMPARISONS_UPDATED_AT,
    changeFrequency: 'monthly',
    priority: 0.7,
  }));
  const baseDevicePages = getAllBaseDevices().map(device => ({
    path: `/fpga/${device.slug}`,
    lastModified: STATIC_CONTENT_DATE,
    changeFrequency: 'weekly',
    priority: 0.8,
  }));
  return [...STATIC_PAGES, ...fpgaSeriesPages, ...roboticsSubsystemPages, ...comparisonPages, ...baseDevicePages].map(page => ({
    url: `${SITE_URL}${page.path}`,
    lastModified: page.lastModified || STATIC_CONTENT_DATE,
    changeFrequency: page.changeFrequency,
    priority: page.priority,
  }));
}

async function getCategoryPages() {
  const allCategories = await prisma.category.findMany({
    select: { id: true, slug: true, parentId: true },
    orderBy: [{ parentId: 'asc' }, { sortOrder: 'asc' }, { name: 'asc' }],
  });

  // Drop leaf categories that hold no active non-duplicate products, and only
  // keep branch categories that have at least one populated descendant.
  const withProducts = new Set(
    (await prisma.$queryRaw`
      SELECT DISTINCT "categoryId" FROM "Product" WHERE "categoryId" IS NOT NULL AND "duplicateOfId" IS NULL AND "catalogState" = 'active' AND "indexable" = true
    `).map(row => row.categoryId),
  );
  const childrenByParent = new Map();
  for (const c of allCategories) {
    if (c.parentId) {
      if (!childrenByParent.has(c.parentId)) childrenByParent.set(c.parentId, []);
      childrenByParent.get(c.parentId).push(c.id);
    }
  }
  const hasPopulatedBranch = (id) => {
    if (withProducts.has(id)) return true;
    return (childrenByParent.get(id) || []).some(hasPopulatedBranch);
  };
  const categories = allCategories.filter(c => hasPopulatedBranch(c.id));

  const categoryDates = await getCategoryLastModDates();
  const propagatedDates = new Map(categoryDates);
  const getBranchLastMod = (id) => {
    let best = propagatedDates.get(id) || null;
    for (const childId of childrenByParent.get(id) || []) {
      const childDate = getBranchLastMod(childId);
      if (childDate && (!best || childDate > best)) best = childDate;
    }
    if (best) propagatedDates.set(id, best);
    return best;
  };
  for (const c of categories) {
    if (!c.parentId) getBranchLastMod(c.id);
  }
  const categoryById = new Map(allCategories.map(category => [category.id, category]));

  return categories.map(category => {
    let priority = 0.8;
    if (!category.parentId) {
      priority = 0.9;
    } else {
      const parent = categoryById.get(category.parentId);
      priority = parent && !parent.parentId ? 0.85 : 0.8;
    }

    return {
      url: `${SITE_URL}/category/${category.slug}`,
      lastModified: propagatedDates.get(category.id) || categoryDates.get(category.id) || STATIC_CONTENT_DATE,
      changeFrequency: 'weekly',
      priority,
    };
  });
}

async function getManufacturerPages() {
  // Exclude zero-product, zero-indexable (noindex), and distributor reseller hubs
  // so /sitemaps/manufacturers.xml never submits noindex URLs.
  const [manufacturers, manufacturerDates] = await Promise.all([
    prisma.manufacturer.findMany({
      select: { slug: true, name: true },
      orderBy: { name: 'asc' },
    }),
    getManufacturerLastModDates(),
  ]);
  const withProducts = await prisma.$queryRawUnsafe(
    `SELECT DISTINCT "manufacturer" FROM "Product" WHERE "duplicateOfId" IS NULL AND "catalogState" = 'active' AND "indexable" = true`
  );
  const populated = new Set(withProducts.map(row => row.manufacturer));

  return manufacturers.filter(m => populated.has(m.name) && !isDistributorBrand(m.name)).map(manufacturer => ({
    url: `${SITE_URL}/manufacturer/${manufacturer.slug}`,
    lastModified: manufacturerDates.get(manufacturer.name) || STATIC_CONTENT_DATE,
    changeFrequency: 'weekly',
    priority: 0.7,
  }));
}

async function getBlogPages() {
  const posts = await prisma.blogPost.findMany({
    where: { status: 'published' },
    select: { slug: true, updatedAt: true, publishedAt: true },
    orderBy: [{ publishedAt: 'desc' }, { id: 'desc' }],
  });

  return posts.map(post => ({
    url: `${SITE_URL}/blog/${post.slug}`,
    lastModified: toIsoDate(post.updatedAt || post.publishedAt),
    changeFrequency: 'monthly',
    priority: 0.6,
  }));
}

async function getCustomPages() {
  const paths = await getCustomUrlPaths();

  return paths.map(path => ({
    url: path.startsWith('http') ? path : `${SITE_URL}${path}`,
    lastModified: STATIC_CONTENT_DATE,
    changeFrequency: 'monthly',
    priority: 0.5,
  }));
}

async function getProductPages(batchIndex) {
  if (!Number.isInteger(batchIndex) || batchIndex < 0) return [];
  const offset = batchIndex * PRODUCTS_PER_SITEMAP;
  if (!Number.isSafeInteger(offset)) return [];
  const products = await prisma.$queryRaw`
    SELECT p."partNumber", p.manufacturer, p."contentUpdatedAt", p."createdAt", p."qualityScore", p."isProgrammableLogic", p."seoClicks"
    FROM "Product" p
    WHERE p."catalogState" = 'active' AND p."duplicateOfId" IS NULL AND p.indexable = true
      AND p."indexOverride" IS DISTINCT FROM false
      AND p."sitemapEligible" IS DISTINCT FROM false
    ORDER BY
      CASE
        WHEN COALESCE(p."seoClicks", 0) > 0 THEN 0
        WHEN p."isProgrammableLogic" = true THEN 1
        WHEN p.datasheet IS NOT NULL AND p.datasheet <> '' THEN 2
        WHEN COALESCE(p."seoImpressions", 0) >= 5 THEN 3
        ELSE 4
      END ASC,
      p."qualityScore" DESC,
      p.id ASC
    LIMIT ${PRODUCTS_PER_SITEMAP} OFFSET ${offset}
  `;

  return products.map(product => {
    const isHighPriority = (Boolean(product.isProgrammableLogic) && product.qualityScore >= TIERS.gold.min) || (product.seoClicks || 0) > 0;
    return {
      url: `${SITE_URL}${productPath(product.partNumber, product.manufacturer)}`,
      lastModified: toIsoDate(product.contentUpdatedAt || product.createdAt),
      // Gold-tier programmable-logic pages and proven demand SKUs get the higher crawl hint,
      // preventing stale minPrice-inflated Tier 4 commodity scores from distorting hints.
      changeFrequency: isHighPriority ? 'weekly' : 'monthly',
      priority: isHighPriority ? 0.8 : 0.6,
    };
  });
}

async function getSitemapEligibleProductCount() {
  // This count defines which product shards are advertised. A transient DB
  // failure must propagate so the route returns a retryable 503; returning 0
  // here would cache a sitemap index that silently drops every product shard.
  return prisma.product.count({ where: SITEMAP_PRODUCT_WHERE });
}

async function safeProductCount(where) {
  try {
    return await prisma.product.count({ where });
  } catch {
    return 0;
  }
}

async function getCustomUrlCount() {
  const paths = await getCustomUrlPaths();
  return paths.length;
}

async function getCustomUrlPaths() {
  const setting = await prisma.adminSetting.findUnique({
    where: { key: 'sitemap_urls' },
    select: { value: true },
  });

  return parseCustomUrlPaths(setting?.value || '');
}

function parseCustomUrlPaths(value) {
  const seen = new Set();
  const siteOrigin = new URL(SITE_URL).origin;

  return String(value)
    .split(/\r?\n/)
    .map(line => line.trim())
    .filter(line => line && !line.startsWith('#'))
    .map(line => {
      if (line.startsWith('http://') || line.startsWith('https://')) {
        try {
          const url = new URL(line);
          return url.origin === siteOrigin ? url.toString() : '';
        } catch {
          return '';
        }
      }

      return line.startsWith('/') ? line : '';
    })
    .filter(path => {
      if (!path || seen.has(path)) return false;
      seen.add(path);
      return true;
    });
}

async function getLatestDate(type) {
  try {
    switch (type) {
      // All three product-derived cases read contentUpdatedAt, not updatedAt:
      // a housekeeping rescore must not advance any sitemap's lastmod.
      case 'product': {
        const latest = await prisma.product.findFirst({
          where: { indexable: true, contentUpdatedAt: { not: null } },
          orderBy: { contentUpdatedAt: 'desc' },
          select: { contentUpdatedAt: true },
        });
        return toIsoDate(latest?.contentUpdatedAt);
      }
      case 'category': {
        const latest = await prisma.product.findFirst({
          where: { indexable: true, categoryId: { not: null }, contentUpdatedAt: { not: null } },
          orderBy: { contentUpdatedAt: 'desc' },
          select: { contentUpdatedAt: true },
        });
        return toIsoDate(latest?.contentUpdatedAt);
      }
      case 'manufacturer': {
        const latest = await prisma.product.findFirst({
          where: { indexable: true, contentUpdatedAt: { not: null } },
          orderBy: { contentUpdatedAt: 'desc' },
          select: { contentUpdatedAt: true },
        });
        return toIsoDate(latest?.contentUpdatedAt);
      }
      default:
        return STATIC_CONTENT_DATE;
    }
  } catch {
    return STATIC_CONTENT_DATE;
  }
}

async function getCategoryLastModDates() {
  const dates = new Map();

  try {
    const results = await prisma.$queryRaw`
      SELECT "categoryId", MAX("contentUpdatedAt") as "lastModified"
      FROM "Product"
      WHERE "indexable" = true AND "categoryId" IS NOT NULL
      GROUP BY "categoryId"
    `;

    for (const row of results) {
      dates.set(row.categoryId, toIsoDate(row.lastModified));
    }
  } catch {}

  return dates;
}

async function getManufacturerLastModDates() {
  const dates = new Map();

  try {
    const results = await prisma.$queryRaw`
      SELECT "manufacturer", MAX("contentUpdatedAt") as "lastModified"
      FROM "Product"
      WHERE "indexable" = true AND "manufacturer" IS NOT NULL AND "manufacturer" != ''
      GROUP BY "manufacturer"
    `;

    for (const row of results) {
      dates.set(row.manufacturer, toIsoDate(row.lastModified));
    }
  } catch {}

  return dates;
}

export {
  MAX_URLS_PER_SITEMAP,
  PRODUCTS_PER_SITEMAP,
  STATIC_CONTENT_DATE,
  normalizeSitemapId,
};
