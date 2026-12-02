import { cache } from 'react';
import { unstable_cache } from 'next/cache';
import prisma from '@/lib/db';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { productPath, SITE_URL, SITE_NAME, hasConfirmedStock, getAvailabilityText } from '@/lib/seo';
import { FALLBACK_BRANDS } from '@/lib/fallbacks';
import { manufacturerSlug, isDistributorBrand } from '@/lib/manufacturer-canonical';
import { getStatusInfo } from '@/lib/product-status';
import { truncateAtWord, formatInt } from '@/lib/text';
import { formatListingDescription } from '@/lib/catalog-policy';
import { LISTING_MAX_PAGES, buildPageList, parseListingPage } from '@/lib/pagination';

// Dynamic by inference (reads searchParams for pagination); page-independent
// aggregates are cached per manufacturer below.

// Slug logic is shared with productPath() via lib/manufacturer-canonical; a
// local copy that drifts from it 404s every product page of a brand.
const slugifyManufacturer = manufacturerSlug;

// Fallback list for manufacturers that exist in Product but have no
// Manufacturer row yet. The DISTINCT is a full-table aggregate over 700K+ rows,
// so it MUST be cached: uncached it was a per-request seq scan reachable by any
// bogus /manufacturer/* URL (a trivial DB DoS via crawlers/scanners).
const getDistinctManufacturerNames = unstable_cache(
  async () => {
    const rows = await prisma.$queryRawUnsafe(
      `SELECT DISTINCT "manufacturer" FROM "Product" LIMIT 5000`
    );
    return rows.map(r => r.manufacturer);
  },
  ['distinct-manufacturer-fallback'],
  { revalidate: 86400 }
);

const getManufacturer = cache(async (slug) => {
  const manufacturer = await prisma.manufacturer.findUnique({
    where: { slug },
    select: { name: true, slug: true, description: true, website: true, founded: true, headquarters: true, specialties: true, stockNote: true },
  });
  if (manufacturer) return manufacturer;

  const distinctNames = await getDistinctManufacturerNames();
  const match = distinctNames.find(name => slugifyManufacturer(name) === slug);
  if (match) {
    return { name: match, slug };
  }

  const brandName = FALLBACK_BRANDS.find(b => slugifyManufacturer(b) === slug);
  return brandName ? { name: brandName, slug } : null;
});

function parseSpecialties(str) {
  if (!str) return [];
  try { return JSON.parse(str); } catch { return []; }
}

function sanitizeTaxonomyText(str) {
  if (!str) return '';
  return String(str)
    .replace(/\b100%\s*(?:original|genuine|authentic)\b/gi, 'traceable')
    .replace(/\b(?:in[- ]stock|from stock|maintains deep stock)\b/gi, 'available via RFQ')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

// This route is dynamic because it reads `searchParams.page` for pagination
// and resolves manufacturer records from the database on demand. The
// page-independent aggregate queries are cached per manufacturer below.

// Cache the expensive, page-independent aggregates per manufacturer for 1 hour.
const getManufacturerStats = (name) => unstable_cache(
  async () => {
    // Every aggregate here excludes consolidated duplicates, matching the listing
    // query below — otherwise the header claims a part count the pagination can
    // never reach, and the category breakdown double-counts the same silicon.
    // GROUPING SETS produces the grand total, per-category counts and per-status
    // counts from one Product scan. The previous Promise.all issued four scans
    // over the same brand; on Texas Instruments (76K rows) that made a cold
    // manufacturer request take 0.4-0.9s even though the 20-row listing query
    // itself takes less than 1ms.
    const aggregateRows = await prisma.$queryRawUnsafe(
      `SELECT "categoryId", "status",
              GROUPING("categoryId")::int AS "categoryGrouping",
              GROUPING("status")::int AS "statusGrouping",
              COUNT(*)::int AS "cnt",
              COUNT(*) FILTER (WHERE "status" = 'active' AND "stock" > 0)::int AS "inStock",
              COUNT(*) FILTER (WHERE "indexable" = true)::int AS "indexableCount"
         FROM "Product"
        WHERE "manufacturer" = $1 AND "duplicateOfId" IS NULL AND "catalogState" = 'active'
        GROUP BY GROUPING SETS (("categoryId"), ("status"), ())`,
      name
    );

    const totalRow = aggregateRows.find(row => row.categoryGrouping === 1 && row.statusGrouping === 1);
    const totalProducts = totalRow?.cnt || 0;
    const inStockCount = totalRow?.inStock || 0;
    const indexableCount = totalRow?.indexableCount || 0;
    const categories = aggregateRows
      .filter(row => row.categoryGrouping === 0 && row.categoryId != null)
      .map(row => ({ categoryId: row.categoryId, _count: row.cnt, indexableCnt: row.indexableCount }));
    const statusDist = aggregateRows
      .filter(row => row.statusGrouping === 0 && row.status != null)
      .map(row => ({ status: row.status, cnt: row.cnt, indexableCnt: row.indexableCount }))
      .sort((a, b) => b.cnt - a.cnt);

    const categoryIds = categories.map(c => c.categoryId).filter(Boolean);
    const categoryData = categoryIds.length > 0
      ? await prisma.category.findMany({ where: { id: { in: categoryIds } }, select: { id: true, slug: true, name: true } })
      : [];

    return { totalProducts, categories, statusDist, inStockCount, indexableCount, categoryData };
  },
  ['manufacturer-stats-v3', name],
  { revalidate: 3600, tags: [`manufacturer:${name}`] }
)();

const ITEMS_PER_PAGE = 20;
// Shared with /category. Finite so a crafted ?page=999999 cannot request an
// unbounded offset, but high enough that no listing is walled off — Rochester
// Electronics alone needs 5,323 pages.
const MAX_PAGES = LISTING_MAX_PAGES;

export async function generateMetadata({ params, searchParams }) {
  const { slug } = await params;
  const sp = await searchParams;
  const page = parseListingPage(sp?.page, MAX_PAGES);
  if (page === null) return { title: 'Page Not Found', robots: { index: false, follow: false } };
  const manufacturer = await getManufacturer(slug);
  if (!manufacturer) return { title: 'Manufacturer Not Found', robots: { index: false, follow: false } };

  const specialties = parseSpecialties(manufacturer.specialties);
  const specText = specialties.length > 0 ? ` Specializing in ${specialties.slice(0, 3).join(', ')}.` : '';
  const { totalProducts, indexableCount } = await getManufacturerStats(manufacturer.name);
  if (!totalProducts) {
    return { title: 'Manufacturer Not Found', robots: { index: false, follow: false } };
  }
  const isDistributor = isDistributorBrand(manufacturer.name);
  const listingTotal = (isDistributor || indexableCount === 0) ? totalProducts : indexableCount;
  const totalPages = Math.ceil(listingTotal / ITEMS_PER_PAGE);
  if (page > 1 && page > totalPages) {
    return { title: 'Page Not Found', robots: { index: false, follow: false } };
  }

  const fullPagedTitle = `${manufacturer.name} Electronic Components - Page ${page}`;
  const title = page > 1
    ? (fullPagedTitle.length <= 49 ? fullPagedTitle : `${manufacturer.name} - Page ${page}`)
    : `${manufacturer.name} Electronic Components`;
  const cleanDesc = sanitizeTaxonomyText(manufacturer.description);
  const description = cleanDesc
    ? truncateAtWord(cleanDesc, 155)
    : `Source ${manufacturer.name} electronic components at ${SITE_NAME}.${specText} Original parts, global sourcing, RFQ with no published MOQ.`;
  // Self-canonical for page 2+. The title already says "Page N"; canonicalising
  // it back to page 1 told Google the page was a duplicate of a page carrying a
  // different 20 products, and it would drop it along with those listings.
  const canonicalUrl = page > 1
    ? `${SITE_URL}/manufacturer/${slug}?page=${page}`
    : `${SITE_URL}/manufacturer/${slug}`;

  return {
    title,
    description,
    openGraph: {
      title: `${manufacturer.name} Electronic Components | ${SITE_NAME}`,
      description,
      url: canonicalUrl,
      siteName: SITE_NAME,
      type: 'website',
      images: [{ url: `${SITE_URL}/og-image.png`, width: 1200, height: 630, alt: `${manufacturer.name} Electronic Components` }],
    },
    twitter: {
      card: 'summary_large_image',
      title: `${manufacturer.name} Electronic Components | ${SITE_NAME}`,
      description,
      images: [`${SITE_URL}/og-image.png`],
    },
    alternates: { canonical: canonicalUrl },
    ...(totalProducts === 0 || indexableCount === 0 || isDistributor || page > 1 ? { robots: { index: false, follow: true } } : {}),
  };
}

export default async function ManufacturerPage({ params, searchParams }) {
  const { slug } = await params;
  const sp = await searchParams;
  const page = parseListingPage(sp?.page, MAX_PAGES);
  if (page === null) notFound();

  const manufacturer = await getManufacturer(slug);
  if (!manufacturer) notFound();

  const specialties = parseSpecialties(manufacturer.specialties);

  const stats = await getManufacturerStats(manufacturer.name);
  const { totalProducts, categories, statusDist, inStockCount, indexableCount, categoryData } = stats;
  const isDistributor = isDistributorBrand(manufacturer.name);
  if (!totalProducts) notFound();

  const listingTotal = (isDistributor || indexableCount === 0) ? totalProducts : indexableCount;
  const totalPages = Math.ceil(listingTotal / ITEMS_PER_PAGE);
  if (page > 1 && page > totalPages) notFound();

  const productWhere = (isDistributor || indexableCount === 0)
    ? { manufacturer: manufacturer.name, duplicateOfId: null, catalogState: 'active' }
    : { manufacturer: manufacturer.name, duplicateOfId: null, catalogState: 'active', indexable: true };

  const products = await prisma.product.findMany({
      // duplicateOfId: null, catalogState: 'active' — a consolidated row would list a part whose link
      // 301s straight back to the row above it (see dedupe-part-numbers.mjs).
      where: productWhere,
      // Explicit select keeps specs/datasheet blobs out of the 20-row page.
      select: {
        partNumber: true, manufacturer: true, description: true, packageType: true,
        mountType: true, status: true, lifecycle: true, lifecycleConfidence: true, engineeringSample: true, minPrice: true, stock: true, moq: true,
        imageUrl: true, category: { select: { slug: true, name: true } },
      },
      orderBy: [{ indexable: 'desc' }, { partNumber: 'asc' }],
      skip: (page - 1) * ITEMS_PER_PAGE,
      take: ITEMS_PER_PAGE,
    });

  if (page > 1 && products.length === 0) notFound();

  const categoryMap = Object.fromEntries(categoryData.map(c => [c.id, c]));
  const useIndexableOnly = !isDistributor && indexableCount > 0;
  const displayCategories = useIndexableOnly
    ? categories.map(c => ({ ...c, _count: c.indexableCnt })).filter(c => c._count > 0)
    : categories;
  const displayStatusDist = useIndexableOnly
    ? statusDist.map(s => ({ status: s.status, cnt: s.indexableCnt }))
    : statusDist;

  // Status distribution
  const statusMap = Object.fromEntries(displayStatusDist.map(s => [s.status, s.cnt]));
  const activeCount = statusMap['active'] || 0;
  const eolCount = (statusMap['eol'] || 0) + (statusMap['obsolete'] || 0);

  // JSON-LD
  const breadcrumbLd = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: 'Home', item: SITE_URL },
      { '@type': 'ListItem', position: 2, name: 'Manufacturers', item: `${SITE_URL}/manufacturers` },
      { '@type': 'ListItem', position: 3, name: manufacturer.name },
    ],
  };

  const cleanHeroDesc = sanitizeTaxonomyText(manufacturer.description);
  const cleanStockNote = sanitizeTaxonomyText(manufacturer.stockNote);
  const topCatNames = displayCategories
    .slice()
    .sort((a, b) => b._count - a._count)
    .slice(0, 3)
    .map(cat => categoryMap[cat.categoryId]?.name)
    .filter(Boolean);
  const fallbackHeroDesc = listingTotal > 0
    ? `${SITE_NAME} lists ${formatInt(listingTotal)} ${manufacturer.name} part numbers${topCatNames.length > 0 ? ` across ${topCatNames.join(', ')}` : ''}${eolCount > 0 ? `, including ${formatInt(eolCount)} EOL/obsolete references` : ''}. Request a quote for availability, lead time, and lot/date-code verification.`
    : '';

  const brandLd = !isDistributor ? {
    '@context': 'https://schema.org',
    '@type': 'Brand',
    name: manufacturer.name,
    url: `${SITE_URL}/manufacturer/${manufacturer.slug}`,
    ...(cleanHeroDesc ? { description: cleanHeroDesc } : fallbackHeroDesc ? { description: fallbackHeroDesc } : {}),
    ...(manufacturer.website ? { sameAs: manufacturer.website } : {}),
    ...(manufacturer.founded ? { foundingDate: manufacturer.founded } : {}),
  } : null;

  const itemListLd = products.length > 0 ? {
    '@context': 'https://schema.org',
    '@type': 'ItemList',
    name: `${manufacturer.name} Electronic Components`,
    numberOfItems: listingTotal,
    itemListElement: products.slice(0, 10).map((p, i) => ({
      '@type': 'ListItem',
      position: i + 1,
      url: `${SITE_URL}${productPath(p.partNumber, p.manufacturer)}`,
      name: p.partNumber,
    })),
  } : null;

  const buildPageUrl = (p) => (p <= 1 ? `/manufacturer/${slug}` : `/manufacturer/${slug}?page=${p}`);

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbLd) }} />
      {brandLd && <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(brandLd) }} />}
      {itemListLd && <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(itemListLd) }} />}

      <div className="container" style={{ paddingTop: 'var(--space-lg)', paddingBottom: 'var(--space-3xl)' }}>
        {/* Breadcrumb */}
        <nav className="breadcrumb" aria-label="Breadcrumb">
          <Link href="/">Home</Link>
          <span className="separator">›</span>
          <Link href="/manufacturers">Manufacturers</Link>
          <span className="separator">›</span>
          <span style={{ color: 'var(--color-text-primary)' }}>{manufacturer.name}</span>
        </nav>

        {/* ── Hero Section ── */}
        <div className="manufacturer-profile" style={{
          background: 'linear-gradient(135deg, rgba(99,102,241,0.08) 0%, rgba(59,130,246,0.06) 100%)',
          borderRadius: 'var(--radius-xl)',
          padding: 'var(--space-xl) var(--space-2xl)',
          marginBottom: 'var(--space-xl)',
          border: '1px solid var(--color-border)',
        }}>
          <div style={{ display: 'flex', gap: 'var(--space-xl)', alignItems: 'flex-start', flexWrap: 'wrap' }}>
            <div className="manufacturer-logo-placeholder" style={{ fontSize: '36px', width: '80px', height: '80px', flexShrink: 0 }}>
              {manufacturer.name.charAt(0)}
            </div>
            <div style={{ flex: '1 1 280px', minWidth: 0 }}>
              <h1 style={{ fontSize: '28px', fontWeight: 800, marginBottom: '4px' }}>{manufacturer.name}</h1>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-md)', alignItems: 'center', marginBottom: 'var(--space-md)' }}>
                {manufacturer.headquarters && (
                  <span style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>📍 {manufacturer.headquarters}</span>
                )}
                {manufacturer.founded && (
                  <span style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>📅 Est. {manufacturer.founded}</span>
                )}
                {manufacturer.website && (
                  <a href={manufacturer.website} target="_blank" rel="noopener noreferrer nofollow"
                    style={{ fontSize: '13px', color: 'var(--color-accent)' }}>
                    🔗 Official Site →
                  </a>
                )}
              </div>
              {(cleanHeroDesc || fallbackHeroDesc) && (
                <p style={{ fontSize: '14px', lineHeight: 1.8, color: 'var(--color-text-secondary)', margin: 0 }}>
                  {cleanHeroDesc || fallbackHeroDesc}
                </p>
              )}
            </div>
          </div>
        </div>

        {/* ── Quick Stats ── */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 'var(--space-md)', marginBottom: 'var(--space-xl)' }}>
          <div className="card" style={{ padding: 'var(--space-md)', textAlign: 'center' }}>
            <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--color-accent)' }}>{formatInt(listingTotal)}</div>
            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Total Parts</div>
          </div>
          <div className="card" style={{ padding: 'var(--space-md)', textAlign: 'center' }}>
            <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--color-success)' }}>RFQ</div>
            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Request a quote</div>
          </div>
          <div className="card" style={{ padding: 'var(--space-md)', textAlign: 'center' }}>
            <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--color-text-primary)' }}>{displayCategories.filter(c => categoryMap[c.categoryId]).length}</div>
            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Categories</div>
          </div>
          <div className="card" style={{ padding: 'var(--space-md)', textAlign: 'center' }}>
            <div style={{ fontSize: '24px', fontWeight: 800, color: activeCount > 0 ? '#22c55e' : 'var(--color-text-muted)' }}>{formatInt(activeCount)}</div>
            <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>Active</div>
          </div>
          {eolCount > 0 && (
            <div className="card" style={{ padding: 'var(--space-md)', textAlign: 'center' }}>
              <div style={{ fontSize: '24px', fontWeight: 800, color: '#f59e0b' }}>{formatInt(eolCount)}</div>
              <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>EOL/Obsolete</div>
            </div>
          )}
        </div>

        {/* ── Specialties Tags ── */}
        {specialties.length > 0 && (
          <div style={{ marginBottom: 'var(--space-xl)' }}>
            <h2 className="product-section-title">Key Product Lines</h2>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-sm)', marginTop: 'var(--space-md)' }}>
              {specialties.map(s => (
                <span key={s} className="product-app-tag">{s}</span>
              ))}
            </div>
          </div>
        )}

        {/* ── Sourcing Note ── */}
        {cleanStockNote && (
          <div style={{
            background: 'rgba(34,197,94,0.06)',
            border: '1px solid rgba(34,197,94,0.2)',
            borderRadius: 'var(--radius-lg)',
            padding: 'var(--space-lg)',
            marginBottom: 'var(--space-xl)',
          }}>
            <h2 style={{ fontSize: '15px', fontWeight: 700, marginBottom: '8px', color: 'var(--color-text-primary)' }}>
              ✅ Why Source {manufacturer.name} from {SITE_NAME}
            </h2>
            <p style={{ fontSize: '14px', color: 'var(--color-text-secondary)', lineHeight: 1.7, margin: 0 }}>
              {cleanStockNote}
            </p>
            <div style={{ display: 'flex', gap: 'var(--space-md)', marginTop: 'var(--space-md)', flexWrap: 'wrap' }}>
              <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>✓ Originality review</span>
              <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>✓ No Minimum Order</span>
              <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>✓ Quality Inspection</span>
              <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>✓ Global Shipping</span>
            </div>
          </div>
        )}

        {/* ── Category Distribution ── */}
        {displayCategories.length > 0 && (
          <div style={{ marginBottom: 'var(--space-xl)' }}>
            <h2 className="product-section-title">{manufacturer.name} Product Categories</h2>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-sm)', marginTop: 'var(--space-md)' }}>
              {displayCategories
                .slice()
                .sort((a, b) => b._count - a._count)
                .map(cat => {
                  const catInfo = categoryMap[cat.categoryId];
                  if (!catInfo) return null;
                  return (
                    <Link key={cat.categoryId} href={`/category/${catInfo.slug}`} prefetch={false} className="manufacturer-cat-badge">
                      {catInfo.name} <span className="count">({cat._count})</span>
                    </Link>
                  );
                })}
            </div>
          </div>
        )}

        {/* ── Products Table ── */}
        <div className="section-header" style={{ marginBottom: 'var(--space-md)' }}>
          <h2 className="section-title">All {manufacturer.name} Products</h2>
          <span style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>
            Page {page} of {totalPages || 1}
          </span>
        </div>

        {products.length > 0 ? (
          <>
            <div className="table-wrapper">
              <table className="table catalog-table" role="table" id="manufacturer-products-table">
                <thead>
                  <tr>
                    <th>Part Number</th>
                    <th>Category</th>
                    <th>Description</th>
                    <th>Package</th>
                    <th>Stock</th>
                    <th>Price</th>
                    <th>Status</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {products.map(product => (
                    <tr key={product.partNumber}>
                      <td data-label="Part" className="part-number">
                        <Link href={productPath(product.partNumber, product.manufacturer)}>{product.partNumber}</Link>
                      </td>
                      <td data-label="Category">
                        {product.category ? (
                          <Link href={`/category/${product.category.slug}`} prefetch={false} style={{ color: 'var(--color-text-secondary)' }}>
                            {product.category.name}
                          </Link>
                        ) : '—'}
                      </td>
                      <td data-label="Description" style={{ maxWidth: '300px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {formatListingDescription(product)}
                      </td>
                      <td data-label="Package" style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                        {product.packageType || '—'}
                      </td>
                      <td data-label="Availability">
                        <span className={hasConfirmedStock(product) ? 'text-success' : 'text-muted'}>
                          {getAvailabilityText(product)}
                        </span>
                      </td>
                      <td data-label="Price" style={{ fontWeight: 600 }}>
                        {'RFQ'}
                      </td>
                      <td data-label="Lifecycle">
                        <span className={`badge ${getStatusInfo(product.status, product).badgeClass}`}>
                          {getStatusInfo(product.status, product).short}
                        </span>
                      </td>
                      <td className="catalog-row-action">
                        <Link href={`/rfq?part=${encodeURIComponent(product.partNumber)}`} rel="nofollow" className="btn btn-outline btn-sm">RFQ</Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {totalPages > 1 && (
              <div className="pagination">
                {page > 1 && (
                  <Link href={buildPageUrl(page - 1)} className="pagination-btn">← Prev</Link>
                )}
                {/* Shared with /category: a sliding 7-page window never
                    reached the far end of a 5,300-page listing like Rochester
                    Electronics, so decade jumps are included. */}
                {buildPageList(page, totalPages).map((p, i) =>
                  typeof p === 'string' ? (
                    <span key={`dots-${i}`} className="pagination-dots">{p}</span>
                  ) : (
                    <Link key={p} href={buildPageUrl(p)}
                      className={`pagination-btn ${p === page ? 'active' : ''}`}>
                      {p}
                    </Link>
                  )
                )}
                {page < totalPages && (
                  <Link href={buildPageUrl(page + 1)} className="pagination-btn">Next →</Link>
                )}
              </div>
            )}
          </>
        ) : (
          <div className="empty-state">
            <div style={{ fontSize: '48px', marginBottom: 'var(--space-md)' }}>📦</div>
            <h3>No products listed yet</h3>
            <p>We&apos;re adding {manufacturer.name} products. Submit an RFQ to source any part.</p>
            <Link href="/rfq" className="btn btn-primary" style={{ marginTop: 'var(--space-md)' }}>Submit RFQ</Link>
          </div>
        )}

        {/* ── CTA ── */}
        <div style={{
          marginTop: 'var(--space-2xl)',
          padding: 'var(--space-xl)',
          background: 'linear-gradient(135deg, var(--color-accent), #6366f1)',
          borderRadius: 'var(--radius-xl)',
          textAlign: 'center',
          color: '#fff',
        }}>
          <h2 style={{ fontSize: '22px', fontWeight: 800, marginBottom: '8px' }}>
            Need {manufacturer.name} Components?
          </h2>
          <p style={{ fontSize: '14px', opacity: 0.9, marginBottom: 'var(--space-lg)' }}>
            Submit an RFQ for competitive pricing on any {manufacturer.name} part. No minimum order, fast global shipping.
          </p>
          <div style={{ display: 'flex', gap: 'var(--space-md)', justifyContent: 'center', flexWrap: 'wrap' }}>
            <Link href="/rfq" className="btn" style={{ background: '#fff', color: 'var(--color-accent)', fontWeight: 700 }}>
              Request Quote
            </Link>
            <Link href="/contact" className="btn" style={{ border: '1px solid rgba(255,255,255,0.5)', color: '#fff' }}>
              Contact Sales
            </Link>
          </div>
        </div>
      </div>
    </>
  );
}
