import { cache } from 'react';
import { unstable_cache } from 'next/cache';
import prisma from '@/lib/db';
import { generateCategoryMeta, productPath, SITE_URL, SITE_NAME, hasConfirmedStock, getAvailabilityText } from '@/lib/seo';
import Link from 'next/link';
import { notFound, permanentRedirect } from 'next/navigation';
import AddToRfqButton from '@/components/AddToRfqButton';
import CategoryFilters from '@/components/CategoryFilters';
import CategoryIcon from '@/components/CategoryIcon';
import { ProductIcon } from '@/components/ProductImage';
import { FALLBACK_CATEGORIES } from '@/lib/fallbacks';
import { STATUS_KEYS, getStatusInfo, isKnownStatus } from '@/lib/product-status';
import { CATEGORY_MAX_PAGES, buildPageList, parseListingPage } from '@/lib/pagination';
import { formatInt } from '@/lib/text';
import { formatListingDescription } from '@/lib/catalog-policy';
import { getContextualGuides } from '@/lib/editorial-guides';

// Dynamic by inference (reads searchParams for pagination/filters); the
// heavy data queries are cached below.
export const revalidate = 3600;

// ----------------------------------------------------------------------------
// Category fetch: 2026-05-17 rewrite
//
// The previous implementation used a single `prisma.category.findUnique` with
// nested `include` + `_count` over children + grandchildren. On large L1s
// (embedded with 15 descendants) this produced ~12 seconds of database work
// because Prisma issued a separate SQL per `_count` and the nested LATERALs
// got expensive.
//
// New approach: one recursive CTE pulls every descendant + its direct product
// count in a single round trip (≤500ms even on the worst L1). We then rebuild
// the same tree shape the renderer already expects (`category.children[].children[]`
// with `_count.products`), so the rest of page.js is unchanged.
// ----------------------------------------------------------------------------
async function fetchCategoryTreeRaw(categorySlug) {
  const root = await prisma.category.findUnique({
    where: { slug: categorySlug },
    include: { parent: { include: { parent: true } } },
  });
  if (!root) return null;

  const rows = await prisma.$queryRawUnsafe(
    `
    WITH RECURSIVE cat_tree AS (
      SELECT id, name, slug, "parentId", "sortOrder", icon, "seoTitle", "seoDesc", 1 AS depth
      FROM "Category"
      WHERE "parentId" = $1
      UNION ALL
      SELECT c.id, c.name, c.slug, c."parentId", c."sortOrder", c.icon, c."seoTitle", c."seoDesc", t.depth + 1
      FROM "Category" c
      INNER JOIN cat_tree t ON c."parentId" = t.id
      WHERE t.depth < 3
    )
    SELECT t.id, t.name, t.slug, t."parentId", t."sortOrder", t.icon, t.depth,
           COALESCE(p.cnt, 0)::int AS direct_product_count
    FROM cat_tree t
    LEFT JOIN (
      SELECT "categoryId", COUNT(*)::int AS cnt
      FROM "Product"
      WHERE "categoryId" IN (SELECT id FROM cat_tree)
        AND "duplicateOfId" IS NULL AND "catalogState" = 'active'
      GROUP BY "categoryId"
    ) p ON p."categoryId" = t.id
    ORDER BY t.depth, t."sortOrder" NULLS LAST, t.name
    `,
    root.id,
  );

  // Group rows by parentId so we can attach children to their parent.
  const byParent = new Map();
  for (const r of rows) {
    const parentKey = r.parentId;
    if (!byParent.has(parentKey)) byParent.set(parentKey, []);
    byParent.get(parentKey).push({
      id: r.id,
      name: r.name,
      slug: r.slug,
      parentId: r.parentId,
      sortOrder: r.sortOrder,
      icon: r.icon,
      _count: { products: r.direct_product_count },
      children: [], // filled below
    });
  }

  // Attach grandchildren onto each L2 child.
  const attachChildrenOf = (catId) => {
    const direct = byParent.get(catId) || [];
    for (const c of direct) {
      c.children = byParent.get(c.id) || [];
    }
    return direct;
  };

  root._count = {
    products: await prisma.product.count({
      where: { categoryId: root.id, duplicateOfId: null, catalogState: 'active' },
    }),
  };
  root.children = attachChildrenOf(root.id);
  return root;
}

// Cross-request cache so cold-start cost is amortised over many users.
//
// 300s → 1h (2026-08-15). The tree and its per-child counts only change on a
// bulk import, but the timer was the ONLY refresh mechanism — nothing called
// revalidateTag — so it had to stay short. Measured cost of a miss on the
// largest L1: the tree-with-counts query is 0.9-2.5s and /category/embedded
// answers in 5.5s cold against 61ms warm. At 300s a crawler working through the
// catalogue hit that price twelve times an hour.
//
// The tags below are now purged deliberately: lib/revalidate.revalidateDataCaches(),
// exposed as POST /api/admin/revalidate { "dataCaches": true }. Run it after any
// bulk data change, or the page serves the previous import's numbers for an hour.
const fetchCategoryCached = (categorySlug) => unstable_cache(
  () => fetchCategoryTreeRaw(categorySlug),
  ['category-tree-v6', categorySlug],
  { revalidate: 3600, tags: ['category-tree', `category-tree:${categorySlug}`] },
)();

// React cache() so generateMetadata + Page in the same request share one fetch.
const getCategory = cache(fetchCategoryCached);

// Same cached treatment, and the same 300s → 1h reasoning, for the product
// count: ~0.9s on embedded's 14-category IN-list even after the table was
// compacted. The categoryIds list and filters are part of the cache key.
const getProductCountCached = (key, where) => unstable_cache(
  () => prisma.product.count({ where }),
  ['category-product-count-v2', key],
  { revalidate: 3600, tags: ['category-product-count', `category-product-count:${key}`] },
)();

const getCategoryStatusCountsCached = (key, categoryIds) => unstable_cache(
  async () => {
    const rows = await prisma.product.groupBy({
      by: ['status'],
      where: {
        categoryId: categoryIds.length === 1 ? categoryIds[0] : { in: categoryIds },
        duplicateOfId: null,
        catalogState: 'active',
      },
      _count: { _all: true },
    });
    const counts = {};
    for (const r of rows) {
      if (r.status) counts[r.status] = r._count._all;
    }
    return counts;
  },
  ['category-status-counts-v1', key],
  { revalidate: 3600, tags: ['category-product-count', `category-status-counts:${key}`] },
)();

export async function generateMetadata({ params, searchParams }) {
  const { slug } = await params;
  const sp = await searchParams;
  const page = parseListingPage(sp?.page, CATEGORY_MAX_PAGES);
  if (page === null) {
    return { title: 'Page Not Found', robots: { index: false, follow: false } };
  }
  const hasFacetParams = ['sort', 'order', 'status', 'mount', 'stock']
    .some(key => sp?.[key] !== undefined);
  // Multi-segment URLs 404 in the page component; don't emit real canonical
  // metadata for them here.
  if (slug && slug.length > 1) {
    return { title: 'Category Not Found', robots: { index: false, follow: false } };
  }
  const categorySlug = slug?.[slug.length - 1];
  if (!categorySlug) {
    if (page > 1 || hasFacetParams) {
      return { title: 'Page Not Found', robots: { index: false, follow: false } };
    }
    return {
      title: 'All Categories',
      description: `Browse all electronic component categories at ${SITE_NAME}. ICs, semiconductors, capacitors, resistors, connectors, and more.`,
      alternates: { canonical: `${SITE_URL}/category` },
      openGraph: {
        title: `All Electronic Component Categories | ${SITE_NAME}`,
        description: `Browse ICs, semiconductors, capacitors, resistors, connectors, sensors and more at ${SITE_NAME}.`,
        url: `${SITE_URL}/category`,
        siteName: SITE_NAME,
        type: 'website',
        images: [{ url: `${SITE_URL}/og-image.png`, width: 1200, height: 630, alt: `${SITE_NAME} Categories` }],
      },
      twitter: {
        card: 'summary_large_image',
        title: `All Electronic Component Categories | ${SITE_NAME}`,
        description: 'Browse ICs, semiconductors, capacitors, resistors, connectors, sensors and more.',
        images: [`${SITE_URL}/og-image.png`],
      },
    };
  }

  const normalizedSlug = categorySlug.toLowerCase();
  let category = await getCategory(normalizedSlug);

  if (!category) {
    const fallback = FALLBACK_CATEGORIES.find(c => c.slug === normalizedSlug);
    if (fallback) category = { ...fallback, id: 0, children: [] };
    else return { title: 'Category Not Found', robots: { index: false, follow: false } };
  }

  const metadata = generateCategoryMeta(category, { page });
  // Faceted/sorted pages are useful to people but are alternate views of the
  // same listing. Keep links followable while preventing each permutation from
  // becoming a competing search result. The canonical still points to the
  // matching unfiltered page (including its page number).
  if (hasFacetParams) {
    metadata.robots = { index: false, follow: true };
  } else if (category.id !== 0) {
    const categoryIds = [category.id];
    for (const child of (category.children || [])) {
      categoryIds.push(child.id);
      if (child.children) categoryIds.push(...child.children.map(gc => gc.id));
    }
    const categoryFilter = categoryIds.length === 1 ? categoryIds[0] : { in: categoryIds };
    const totalProducts = await getProductCountCached(
      JSON.stringify({ ids: categoryIds.slice().sort(), status: null, mount: null }),
      { categoryId: categoryFilter, duplicateOfId: null, catalogState: 'active' },
    );
    const totalPages = Math.ceil(totalProducts / ITEMS_PER_PAGE);
    if (page > 1 && page > totalPages) {
      return { title: 'Page Not Found', robots: { index: false, follow: false } };
    }
    if (totalProducts === 0 || page > 1) metadata.robots = { index: false, follow: true };
  }
  return metadata;
}

// Pagination config. The cap and the page-number strategy live in
// lib/pagination — see the note there on why 100 pages stranded 572,980
// products and why deep offsets are affordable on this sort path.
const ITEMS_PER_PAGE = 20;
const MAX_PAGES = CATEGORY_MAX_PAGES;
// Defaults are omitted from generated URLs — see buildUrl in <Pagination>.
const DEFAULT_SORT = 'partNumber';
const DEFAULT_ORDER = 'asc';

// Product list page, cached per unique (where, orderBy, page) combination.
// Args are JSON strings because unstable_cache keys on serialized arguments.
const CATEGORY_PRODUCT_SELECT = {
  partNumber: true, manufacturer: true, description: true, packageType: true,
  mountType: true, status: true, lifecycle: true, lifecycleConfidence: true, engineeringSample: true, minPrice: true, stock: true, moq: true,
  imageUrl: true, category: { select: { slug: true, name: true } },
};

const getCategoryProductList = unstable_cache(
  async (whereJson, orderByJson, page) => {
    const where = JSON.parse(whereJson);
    const orderBy = JSON.parse(orderByJson);
    const skip = (page - 1) * ITEMS_PER_PAGE;
    const inIds = where?.categoryId?.in;
    const isDefaultIndexableSort = Array.isArray(orderBy) && !where.status && !where.mountType;

    if (Array.isArray(inIds) && inIds.length > 1 && isDefaultIndexableSort && skip + ITEMS_PER_PAGE <= 500) {
      const limitPerCat = skip + ITEMS_PER_PAGE;
      const idRows = await prisma.$queryRawUnsafe(
        `SELECT p.id
         FROM unnest($1::int[]) AS cid
         CROSS JOIN LATERAL (
           SELECT id, "indexable", "partNumber"
           FROM "Product"
           WHERE "categoryId" = cid AND "duplicateOfId" IS NULL AND "catalogState" = 'active' AND "indexable" = true
           ORDER BY "indexable" DESC, "partNumber" ASC
           LIMIT $2
         ) p
         ORDER BY p."indexable" DESC, p."partNumber" ASC
         OFFSET $3 LIMIT $4`,
        inIds,
        limitPerCat,
        skip,
        ITEMS_PER_PAGE,
      );
      if (idRows.length === 0) return [];
      const orderedIds = idRows.map(r => r.id);
      const rows = await prisma.product.findMany({
        where: { id: { in: orderedIds } },
        select: { id: true, ...CATEGORY_PRODUCT_SELECT },
      });
      const byId = new Map(rows.map(r => [r.id, r]));
      return orderedIds.map(id => byId.get(id)).filter(Boolean);
    }

    return prisma.product.findMany({
      where,
      orderBy,
      skip,
      take: ITEMS_PER_PAGE,
      // Explicit select: without it every row drags along specs/datasheet
      // blobs (multi-KB JSON) that the table renderer never reads.
      select: CATEGORY_PRODUCT_SELECT,
    });
  },
  ['category-product-list-v5'],
  { revalidate: 300, tags: ['categories'] }
);

export default async function CategoryPage({ params, searchParams }) {
  const { slug } = await params;
  
  // Flat URL strategy: all categories at /category/[slug]
  // Reject any multi-segment URLs to enforce flat structure
  if (slug && slug.length > 1) notFound();

  const sp = await searchParams;
  // Reject invalid/deep offsets before any category or Product query. Do not
  // clamp them to the last valid page: that would serve duplicate content at
  // infinitely many URLs and still let bots repeatedly hit an expensive page.
  const page = parseListingPage(sp?.page, MAX_PAGES);
  if (page === null) notFound();
  const sort = sp?.sort || DEFAULT_SORT;
  const order = sp?.order || DEFAULT_ORDER;
  const statusFilter = sp?.status || '';
  const mountFilter = sp?.mount || '';

  // Reject unsupported values instead of silently rendering a canonical page
  // under unlimited attacker-controlled query strings (and cache keys).
  const validSorts = ['partNumber', 'manufacturer', 'minPrice', 'stock', 'status'];
  if (!validSorts.includes(sort)) notFound();
  if (!['asc', 'desc'].includes(order)) notFound();
  if (statusFilter && !isKnownStatus(statusFilter)) notFound();
  if (mountFilter && !['SMD', 'THT'].includes(mountFilter)) notFound();
  if (sp?.stock !== undefined) notFound();

  if ((!slug || slug.length === 0) && (page > 1 || ['sort', 'order', 'status', 'mount', 'stock']
    .some(key => sp?.[key] !== undefined))) notFound();

  // If no slug, show all categories
  if (!slug || slug.length === 0) {
    return <AllCategoriesPage />;
  }

  const categorySlug = slug[slug.length - 1];
  const lowerSlug = categorySlug.toLowerCase();
  if (categorySlug !== lowerSlug) {
    const canonicalCat = await getCategory(lowerSlug);
    if (canonicalCat) {
      permanentRedirect(`/category/${canonicalCat.slug}${page > 1 ? `?page=${page}` : ''}`);
    }
  }
  let category = await getCategory(categorySlug);

  if (!category) {
    const fallback = FALLBACK_CATEGORIES.find(c => c.slug === categorySlug);
    if (fallback) {
      // Create a mock category object to prevent 404 before DB is seeded
      category = { ...fallback, id: 0, children: [] };
    } else {
      notFound();
    }
  }

  // Flat URL — no hierarchy validation needed, slug uniqueness is enforced by DB

  // Get all descendant category IDs for product query
  // Collect all descendant IDs (L2 children + L3 grandchildren)
  const categoryIds = [category.id];
  if (category.children.length > 0) {
    for (const child of category.children) {
      categoryIds.push(child.id);
      // Also include grandchildren for L1 pages
      if (child.children) {
        categoryIds.push(...child.children.map(gc => gc.id));
      }
    }
  }

  // Build product where clause with optional filters.
  // duplicateOfId: null, catalogState: 'active' hides rows consolidated by scripts/dedupe-part-numbers.mjs
  // — without it the listing shows "74AHC132D,112" and "74AHC132D112" as two
  // products, and the second one's link immediately 301s back to the first.
  const categoryFilter = categoryIds.length === 1 ? categoryIds[0] : { in: categoryIds };
  const productWhere = { categoryId: categoryFilter, duplicateOfId: null, catalogState: 'active' };
  if (statusFilter && isKnownStatus(statusFilter)) {
    productWhere.status = statusFilter;
  }
  if (mountFilter) {
    productWhere.mountType = { contains: mountFilter, mode: 'insensitive' };
  }

  // Count total products. Cached for 5min — the count is the slowest single
  // query on large L1s (≥5s on embedded), and being off by a few rows during
  // the cache window has no visible effect (pagination math rounds anyway).
  const countCacheKey = JSON.stringify({
    ids: categoryIds.slice().sort(),
    status: statusFilter || null,
    mount:  mountFilter  || null,
  });
  const [totalProducts, statusCounts] = await Promise.all([
    getProductCountCached(countCacheKey, productWhere),
    category.id !== 0
      ? getCategoryStatusCountsCached(JSON.stringify(categoryIds.slice().sort()), categoryIds)
      : Promise.resolve({}),
  ]);
  const visibleStatusKeys = STATUS_KEYS.filter(s => (statusCounts[s] || 0) > 0 || statusFilter === s);

  // Validate against the actual count before requesting any deep offset
  const totalPages = Math.ceil(totalProducts / ITEMS_PER_PAGE);
  if (page > 1 && page > totalPages) notFound();

  // Build sort object — prioritize indexable SKUs on the default listing so
  // Page 1 and ItemList JSON-LD surface verified, indexable products first.
  const orderBy = (sort === DEFAULT_SORT && order === DEFAULT_ORDER)
    ? [{ indexable: 'desc' }, { partNumber: 'asc' }]
    : { [sort]: order };

  // Fetch products (cached 5 min per unique where/sort/page combination -
  // catalog data changes on batch imports, not per second, and crawlers hammer
  // paginated category listings)
  const products = await getCategoryProductList(
    JSON.stringify(productWhere),
    JSON.stringify(orderBy),
    page,
  );

  if (page > 1 && products.length === 0) notFound();

  // Breadcrumb — flat URLs, hierarchy expressed via breadcrumb trail
  const breadcrumbItems = [{ name: 'Home', url: '/' }, { name: 'Categories', url: '/category' }];
  if (category.parent?.parent) {
    breadcrumbItems.push({ name: category.parent.parent.name, url: `/category/${category.parent.parent.slug}` });
    breadcrumbItems.push({ name: category.parent.name, url: `/category/${category.parent.slug}` });
  } else if (category.parent) {
    breadcrumbItems.push({ name: category.parent.name, url: `/category/${category.parent.slug}` });
  }
  breadcrumbItems.push({ name: category.name });

  // JSON-LD BreadcrumbList for Google
  const breadcrumbJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: breadcrumbItems.map((item, i) => ({
      '@type': 'ListItem',
      position: i + 1,
      name: item.name,
      ...(item.url ? { item: `${SITE_URL}${item.url}` } : {}),
    })),
  };

  // JSON-LD ItemList for category products
  const itemListJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'ItemList',
    name: category.name,
    description: category.seoDesc || `${category.name} electronic components`,
    numberOfItems: totalProducts,
    itemListElement: products.slice(0, 10).map((p, i) => ({
      '@type': 'ListItem',
      position: i + 1,
      name: p.partNumber,
      url: `${SITE_URL}${productPath(p.partNumber, p.manufacturer)}`,
    })),
  };

  // JSON-LD CollectionPage — tells Google this is a curated product listing
  const collectionPageJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'CollectionPage',
    name: category.seoTitle || `${category.name} - Electronic Components`,
    description: category.seoDesc || `Browse ${category.name} electronic components at ${SITE_NAME}`,
    url: page > 1 ? `${SITE_URL}/category/${category.slug}?page=${page}` : `${SITE_URL}/category/${category.slug}`,
    mainEntity: {
      '@type': 'ItemList',
      numberOfItems: totalProducts,
    },
  };

  const categoryGuides = page === 1 && !statusFilter && !mountFilter
    ? getContextualGuides({
        categorySlug,
        parentCategorySlug: category.parent?.slug,
        categoryName: category.name,
        limit: 3,
      })
    : [];

  return (
    <div className="container" style={{ paddingTop: 'var(--space-lg)', paddingBottom: 'var(--space-3xl)' }}>
      {/* JSON-LD Structured Data */}
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(itemListJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(collectionPageJsonLd) }} />

      {/* Breadcrumb */}
      <nav className="breadcrumb" aria-label="Breadcrumb">
        {breadcrumbItems.map((item, i) => (
          <span key={i} style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-sm)' }}>
            {i > 0 && <span className="separator">›</span>}
            {item.url && i < breadcrumbItems.length -1 ? <Link href={item.url}>{item.name}</Link> : <span style={{ color: 'var(--color-text-primary)' }}>{item.name}</span>}
          </span>
        ))}
      </nav>

      <div className="category-page-layout">
        {/* Sidebar */}
        <CategoryFilters>
          {/* Subcategories — flat URL links */}
          {category.children.length > 0 && (
            <div className="filter-section">
              <h3 className="filter-title">Subcategories</h3>
              <div className="filter-list">
                {category.children.filter(child => {
                  const cnt = (child._count?.products || 0)
                    + (child.children || []).reduce((sum, gc) => sum + (gc._count?.products || 0), 0);
                  return cnt > 0;
                }).map(child => {
                  // Recursive sum: L2 count = direct products + all L3 children products
                  const totalProducts = (child._count?.products || 0)
                    + (child.children || []).reduce((sum, gc) => sum + (gc._count?.products || 0), 0);
                  return (
                  <Link key={child.slug} href={`/category/${child.slug}`} prefetch={false} className="filter-item" style={{ display: 'flex', alignItems: 'center', gap: '8px', justifyContent: 'space-between' }}>
                    <span style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <CategoryIcon slug={child.slug} size={20} variant="badge" />
                      <span>{child.name}</span>
                    </span>
                    {totalProducts > 0 && (
                      <span style={{ fontSize: '11px', color: 'var(--color-text-muted)', fontWeight: 500 }}>
                        {formatInt(totalProducts)}
                      </span>
                    )}
                  </Link>
                  );
                })}
              </div>
            </div>
          )}

          {/* Parent / Sibling nav */}
          {category.parent && (
            <div className="filter-section">
              <h3 className="filter-title">
                <Link href={`/category/${category.parent.slug}`} prefetch={false} style={{ color: 'inherit' }}>
                  ← {category.parent.name}
                </Link>
              </h3>
            </div>
          )}

          {/* Quick Filters — preserve sort/order when applying filters; hide 0-count options (B5) */}
          {visibleStatusKeys.length > 0 && (
          <div className="filter-section">
            <h3 className="filter-title">Lifecycle Status</h3>
            <div className="filter-list">
              {visibleStatusKeys.map(s => {
                const params = new URLSearchParams({ status: s });
                if (mountFilter) params.set('mount', mountFilter);
                if (sort !== DEFAULT_SORT) params.set('sort', sort);
                if (order !== DEFAULT_ORDER) params.set('order', order);
                const info = getStatusInfo(s);
                return (
                  <Link key={s} href={`/category/${categorySlug}?${params}`} prefetch={false} rel="nofollow" className={`filter-item ${statusFilter === s ? 'active' : ''}`}>
                    <span className={`badge ${info.badgeClass}`} style={{ marginRight: '6px' }}>●</span> {info.label}
                  </Link>
                );
              })}
            </div>
          </div>
          )}

          <div className="filter-section">
            <h3 className="filter-title">Mount Type</h3>
            <div className="filter-list">
              {['SMD', 'THT'].map(m => {
                const params = new URLSearchParams({ mount: m });
                if (statusFilter) params.set('status', statusFilter);
                if (sort !== DEFAULT_SORT) params.set('sort', sort);
                if (order !== DEFAULT_ORDER) params.set('order', order);
                return (
                  <Link key={m} href={`/category/${categorySlug}?${params}`} prefetch={false} rel="nofollow" className={`filter-item ${mountFilter === m ? 'active' : ''}`}>
                    {m === 'SMD' ? 'SMD' : 'Through-Hole'}
                  </Link>
                );
              })}
            </div>
          </div>

          {(statusFilter || mountFilter) && (
            <div className="filter-section">
              <Link href={`/category/${categorySlug}`} prefetch={false} className="btn btn-secondary btn-sm" style={{ width: '100%', textAlign: 'center' }}>
                ✕ Clear All Filters
              </Link>
            </div>
          )}
        </CategoryFilters>

        {/* Main Content */}
        <div className="category-main">
          <div className="category-header-area">
            <div>
              <div className="eyebrow">Component category</div>
              <h1 style={{ fontSize: '28px', fontWeight: 800, display: 'flex', alignItems: 'center', gap: '12px' }}>
                <CategoryIcon slug={categorySlug} size={40} variant="card" />
                {category.name}
              </h1>
              <p style={{ color: 'var(--color-text-muted)', marginTop: '4px', fontSize: '14px' }}>
                {category.seoDesc || `Browse ${category.name} electronic components at ${SITE_NAME}.`}
              </p>
            </div>
            <div className="category-header-actions">
              <span style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>
                {formatInt(totalProducts)} products found
              </span>
              <Link href={`/rfq?category=${encodeURIComponent(category.name)}`} rel="nofollow" className="btn btn-primary btn-sm">
                Quote {category.name}
              </Link>
              <SortDropdown current={sort} order={order} slug={categorySlug} statusFilter={statusFilter} mountFilter={mountFilter} />
            </div>
          </div>

          {/* Products Table */}
          {products.length > 0 ? (
            <>
              <div className="table-wrapper">
                <table className="table catalog-table" role="table" id="category-products-table">
                  <thead>
                    <tr>
                      <th><SortLink field="partNumber" current={sort} order={order} slug={categorySlug} statusFilter={statusFilter} mountFilter={mountFilter}>Part Number</SortLink></th>
                      <th><SortLink field="manufacturer" current={sort} order={order} slug={categorySlug} statusFilter={statusFilter} mountFilter={mountFilter}>Manufacturer</SortLink></th>
                      <th>Description</th>
                      <th>Package</th>
                      <th><SortLink field="stock" current={sort} order={order} slug={categorySlug} statusFilter={statusFilter} mountFilter={mountFilter}>Stock</SortLink></th>
                      <th><SortLink field="minPrice" current={sort} order={order} slug={categorySlug} statusFilter={statusFilter} mountFilter={mountFilter}>Price</SortLink></th>
                      <th>MOQ</th>
                      <th>Status</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {products.map(product => (
                      <tr key={product.partNumber}>
                        <td data-label="Part" className="part-number">
                          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                            <ProductIcon product={product} size={28} />
                            <Link href={productPath(product.partNumber, product.manufacturer)}>{product.partNumber}</Link>
                          </div>
                        </td>
                        <td data-label="Manufacturer">{product.manufacturer}</td>
                        <td data-label="Description" style={{ maxWidth: '350px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {formatListingDescription(product)}
                        </td>
                        <td data-label="Package">{product.packageType || 'Check'}</td>
                        <td data-label="Availability">
                          <span className={hasConfirmedStock(product) ? 'text-success' : 'text-muted'}>
                            {getAvailabilityText(product)}
                          </span>
                        </td>
                        <td data-label="Price" style={{ fontWeight: 600 }}>
                          {'RFQ'}
                        </td>
                        <td data-label="MOQ">{product.moq || 1}</td>
                        <td data-label="Lifecycle">
                          <span className={`badge ${getStatusInfo(product.status, product).badgeClass}`}>
                            {getStatusInfo(product.status, product).short}
                          </span>
                        </td>
                        <td className="catalog-row-action">
                          <AddToRfqButton
                            partNumber={product.partNumber}
                            manufacturer={product.manufacturer}
                            variant="small"
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Pagination */}
              {totalPages > 1 && (
                <Pagination current={page} total={totalPages} slug={categorySlug} sort={sort} order={order} statusFilter={statusFilter} mountFilter={mountFilter} />
              )}
              {categoryGuides.length > 0 && (
                <section className="product-section" style={{ marginTop: 'var(--space-xl)' }}>
                  <h2 className="product-section-title">Engineering &amp; Sourcing Guides for {category.name}</h2>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 'var(--space-md)' }}>
                    {categoryGuides.map(guide => (
                      <Link key={guide.slug} href={`/blog/${guide.slug}`} className="card" style={{ padding: 'var(--space-md)', textDecoration: 'none' }}>
                        <div style={{ fontWeight: 600, color: 'var(--color-text-primary)', fontSize: '14px', lineHeight: 1.5 }}>{guide.title}</div>
                        <div style={{ fontSize: '12px', color: 'var(--color-accent)', marginTop: '6px' }}>Read sourcing guide →</div>
                      </Link>
                    ))}
                  </div>
                </section>
              )}
            </>
          ) : (
            <div className="empty-state">
              <div style={{ fontSize: '48px', marginBottom: 'var(--space-md)' }}>📦</div>
              <h3>No products found</h3>
              <p>No products in this category yet. Submit an RFQ and we&apos;ll source it for you.</p>
              <Link href="/rfq" className="btn btn-primary" style={{ marginTop: 'var(--space-md)' }}>Submit RFQ</Link>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// All Categories overview page — 3-level tree
async function AllCategoriesPage() {
  let categories = await prisma.category.findMany({
    where: { parentId: null },
    include: {
      children: {
        orderBy: { sortOrder: 'asc' },
        include: {
          _count: { select: { products: { where: { duplicateOfId: null, catalogState: 'active', indexable: true } } } },
          children: {
            orderBy: { sortOrder: 'asc' },
            include: { _count: { select: { products: { where: { duplicateOfId: null, catalogState: 'active', indexable: true } } } } },
          },
        },
      },
      _count: { select: { products: { where: { duplicateOfId: null, catalogState: 'active', indexable: true } } } },
    },
    orderBy: { sortOrder: 'asc' },
  });

  if (categories.length === 0) {
    categories = FALLBACK_CATEGORIES.map(c => ({ ...c, children: [], _count: c._count || { products: 0 } }));
  }

  // Calculate total products per L1 (sum of all descendants)
  const getTotalProducts = (cat) => {
    let total = cat._count?.products || 0;
    if (cat.children) {
      for (const child of cat.children) {
        total += getTotalProducts(child);
      }
    }
    return total;
  };

  return (
    <div className="container" style={{ paddingTop: 'var(--space-xl)', paddingBottom: 'var(--space-3xl)' }}>
      <h1 style={{ fontSize: '32px', fontWeight: 800, marginBottom: 'var(--space-sm)' }}>All Categories</h1>
      <p style={{ color: 'var(--color-text-muted)', marginBottom: 'var(--space-2xl)', fontSize: '15px' }}>
        Browse our complete catalog of integrated circuits and electronic components
      </p>

      <div className="all-categories-grid">
        {categories.filter(cat => getTotalProducts(cat) > 0).map(cat => {
          const totalProducts = getTotalProducts(cat);
          return (
            <div key={cat.slug} className="card all-cat-card">
              <Link href={`/category/${cat.slug}`} prefetch={false} className="all-cat-header">
                <span style={{ width: '42px', height: '42px' }}><CategoryIcon slug={cat.slug} size={42} variant="card" /></span>
                <div>
                  <h2 style={{ fontSize: '18px', fontWeight: 700 }}>{cat.name}</h2>
                  <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>{formatInt(totalProducts)} products</span>
                </div>
              </Link>
              {cat.children.length > 0 && (
                <div className="all-cat-children">
                  {cat.children.filter(child => getTotalProducts(child) > 0).map(child => (
                    <Link key={child.slug} href={`/category/${child.slug}`} prefetch={false} className="all-cat-child-link">
                      {child.name}
                    </Link>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// Sort link component — preserves active filters
function SortLink({ field, current, order, slug, statusFilter, mountFilter, children }) {
  const nextOrder = current === field && order === 'asc' ? 'desc' : 'asc';
  const arrow = current === field ? (order === 'asc' ? ' ↑' : ' ↓') : '';
  const params = new URLSearchParams({ sort: field, order: nextOrder });
  if (statusFilter) params.set('status', statusFilter);
  if (mountFilter) params.set('mount', mountFilter);
  return (
    <Link
      href={`/category/${slug}?${params}`}
      prefetch={false}
      rel="nofollow"
           style={{ color: current === field ? 'var(--color-accent)' : 'inherit', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '2px' }}
    >
      {children}{arrow}
    </Link>
  );
}

// Sort dropdown — preserves active filters
function SortDropdown({ current, order, slug, statusFilter, mountFilter }) {
  const options = [
    { value: 'partNumber', label: 'Part Number' },
    { value: 'manufacturer', label: 'Manufacturer' },
    { value: 'minPrice', label: 'Price' },
    { value: 'stock', label: 'Stock' },
  ];
  return (
    <div className="category-sort" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
      <span style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>Sort:</span>
      {options.map(opt => {
        const nextOrder = current === opt.value && order === 'asc' ? 'desc' : 'asc';
        const params = new URLSearchParams({ sort: opt.value, order: nextOrder });
        if (statusFilter) params.set('status', statusFilter);
        if (mountFilter) params.set('mount', mountFilter);
        return (
          <Link
            key={opt.value}
            href={`/category/${slug}?${params}`}
            prefetch={false}
            rel="nofollow"
                       className={`btn btn-sm ${current === opt.value ? 'btn-primary' : 'btn-secondary'}`}
            style={{ padding: '4px 10px', fontSize: '11px' }}
          >
            {opt.label} {current === opt.value ? (order === 'asc' ? '↑' : '↓') : ''}
          </Link>
        );
      })}
    </div>
  );
}

// Pagination component — preserves sort and filter params
function Pagination({ current, total, slug, sort, order, statusFilter, mountFilter }) {
  // Decade jumps, not just current±2: on a 5,073-page listing the old window
  // left page 2,500 roughly 1,250 clicks from page 1, so raising the cap alone
  // would not have made those products reachable.
  const pages = buildPageList(current, total);

  // Only emit sort/order when they differ from the defaults. robots.txt carries
  // `Disallow: /*?*sort=` and `/*?*order=` to keep faceted permutations out of
  // the crawl, and this builder used to attach `sort=partNumber&order=asc` to
  // every link unconditionally — which meant the plain "page 2" link matched
  // the block rule and Google could not reach any category page past the first.
  // A deliberately sorted view still carries the params, and is still blocked;
  // that part is intended.
  const buildUrl = (p) => {
    const params = new URLSearchParams();
    if (p > 1) params.set('page', String(p));
    if (sort !== DEFAULT_SORT) params.set('sort', sort);
    if (order !== DEFAULT_ORDER) params.set('order', order);
    if (statusFilter) params.set('status', statusFilter);
    if (mountFilter) params.set('mount', mountFilter);
    return params.toString() ? `/category/${slug}?${params}` : `/category/${slug}`;
  };
  const isFaceted = sort !== DEFAULT_SORT || order !== DEFAULT_ORDER || Boolean(statusFilter || mountFilter);

  return (
    <div className="pagination">
      {current > 1 && (
        <Link href={buildUrl(current - 1)} prefetch={false} rel={isFaceted ? 'nofollow' : undefined} className="pagination-btn">← Prev</Link>
      )}
      {pages.map((p, i) =>
        // Gap markers come back as a string; anything numeric is a real page.
        typeof p === 'string' ? (
          <span key={`dots-${i}`} className="pagination-dots">{p}</span>
        ) : (
          <Link
            key={p}
            href={buildUrl(p)}
            prefetch={false}
            rel={isFaceted ? 'nofollow' : undefined}
                       className={`pagination-btn ${p === current ? 'active' : ''}`}
          >
            {p}
          </Link>
        )
      )}
      {current < total && (
        <Link href={buildUrl(current + 1)} prefetch={false} rel={isFaceted ? 'nofollow' : undefined} className="pagination-btn">Next →</Link>
      )}
    </div>
  );
}
