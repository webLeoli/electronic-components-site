import { findComparison } from '@/data/stratix-comparisons';
import { cache } from 'react';
import prisma from '@/lib/db';
import {
  generateProductMeta,
  generateProductJsonLd,
  generateBreadcrumbJsonLd,
  resolveEffectiveProduct,
  productPath,
  SITE_NAME,
  SITE_URL,
  hasConfirmedStock,
  getAvailabilityText,
  getAvailabilityTone,
} from '@/lib/seo';
import Link from 'next/link';
import { notFound, permanentRedirect } from 'next/navigation';
import { headers } from 'next/headers';
import AddToRfqButton from '@/components/AddToRfqButton';
import ProductQuantityActions from '@/components/ProductQuantityActions';
import ProductImage, { ProductIcon } from '@/components/ProductImage';
import { FALLBACK_PARTS } from '@/lib/fallbacks';
import { getStatusInfo } from '@/lib/product-status';
import { getProductMemoryCached } from '@/lib/product-memory-cache';
import { isDistributorBrand, canonicalNamesForQuery, manufacturerSlug as slugifyManufacturer } from '@/lib/manufacturer-canonical';
import { getCoreProductSeo } from '@/data/core-product-seo';
import { rfqProduct, lifecyclePresentation, safeDecode, formatListingDescription } from '@/lib/catalog-policy';
import { getVerifiedPartDecode } from '@/lib/product-seo-copy';
import { getBaseDeviceForPart } from '@/lib/fpga-base-devices';
import { normalizeSpecEntries, extractHighlightSpecs } from '@/lib/spec-normalizer';
import { getContextualGuides } from '@/lib/editorial-guides';
import { resolveServerDatasheet } from '@/lib/datasheet-resolver';
import { formatInt } from '@/lib/text';
import { isProductTierIndexable } from '@/lib/index-tier';
import { getTier2IndexAllowlist } from '@/lib/indexing-policy';

// --- Rich Description Generator ---
// Builds multi-paragraph description from product data instead of generic one-liner
function generateRichDescription(product, specs) {
  const parts = [];
  const mfr = product.manufacturer || 'a leading manufacturer';
  const cat = product.category?.name || 'Electronic Component';
  const parentCat = product.category?.parent?.name;
  // Rochester Electronics & co. resell other makers' silicon, so "manufactured
  // by" and "marked obsolete by" are both false for their rows — and the OEM's
  // own page for the same part says the opposite. See lib/manufacturer-canonical.
  const isReseller = isDistributorBrand(product.manufacturer);

  // Para 1: Product identity
  let intro = `The ${product.partNumber} is listed under ${cat}`;
  if (parentCat) intro += ` in the ${parentCat} family`;
  intro += isReseller ? ` supplied by ${mfr}.` : ` manufactured by ${mfr}.`;
  const lifecycle = lifecyclePresentation(product);
  if (lifecycle.text) intro += ` ${lifecycle.text}.`;
  if (product.engineeringSample) intro += ' Engineering Sample (ES) – not production qualified.';
  parts.push(intro);

  // Para 2: Key electrical & functional specs summary (never compliance/packaging boilerplate).
  const highlightSpecs = extractHighlightSpecs(specs, 5);
  if (highlightSpecs.length > 0) {
    const highlights = highlightSpecs.map(([k, v]) => `${k}: ${v}`).join(', ');
    parts.push(`Key specifications include ${highlights}.`);
  }

  // Para 3: Package & mount info
  if (product.packageType || product.mountType) {
    let pkgInfo = 'This device';
    if (product.packageType) pkgInfo += ` comes in a ${product.packageType} package`;
    if (product.mountType) pkgInfo += ` with ${product.mountType.toLowerCase()} mounting`;
    pkgInfo += '.';
    parts.push(pkgInfo);
  }

  parts.push(`Request a quote for ${product.partNumber}; availability, lead time, provenance and commercial terms are verified before supply is confirmed.`);

  return parts;
}

// Walk the composite B-tree index ((manufacturer, partNumber) or
// (categoryId, partNumber)) to link each indexable SKU to its immediate
// ordering-code neighbors instead of funneling every page in a category/brand
// into the same 6 static rows. Wraps around from the start of the index when
// the current part sits near the end of the alphabetical sequence.
const ADJACENT_PRODUCT_SELECT = {
  partNumber: true,
  manufacturer: true,
  description: true,
  packageType: true,
  stock: true,
  minPrice: true,
  status: true,
  lifecycle: true,
  lifecycleConfidence: true,
  engineeringSample: true,
  imageUrl: true,
  category: { select: { name: true } },
};

async function fetchAdjacentIndexableProducts(scopeWhere, currentPartNumber, takeCount = 6) {
  const baseWhere = {
    ...scopeWhere,
    duplicateOfId: null,
    catalogState: 'active',
    indexable: true,
  };
  const after = await prisma.product.findMany({
    where: { ...baseWhere, partNumber: { gt: currentPartNumber } },
    select: ADJACENT_PRODUCT_SELECT,
    orderBy: { partNumber: 'asc' },
    take: takeCount,
  });
  if (after.length >= takeCount) return after;
  const wrap = await prisma.product.findMany({
    where: { ...baseWhere, partNumber: { lt: currentPartNumber } },
    select: ADJACENT_PRODUCT_SELECT,
    orderBy: { partNumber: 'asc' },
    take: takeCount - after.length,
  });
  return [...after, ...wrap];
}

// React cache() deduplicates metadata/page work within one render. The bounded
// process cache additionally protects Postgres from repeated crawler traffic
// without creating per-product files on disk.
const getProduct = cache((partNumber, manufacturer) => getProductMemoryCached(`product:${manufacturer}:${partNumber}`, async () => {
  const maker = await prisma.manufacturer.findUnique({ where: { slug: manufacturer }, select: { name: true } });
  let product = maker ? await prisma.product.findFirst({
    where: { partNumber, ...(maker ? { manufacturer: { in: [maker.name, ...canonicalNamesForQuery(maker.name)] } } : {}) },
    orderBy: [{ duplicateOfId: 'asc' }, { id: 'asc' }],
    include: { category: { include: { parent: true } } },
  }) : null;
  if (!product) {
    const canonicalRows = await prisma.product.findMany({
      where: { partNumber, catalogState: 'active', duplicateOfId: null }, take: 2,
      include: { category: { include: { parent: true } } },
    });
    if (canonicalRows.length === 1) product = canonicalRows[0];
    else if (canonicalRows.length === 0) {
      const legacyRows = await prisma.product.findMany({ where: { partNumber }, take: 2,
        include: { category: { include: { parent: true } } } });
      if (legacyRows.length === 1) product = legacyRows[0];
    }
  }
  if (product) return product;
  const fallback = FALLBACK_PARTS.find(p => p.partNumber === partNumber);
  return fallback ? {
    ...fallback,
    id: 0,
    description: `${fallback.partNumber} by ${fallback.manufacturer}. Electronic component. Request a quote.`,
    packageType: 'Tape & Reel (TR)',
    mountType: 'Surface Mount',
    moq: 1,
    leadTime: 'In Stock',
    specs: '{}',
    imageUrl: null,
  } : null;
}));

// Resolve the survivor of a duplicate group. Same memory cache as getProduct, so
// a crawler hammering a redirecting URL costs one query per TTL, not per hit.
const getCanonicalPart = cache((id) => getProductMemoryCached(`canonical:${id}`, () =>
  prisma.product.findUnique({
    where: { id },
    select: { partNumber: true, manufacturer: true },
  })
));

const getRequestedProduct = cache(async (partNumber, manufacturer) => {
  // Next 16 decodes route params. Try the literal value before a compatibility
  // fallback, otherwise a genuine PN containing "%2F" would be decoded twice.
  const literal = await getProduct(partNumber, manufacturer);
  if (literal) return rfqProduct(literal);
  const decoded = safeDecode(partNumber);
  const decodedAgain = safeDecode(decoded);
  const candidates = [...new Set([decoded, decodedAgain, partNumber.replace(/\+/g, ' '), decoded.replace(/\+/g, ' '), decodedAgain.replace(/\+/g, ' ')])].filter(pn => pn !== partNumber);
  for (const candidate of candidates) {
    const product = await getProduct(candidate, manufacturer);
    if (product) return rfqProduct(product);
  }
  return null;
});

// Product URLs are heavily crawled. Self-hosted ISR keeps every generated
// HTML/RSC artifact on disk even after the revalidation window expires, so a
// 700K-product catalogue eventually fills the server. Render on demand instead:
// crawlers still receive complete server-rendered HTML, but no per-SKU files
// accumulate under .next/server/app/product.
export const dynamic = 'force-dynamic';
export const revalidate = 0;

// Dynamic metadata for SEO — uses cached getProduct()
export async function generateMetadata({ params }) {
  try {
    const { partNumber, manufacturer } = await params;
    const product = await getRequestedProduct(partNumber, manufacturer);
    if (!product || product.catalogState === 'deleted') {
      return { title: 'Product Not Found', robots: { index: false, follow: false } };
    }
    const meta = generateProductMeta(product);

    const tier2Allowlist = await getTier2IndexAllowlist();
    if (!isProductTierIndexable(product, tier2Allowlist)) {
      meta.robots = { index: false, follow: true };
    }

    return meta;
  } catch {
    return { title: 'Product Not Found', robots: { index: false, follow: false } };
  }
}

// Helper: parse specs JSON safely
function parseSpecs(specsStr) {
  try {
    return specsStr ? JSON.parse(specsStr) : {};
  } catch {
    return {};
  }
}

// Helper: status display. Backed by lib/product-status so the badge here, the
// category/search tables, and the JSON-LD lifecycle property can never disagree
// about what a status means.
function StatusBadge({ product }) {
  if (lifecyclePresentation(product).status === null) return null;
  const info = getStatusInfo(product.status, product);
  return <span className={`badge ${info.badgeClass}`}>{info.label}</span>;
}

export default async function ProductPage({ params }) {
  const { manufacturer, partNumber } = await params;
  const product = await getRequestedProduct(partNumber, manufacturer);

  if (product?.catalogState === 'deleted') {
    const redirect = await prisma.catalogRedirect.findUnique({ where: { oldPath: productPath(product.partNumber, product.manufacturer) } });
    if (redirect) permanentRedirect(redirect.newPath);
    notFound();
  }
  if (!product) {
    notFound();
  }

  // Punctuation-variant duplicate ("74AHC132D112" for NXP's "74AHC132D,112"):
  // send it to the row that owns the canonical page. Set offline by
  // scripts/dedupe-part-numbers.mjs; see Product.duplicateOfId in schema.prisma.
  if (product.duplicateOfId) {
    const canonical = await getCanonicalPart(product.duplicateOfId);
    if (canonical) {
      permanentRedirect(productPath(canonical.partNumber, canonical.manufacturer));
    }
  }

  // Canonicalize the manufacturer URL segment. The page resolves purely by
  // manufacturer + partNumber; fallback/legacy brand spellings still need canonicalization
  // and create duplicate-content URLs. Redirect mismatches to the canonical
  // path (308) instead of relying on the canonical tag alone.
  const canonicalPath = productPath(product.partNumber, product.manufacturer);
  const originalPath = (await headers()).get('x-catalog-original-path');
  if (originalPath && originalPath !== canonicalPath) permanentRedirect(canonicalPath);
  const canonicalMfrSlug = canonicalPath.split('/')[2];
  if (decodeURIComponent(manufacturer).toLowerCase() !== canonicalMfrSlug) {
    permanentRedirect(canonicalPath);
  }

  const comparison = findComparison(product.partNumber, canonicalMfrSlug);
  const isStratixV = /Stratix V/.test(product.catalogFamily || '');
  const specs = isStratixV || ['invalid', 'partial'].includes(product.pnSyntax) ? {} : parseSpecs(product.specs);
  const pilot = product.catalogContent?.state === 'approved' ? product.catalogContent : null;
  const curatedSeo = isStratixV ? null : getCoreProductSeo(product);
  const displayProduct = resolveEffectiveProduct(product, curatedSeo);
  // Placeholder, competitor-scrape, and duplicate status rows are normalized before rendering.
  const specEntries = normalizeSpecEntries(specs);
  const availabilityTone = getAvailabilityTone(product);
  const availabilityColor = availabilityTone === 'success'
    ? 'var(--color-success)'
    : availabilityTone === 'warning'
      ? 'var(--color-warning)'
      : 'var(--color-text-muted)';
  const availabilityDot = availabilityTone === 'success' ? 'in-stock' : 'obsolete';

  // Adjacent part-number rings distribute internal link equity evenly across
  // all indexable SKUs and surface real speed/package/temperature siblings
  // (e.g. XC7A100T-1CSG324C -> -1CSG324I, -1FGG484C) via indexed B-tree scans.
  const [manufacturerRecord, relatedCandidates, sameManufacturerCandidates] = await Promise.all([
    product.manufacturer
      ? getProductMemoryCached(`manufacturer:${product.manufacturer}`, () =>
          prisma.manufacturer.findFirst({
            where: { name: product.manufacturer },
            select: { slug: true },
          }), { ttlMs: 10 * 60 * 1000 })
      : null,
    product.categoryId
      ? getProductMemoryCached(`category-adj-v1:${product.categoryId}:${product.partNumber}`, () =>
          fetchAdjacentIndexableProducts({ categoryId: product.categoryId }, product.partNumber, 12))
      : [],
    product.manufacturer
      ? getProductMemoryCached(`manufacturer-adj-v1:${product.manufacturer}:${product.partNumber}`, () =>
          fetchAdjacentIndexableProducts({ manufacturer: product.manufacturer }, product.partNumber, 6))
      : [],
  ]);
  const sameManufacturerProducts = sameManufacturerCandidates
    .filter(candidate => candidate.partNumber !== product.partNumber)
    .slice(0, 6)
    .map(candidate => ({
      ...rfqProduct(candidate),
      listingDescription: formatListingDescription(candidate),
    }));
  const mfrSiblingSet = new Set(sameManufacturerProducts.map(item => `${item.manufacturer}::${item.partNumber}`));
  const relatedProducts = relatedCandidates
    .filter(candidate => candidate.partNumber !== product.partNumber && !mfrSiblingSet.has(`${candidate.manufacturer}::${candidate.partNumber}`))
    .slice(0, 6)
    .map(candidate => ({
      ...rfqProduct(candidate),
      listingDescription: formatListingDescription(candidate),
    }));
  const manufacturerSlug = manufacturerRecord?.slug || slugifyManufacturer(product.manufacturer);
  const contextualGuides = getContextualGuides({
    categorySlug: product.category?.slug,
    parentCategorySlug: product.category?.parent?.slug,
    categoryName: curatedSeo?.productType || product.category?.name,
    manufacturer: product.manufacturer,
    status: displayProduct.status,
    limit: 3,
  });

  // Build breadcrumb items
  const breadcrumbItems = [{ name: 'Home', url: '/' }];
  if (product.category?.parent) {
    breadcrumbItems.push({
      name: product.category.parent.name,
      url: `/category/${product.category.parent.slug}`,
    });
  }
  if (product.category) {
    breadcrumbItems.push({
      name: product.category.name,
      url: `/category/${product.category.slug}`,
    });
  }
  breadcrumbItems.push({ name: product.partNumber });

  // Keep Product structured data aligned with the reviewed on-page summary for
  // the explicit core cohort. Some legacy catalogue descriptions are generic
  // or misclassified and must not leak into schema while the visible page says
  // something different.
  const productJsonLd = generateProductJsonLd(
    curatedSeo ? {
      ...displayProduct,
      description: curatedSeo.overview[0] || curatedSeo.description,
      category: { ...displayProduct.category, name: curatedSeo.productType },
    } : displayProduct
  );
  const breadcrumbJsonLd = generateBreadcrumbJsonLd(breadcrumbItems);

  // Generate data-driven content without cross-page boilerplate padding.
  // Application tags and FAQs are rendered ONLY when researched for the part
  // (curatedSeo), avoiding near-duplicate boilerplate across 500K+ SKUs.
  const decodedPart = getVerifiedPartDecode(product);
  const resolvedDoc = resolveServerDatasheet(product, decodedPart);
  const baseDevice = getBaseDeviceForPart(product.partNumber);
  const richDescParagraphs = pilot ? [pilot.description] : curatedSeo ? [] : generateRichDescription(product, specs);
  const applicationAreas = !isStratixV && curatedSeo?.applications?.length ? curatedSeo.applications : [];
  const faqs = !isStratixV && !product.engineeringSample && curatedSeo?.faqs?.length ? curatedSeo.faqs : [];

  const faqJsonLd = faqs.length > 0 ? {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: faqs.map(f => ({
      '@type': 'Question',
      name: f.q,
      acceptedAnswer: { '@type': 'Answer', text: f.a },
    })),
  } : null;

  // TOC sections for page navigation
  const tocSections = [
    { id: 'product-overview', label: 'Overview', show: true },
    { id: 'product-decoding', label: 'Code Breakdown', show: Boolean(decodedPart) },
    { id: 'product-specs', label: 'Specifications', show: specEntries.length > 0 },
    { id: 'product-description', label: 'Overview & Lifecycle', show: true },
    { id: 'product-applications', label: 'Applications', show: applicationAreas.length > 0 },
    { id: 'product-faq', label: 'FAQ', show: faqs.length > 0 },
    { id: 'product-related', label: 'Related Products', show: relatedProducts.length > 0 },
  ].filter(s => s.show);

  return (
    <>
      {/* JSON-LD: Product + Breadcrumb + FAQ */}
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(productJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }} />
      {faqJsonLd && <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(faqJsonLd) }} />}

      <div className="container" style={{ paddingTop: 'var(--space-lg)', paddingBottom: 'var(--space-3xl)' }}>
        {/* Breadcrumb */}
        <nav className="breadcrumb" aria-label="Breadcrumb" id="product-breadcrumb">
          {breadcrumbItems.map((item, i) => (
            <span key={i} style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-sm)' }}>
              {i > 0 && <span className="separator">›</span>}
              {item.url ? (
                <Link href={item.url}>{item.name}</Link>
              ) : (
                <span style={{ color: 'var(--color-text-primary)' }}>{item.name}</span>
              )}
            </span>
          ))}
        </nav>

        {/* TOC — Page Navigation (like FPGAKey's Product Catalogue) */}
        <nav className="product-toc" id="product-toc" aria-label="Page sections">
          {tocSections.map((sec, i) => (
            <a key={sec.id} href={`#${sec.id}`} className="product-toc-item">
              <span className="product-toc-num">{i + 1}</span>
              {sec.label}
            </a>
          ))}
        </nav>

        {/* Product Header */}
        <div className="product-page-layout" id="product-overview">
          <div className="product-main">
            {/* Part Number & Basic Info */}
            <div className="product-header-section">
              <div className="product-identity">
                {/* Product Image */}
                <ProductImage product={product} size={160} priority style={{ flexShrink: 0 }} />

                <div className="product-identity-copy">
                  <div className="eyebrow">Component detail</div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-md)', flexWrap: 'wrap' }}>
                    <h1 className="product-part-number">{product.partNumber}</h1>
                    <StatusBadge product={displayProduct} />
                    {product.engineeringSample && <span className="badge badge-warning">Engineering Sample (ES) – not production qualified</span>}
                  </div>

              {product.manufacturer && (
                <div className="product-manufacturer">
                  {manufacturerRecord ? (
                    <Link href={`/manufacturer/${manufacturerSlug}`}>
                      {product.manufacturer}
                    </Link>
                  ) : (
                    <span>{product.manufacturer}</span>
                  )}
                </div>
              )}

              {/* Description moved to dedicated section below specs — no duplication */}
                </div>
              </div>

              {/* Stock & Availability */}
              <div className="product-availability">
                <div className="product-status">
                  <span className={`status-dot ${availabilityDot}`} />
                  <span style={{ fontWeight: 600, color: availabilityColor }}>
                    {getAvailabilityText(product)}
                  </span>
                </div>
                {product.leadTime && (
                  <span style={{ color: 'var(--color-text-muted)', fontSize: '13px' }}>
                    Lead Time: confirm in quote
                  </span>
                )}
                {product.moq > 1 && (
                  <span style={{ color: 'var(--color-text-muted)', fontSize: '13px' }}>
                    MOQ: {product.moq}
                  </span>
                )}
              </div>
            </div>

            {/* Quick Info Cards */}
            <div className="product-quick-info">
              <div className="quick-info-item priority">
                <span className="quick-info-label">Sourcing</span>
                <span className="quick-info-value">{getAvailabilityText(product)}</span>
              </div>
              <div className="quick-info-item priority">
                <span className="quick-info-label">Price</span>
                <span className="quick-info-value">
                  {'RFQ'}
                </span>
              </div>
              <div className="quick-info-item">
                <span className="quick-info-label">Package</span>
                <span className="quick-info-value">{product.packageType || 'N/A'}</span>
              </div>
              <div className="quick-info-item">
                <span className="quick-info-label">Lead Time</span>
                <span className="quick-info-value">{product.leadTime || (hasConfirmedStock(product) ? 'In stock' : 'Confirm')}</span>
              </div>
              <div className="quick-info-item">
                <span className="quick-info-label">MOQ</span>
                <span className="quick-info-value">{product.moq || 1}</span>
              </div>
              <div className="quick-info-item">
                <span className="quick-info-label">Lifecycle</span>
                <span className="quick-info-value">
                  {getStatusInfo(displayProduct.status, displayProduct).label}
                  {lifecyclePresentation(displayProduct).sourceLabel ? (
                    <span style={{ display: 'block', fontSize: '11px', fontWeight: 400, color: 'var(--color-text-muted)' }}>
                      {lifecyclePresentation(displayProduct).sourceLabel}
                    </span>
                  ) : null}
                </span>
              </div>
            </div>

            <div className="product-procurement-strip">
              <div>
                <strong>Need a firm quote?</strong>
                <span>Confirm price, date code, batch, lead time, and alternates before purchase.</span>
              </div>
              <div className="product-procurement-actions">
                {resolvedDoc && (
                  <a href={resolvedDoc.url} target="_blank" rel="noopener noreferrer" className="btn btn-secondary btn-sm">
                    {resolvedDoc.shortLabel}
                  </a>
                )}
                <Link href={`/rfq?part=${encodeURIComponent(product.partNumber)}${product.manufacturer ? `&manufacturer=${encodeURIComponent(product.manufacturer)}` : ''}`} rel="nofollow" className="btn btn-primary btn-sm">
                  Verify Stock & Date Code
                </Link>
              </div>
            </div>

            {comparison && <section className="product-section">
              <h2 className="section-title">Replacement comparison</h2>
              <Link href={'/compare/' + comparison.slug}>Compare {comparison.original} and {comparison.alternate}</Link>
              <p>Review the lead-free migration documented in Intel PDN{comparison.notice}.</p>
            </section>}

            {decodedPart && (
              <section className="product-section" id="product-decoding">
                <h2 className="product-section-title">{product.partNumber} Ordering Code Breakdown</h2>
                <p style={{ fontSize: '14px', color: 'var(--color-text-secondary)', lineHeight: 1.7, marginBottom: 'var(--space-md)' }}>
                  Segment-by-segment specification decoded from the {decodedPart.vendor} <strong>{decodedPart.family}</strong> ordering scheme for <code>{product.partNumber}</code>. Verify package footprint, speed grade, and temperature range before approving an alternate suffix.
                </p>
                <div className="table-wrapper">
                  <table className="table specs-table">
                    <thead>
                      <tr>
                        <th style={{ width: '160px' }}>Code Segment</th>
                        <th style={{ width: '180px' }}>Parameter</th>
                        <th>Engineering Meaning</th>
                      </tr>
                    </thead>
                    <tbody>
                      {decodedPart.segments.map((segItem, idx) => (
                        <tr key={`${segItem.part}-${idx}`}>
                          <td style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, color: 'var(--color-accent)' }}>{segItem.part}</td>
                          <td style={{ fontWeight: 600 }}>{segItem.label}</td>
                          <td>{segItem.meaning}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {decodedPart.notes?.length > 0 && (
                  <ul style={{ marginTop: 'var(--space-md)', paddingLeft: '18px', fontSize: '13px', color: 'var(--color-text-secondary)', lineHeight: 1.7 }}>
                    {decodedPart.notes.map((note, idx) => (
                      <li key={idx}>{note}</li>
                    ))}
                  </ul>
                )}
                <p style={{ marginTop: 'var(--space-md)', fontSize: '13px', color: 'var(--color-text-muted)' }}>
                  {baseDevice && (
                    <>
                      Compare all <Link href={`/fpga/${baseDevice.slug}`}>{baseDevice.basePart} packages &amp; speed grades ({baseDevice.count} variants)</Link>
                      {' · '}
                    </>
                  )}
                  {decodedPart.seriesSlug && (
                    <>
                      Explore family sourcing: <Link href={`/fpga-sourcing/${decodedPart.seriesSlug}`}>{decodedPart.family} Sourcing Hub</Link>
                      {' · '}
                    </>
                  )}
                  Decode another suffix in the <Link href={`/tools/fpga-part-number-decoder?part=${encodeURIComponent(product.partNumber)}`} rel="nofollow">FPGA Part Number Decoder</Link>.
                </p>
              </section>
            )}

            {/* Technical Specifications.
                Rows whose value is a feed placeholder are dropped rather than
                rendered as "Operating Temperature | -". Supplier feeds pad their
                whole key set on every row, so 76,463 products carried 8+ such
                rows: they make a page look specified when it is not, and they
                are the same placeholders the description generator and the
                quality score already learned to ignore. A product whose specs
                are ALL placeholders now renders no table at all instead of an
                empty-looking one. */}
            {specEntries.length > 0 && (
              <div className="product-section" id="product-specs">
                <h2 className="product-section-title">{product.partNumber} Technical Specifications</h2>
                <div className="table-wrapper">
                  <table className="table specs-table" id="specs-table">
                    <tbody>
                      {specEntries.map(([key, value]) => (
                        <tr key={key}>
                          <td style={{ fontWeight: 600, color: 'var(--color-text-primary)', width: '200px' }}>
                            {key}
                          </td>
                          <td>{value}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Datasheet / Official Documentation */}
            {resolvedDoc && (
              <div className="product-section">
                <h2 className="product-section-title">Documentation</h2>
                <a href={resolvedDoc.url} target="_blank" rel="noopener noreferrer" className="btn btn-secondary">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                    <polyline points="14 2 14 8 20 8" />
                    <line x1="16" y1="13" x2="8" y2="13" />
                    <line x1="16" y1="17" x2="8" y2="17" />
                  </svg>
                  {resolvedDoc.buttonLabel}
                </a>
              </div>
            )}

            {/* Rich Product Description — multi-paragraph, data-driven */}
            <div className="product-section" id="product-description">
              <h2 className="product-section-title">{product.partNumber} Overview &amp; Lifecycle</h2>
              {product.catalogFamily && <p>Series: <Link href={isStratixV ? '/series/altera-stratix-v' : (decodedPart?.seriesSlug ? `/fpga-sourcing/${decodedPart.seriesSlug}` : `/manufacturer/${manufacturerSlug}`)}>{product.catalogFamily}</Link></p>}
              {product.productType && <p>Product type: {product.productType}</p>}
              {product.lifecycleBasis && <p>Lifecycle evidence: {product.lifecycleBasis}</p>}
              {product.pdnReplacement && <p>Replacement code per PDN: {product.pdnReplacement}. Verify compatibility and factory status.</p>}
              {pilot?.spec && !['invalid', 'partial'].includes(product.pnSyntax) && (
                <table className="table specs-table"><tbody>{pilot.spec.map(([key, value]) => <tr key={key}><th>{key}</th><td>{value}</td></tr>)}</tbody></table>
              )}
              {curatedSeo && (
                <div className="product-rich-desc">
                  {curatedSeo.overview.map((paragraph, index) => (
                    <p key={`curated-overview-${index}`} style={{ fontSize: '14px', color: 'var(--color-text-secondary)', lineHeight: 1.8, marginBottom: 'var(--space-md)' }}>
                      {paragraph}
                    </p>
                  ))}
                  <h3>{curatedSeo.source ? 'Source-checked product identity' : 'Product identity'}</h3>
                  <table className="table" style={{ marginBottom: 'var(--space-md)' }}>
                    <tbody>
                      <tr><th>Manufacturer part number</th><td>{product.partNumber}</td></tr>
                      <tr><th>Manufacturer</th><td>{product.manufacturer}</td></tr>
                      <tr><th>Product type</th><td>{curatedSeo.productType}</td></tr>
                      {product.packageType && <tr><th>Package</th><td>{product.packageType}</td></tr>}
                      <tr><th>Catalogue lifecycle</th><td>{getStatusInfo(displayProduct.status, displayProduct).label}</td></tr>
                      {curatedSeo.manufacturerStatus && <tr><th>Manufacturer status</th><td>{curatedSeo.manufacturerStatus}</td></tr>}
                      {curatedSeo.source && <tr><th>Technical source checked</th><td>{curatedSeo.source.checkedAt}</td></tr>}
                    </tbody>
                  </table>
                  {curatedSeo.facts.length > 0 && (
                    <ul>
                      {curatedSeo.facts.map(fact => <li key={fact}>{fact}</li>)}
                    </ul>
                  )}
                  {curatedSeo.engineeringNotes.length > 0 && (
                    <>
                      <h3>Engineering notes</h3>
                      <ul>
                        {curatedSeo.engineeringNotes.map(item => <li key={item}>{item}</li>)}
                      </ul>
                    </>
                  )}
                  {curatedSeo.applications.length > 0 && (
                    <>
                      <h3>Where this part fits</h3>
                      <ul>
                        {curatedSeo.applications.map(item => <li key={item}>{item}</li>)}
                      </ul>
                    </>
                  )}
                  <h3>Selection and replacement checks</h3>
                  <ul>
                    {curatedSeo.guidance.map(item => <li key={item}>{item}</li>)}
                  </ul>
                  {curatedSeo.source && (
                    <p style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>
                      Technical reference:{' '}
                      <a href={curatedSeo.source.url} target="_blank" rel="noopener noreferrer">
                        {curatedSeo.source.label}
                      </a>{' '}
                      (checked {curatedSeo.source.checkedAt}).
                    </p>
                  )}
                  {curatedSeo.notice && (
                    <p style={{ fontSize: '13px', color: 'var(--color-warning, #9a6700)', fontWeight: 600 }}>
                      Lifecycle notice: {curatedSeo.notice}
                    </p>
                  )}
                </div>
              )}
              <div className="product-rich-desc">
                {richDescParagraphs.map((para, i) => (
                  <p key={i} style={{ fontSize: '14px', color: 'var(--color-text-secondary)', lineHeight: 1.8, marginBottom: 'var(--space-md)' }}>
                    {para}
                  </p>
                ))}
              </div>
              {contextualGuides.length > 0 && (
                <div style={{ marginTop: 'var(--space-md)', paddingTop: 'var(--space-md)', borderTop: '1px solid var(--color-border)', fontSize: '13px', color: 'var(--color-text-secondary)' }}>
                  <strong style={{ color: 'var(--color-text-primary)' }}>Engineering &amp; sourcing guides:</strong>{' '}
                  {contextualGuides.map((guide, idx) => (
                    <span key={guide.slug}>
                      {idx > 0 && ' · '}
                      <Link href={`/blog/${guide.slug}`}>{guide.title}</Link>
                    </span>
                  ))}
                </div>
              )}
            </div>

            {/* Application Areas — SEO internal linking + long-tail keywords */}
            {applicationAreas.length > 0 && (
              <div className="product-section" id="product-applications">
                <h2 className="product-section-title">Application Areas</h2>
                <div className="product-app-areas">
                  {applicationAreas.map(area => (
                    <span key={area} className="product-app-tag">
                      {area}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* FAQ — data-driven, unique per product */}
            {faqs.length > 0 && (
              <div className="product-section" id="product-faq">
                <h2 className="product-section-title">Frequently Asked Questions</h2>
                <div className="product-faq-list">
                  {faqs.map((faq, i) => (
                    <details key={i} className="product-faq-item" open={i === 0}>
                      <summary className="product-faq-q">{faq.q}</summary>
                      <p className="product-faq-a">{faq.a}</p>
                    </details>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Sidebar: Actions */}
          <aside className="product-sidebar">
            <div className="card sidebar-action-card">
              <div style={{ textAlign: 'center', marginBottom: 'var(--space-lg)' }}>
                <div style={{ fontSize: '16px', color: 'var(--color-text-muted)' }}>Request a quote</div>
              </div>

              {/* Quantity + RFQ actions (client component: the quantity has to
                  reach both the cart and the RFQ link) */}
              <ProductQuantityActions
                partNumber={product.partNumber}
                manufacturer={product.manufacturer}
                moq={product.moq}
              />

              <div style={{ marginTop: 'var(--space-lg)', paddingTop: 'var(--space-md)', borderTop: '1px solid var(--color-border)' }}>
                <div className="sidebar-info-row">
                  <span>✓</span><span>Originality & lot review</span>
                </div>
                <div className="sidebar-info-row">
                  <span>▣</span>
                  <span>{!product.moq || product.moq <= 1 ? 'No Minimum Order Quantity' : `Minimum order: ${formatInt(product.moq)}`}</span>
                </div>
                <div className="sidebar-info-row">
                  <span>➤</span><span>{hasConfirmedStock(product) ? 'Same-Day Dispatch Available' : 'Sourcing & Lead-Time Confirmation'}</span>
                </div>
                <div className="sidebar-info-row">
                  <span>◈</span><span>Quality Inspection & Testing</span>
                </div>
              </div>
            </div>
          </aside>
        </div>

        {/* Related Products */}
        {relatedProducts.length > 0 && (
          <div className="product-section" id="product-related" style={{ marginTop: 'var(--space-2xl)' }}>
            <div className="section-header">
              <h2 className="section-title">{product.partNumber} Equivalents, Alternatives &amp; Related Parts</h2>
              {product.category && (
                <Link href={`/category/${product.category.slug}`} prefetch={false} className="view-all">
                  View All {product.category.name} →
                </Link>
              )}
            </div>
            {baseDevice && (
              <p style={{ fontSize: '13px', color: 'var(--color-text-secondary)', marginBottom: 'var(--space-md)' }}>
                Looking for a drop-in speed-grade, temperature-grade, or package alternative for <strong>{product.partNumber}</strong>? Compare all {baseDevice.count} {baseDevice.basePart} ordering variants in the{' '}
                <Link href={`/fpga/${baseDevice.slug}`}>{baseDevice.basePart} Equivalents &amp; Package Matrix</Link>.
              </p>
            )}
            <div className="table-wrapper">
              <table className="table" id="related-products-table">
                <thead>
                  <tr>
                    <th>Part Number</th>
                    <th>Manufacturer</th>
                    <th>Description</th>
                    <th>Stock</th>
                    <th>Price</th>
                    <th>Status</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {relatedProducts.map((rp) => (
                    <tr key={`${rp.manufacturer}:${rp.partNumber}`}>
                      <td className="part-number">
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          <ProductIcon product={rp} size={28} />
                          <Link href={productPath(rp.partNumber, rp.manufacturer)}>{rp.partNumber}</Link>
                        </div>
                      </td>
                      <td>{rp.manufacturer}</td>
                      <td style={{ maxWidth: '300px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {rp.listingDescription}
                      </td>
                      <td>
                        <span className={hasConfirmedStock(rp) ? 'text-success' : 'text-muted'}>
                          {getAvailabilityText(rp)}
                        </span>
                      </td>
                      <td style={{ fontWeight: 600 }}>
                        {'RFQ'}
                      </td>
                      <td><StatusBadge product={rp} /></td>
                      <td>
                        <AddToRfqButton
                          partNumber={rp.partNumber}
                          manufacturer={rp.manufacturer}
                          variant="small"
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* More from same manufacturer — internal linking */}
        {sameManufacturerProducts.length > 0 && product.manufacturer && (
          <div style={{ marginTop: 'var(--space-2xl)' }}>
            <div className="section-header" style={{ marginBottom: 'var(--space-md)' }}>
              <h2 className="product-section-title">More from {product.manufacturer}</h2>
              {manufacturerRecord && (
                <Link href={`/manufacturer/${manufacturerSlug}`} className="view-all" style={{ fontSize: '13px' }}>
                  View All {product.manufacturer} →
                </Link>
              )}
            </div>
            <div style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))',
              gap: 'var(--space-md)',
            }}>
              {sameManufacturerProducts.map(sp => (
                <Link
                  key={sp.partNumber}
                  href={productPath(sp.partNumber, product.manufacturer)}
                  className="card"
                  style={{ padding: 'var(--space-md)', textDecoration: 'none', transition: 'border-color 0.2s' }}
                >
                  <div style={{ fontWeight: 700, color: 'var(--color-accent)', fontSize: '13px', fontFamily: 'var(--font-mono)' }}>
                    {sp.partNumber}
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', marginTop: '4px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {sp.listingDescription}
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 'var(--space-sm)', fontSize: '12px' }}>
                    <span className={hasConfirmedStock(sp) ? 'text-success' : 'text-muted'}>
                      {getAvailabilityText(sp, { includeUnit: true })}
                    </span>
                    <span style={{ fontWeight: 600 }}>
                      {'RFQ'}
                    </span>
                  </div>
                </Link>
              ))}
            </div>
          </div>
        )}
      </div>
    </>
  );
}
