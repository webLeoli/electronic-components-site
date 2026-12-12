import Link from 'next/link';
import { notFound, permanentRedirect } from 'next/navigation';
import prisma from '@/lib/db';
import { SITE_NAME, SITE_URL, productPath, getAvailabilityText, hasConfirmedStock } from '@/lib/seo';
import { buildSeriesWhere, getFpgaSeriesBySlug } from '@/lib/fpga-growth';
import { getBaseDevicesBySeries } from '@/lib/fpga-base-devices';
import { getStatusInfo } from '@/lib/product-status';
import { formatInt } from '@/lib/text';
import { formatListingDescription, rfqProduct } from '@/lib/catalog-policy';

// On-demand ISR: built on first hit, then revalidated hourly.
export const revalidate = 3600;

export async function generateStaticParams() {
  return [];
}

export async function generateMetadata({ params }) {
  const { slug } = await params;
  const series = getFpgaSeriesBySlug(slug.toLowerCase());
  if (!series) return { title: 'FPGA Series Not Found', robots: { index: false, follow: false } };

  const description = `${series.intro} RFQ support for stock, date code, package, lead time, MOQ, and alternates.`;
  const canonical = `${SITE_URL}/fpga-sourcing/${series.slug}`;

  return {
    title: series.title,
    description,
    alternates: { canonical },
    openGraph: {
      title: `${series.title} | ${SITE_NAME}`,
      description,
      url: canonical,
      siteName: SITE_NAME,
      type: 'website',
      images: [{ url: `${SITE_URL}/og-image.png`, width: 1200, height: 630, alt: series.title }],
    },
    twitter: {
      card: 'summary_large_image',
      title: `${series.title} | ${SITE_NAME}`,
      description,
      images: [`${SITE_URL}/og-image.png`],
    },
  };
}

async function getSeriesPageData(series) {
  const where = buildSeriesWhere(series);
  const [total, inStock, constrained, products] = await Promise.all([
    prisma.product.count({ where }),
    prisma.product.count({ where: buildSeriesWhere(series, { stockedOnly: true }) }),
    prisma.product.count({
      where: {
        AND: [
          where,
          { status: { in: ['obsolete', 'eol', 'nrnd'] } },
        ],
      },
    }),
    prisma.product.findMany({
      where,
      select: {
        partNumber: true,
        manufacturer: true,
        description: true,
        packageType: true,
        mountType: true,
        stock: true,
        minPrice: true,
        status: true,
        lifecycle: true,
        lifecycleConfidence: true,
        engineeringSample: true,
        leadTime: true,
        category: { select: { slug: true, name: true } },
      },
      orderBy: [{ indexable: 'desc' }, { stock: 'desc' }, { qualityScore: 'desc' }, { partNumber: 'asc' }],
      take: 40,
    }),
  ]);

  return {
    total,
    inStock,
    constrained,
    products: products.map(product => ({
      ...rfqProduct(product),
      listingDescription: formatListingDescription(product),
    })),
  };
}


export default async function FpgaSeriesPage({ params }) {
  const { slug } = await params;
  const series = getFpgaSeriesBySlug(slug.toLowerCase());
  if (!series) notFound();
  if (slug !== series.slug) permanentRedirect(`/fpga-sourcing/${series.slug}`);

  const { total, inStock, constrained, products } = await getSeriesPageData(series);
  const baseDevices = getBaseDevicesBySeries(series.slug, 24);

  const breadcrumbJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: 'Home', item: SITE_URL },
      { '@type': 'ListItem', position: 2, name: 'FPGA and CPLD Sourcing', item: `${SITE_URL}/fpga-sourcing` },
      { '@type': 'ListItem', position: 3, name: series.shortTitle },
    ],
  };

  const itemListJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'ItemList',
    name: series.title,
    numberOfItems: total,
    itemListElement: products.slice(0, 10).map((product, index) => ({
      '@type': 'ListItem',
      position: index + 1,
      name: product.partNumber,
      url: `${SITE_URL}${productPath(product.partNumber, product.manufacturer)}`,
    })),
  };

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(itemListJsonLd) }} />

      <div className="container" style={{ paddingTop: 'var(--space-lg)', paddingBottom: 'var(--space-3xl)' }}>
        <nav className="breadcrumb" aria-label="Breadcrumb">
          <Link href="/">Home</Link>
          <span className="separator">/</span>
          <Link href="/fpga-sourcing">FPGA Sourcing</Link>
          <span className="separator">/</span>
          <span style={{ color: 'var(--color-text-primary)' }}>{series.shortTitle}</span>
        </nav>

        <section className="series-detail-hero">
          <div>
            <span className="series-family">{series.family}</span>
            <h1>{series.title}</h1>
            <p>{series.intro}</p>
            <div className="series-intent-row">
              {series.searchIntent.split(',').map(term => (
                <span key={term.trim()}>{term.trim()}</span>
              ))}
            </div>
          </div>
          <aside className="series-detail-card">
            {total > 0 && <div><strong>{formatInt(total)}</strong><span>matching part numbers</span></div>}
            <div><strong>RFQ</strong><span>availability on request</span></div>
            {constrained > 0 && <div><strong>{formatInt(constrained)}</strong><span>EOL/obsolete/NRND</span></div>}
            <Link href={`/rfq?category=${encodeURIComponent(series.shortTitle)}`} rel="nofollow" className="btn btn-primary">Request {series.shortTitle} Quote</Link>
          </aside>
        </section>

        <section className="product-procurement-strip">
          <div>
            <strong>Before you buy: verify the exact lot.</strong>
            <span>{SITE_NAME} confirms package, speed grade, date code, MOQ, lead time, and acceptable alternates before order commitment.</span>
          </div>
          <div className="product-procurement-actions">
            <Link href={`/rfq?category=${encodeURIComponent(series.shortTitle)}`} rel="nofollow" className="btn btn-primary btn-sm">Send RFQ</Link>
            <Link href="/bom" className="btn btn-secondary btn-sm">Upload BOM</Link>
          </div>
        </section>

        {products.length > 0 ? (
          <div className="table-wrapper">
            <table className="table">
              <thead>
                <tr>
                  <th>Part Number</th>
                  <th>Manufacturer</th>
                  <th>Description</th>
                  <th>Package</th>
                  <th>Stock</th>
                  <th>Lead Time</th>
                  <th>Status</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {products.map(product => (
                  <tr key={product.partNumber}>
                    <td className="part-number">
                      <Link href={productPath(product.partNumber, product.manufacturer)}>{product.partNumber}</Link>
                    </td>
                    <td>{product.manufacturer}</td>
                    <td style={{ maxWidth: '360px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {product.listingDescription || `${product.partNumber} programmable logic component`}
                    </td>
                    <td>{product.packageType || 'Confirm'}</td>
                    <td>
                      <span className={hasConfirmedStock(product) ? 'text-success' : 'text-muted'}>
                        {getAvailabilityText(product)}
                      </span>
                    </td>
                    <td>{product.leadTime || 'Confirm in quote'}</td>
                    <td>
                      <span className={`badge ${getStatusInfo(product.status, product).badgeClass}`}>
                        {getStatusInfo(product.status, product).short}
                      </span>
                    </td>
                    <td><Link href={`/rfq?part=${encodeURIComponent(product.partNumber)}`} rel="nofollow" className="btn btn-outline btn-sm">Verify</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-state">
            <h2>No listed products yet</h2>
            <p>Send the exact {series.shortTitle} part number and our sourcing team will verify availability.</p>
            <Link href={`/rfq?category=${encodeURIComponent(series.shortTitle)}`} rel="nofollow" className="btn btn-primary">Submit RFQ</Link>
          </div>
        )}

        {baseDevices.length > 0 && (
          <section className="product-section" style={{ marginBottom: 'var(--space-xl)' }}>
            <h2 className="product-section-title">Browse {series.shortTitle} by Base Device</h2>
            <p style={{ fontSize: '14px', color: 'var(--color-text-muted)', marginBottom: 'var(--space-md)' }}>
              Open a base device matrix to compare every package, speed grade, and temperature variant in one table.
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-sm)' }}>
              {baseDevices.map(dev => (
                <Link key={dev.slug} href={`/fpga/${dev.slug}`} className="card" style={{ padding: '12px 14px', textDecoration: 'none' }}>
                  <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, fontSize: '13px', color: 'var(--color-accent)' }}>
                    {dev.basePart}
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', marginTop: '2px' }}>
                    {dev.count} ordering codes
                  </div>
                </Link>
              ))}
            </div>
          </section>
        )}

        <section className="series-risk-section">
          <h2>How to reduce sourcing risk for {series.shortTitle}</h2>
          <div className="series-risk-grid">
            <div>
              <h3>Match the full ordering code</h3>
              <p>Package, speed grade, temperature range, and lead finish can change whether a device is usable in an existing board.</p>
            </div>
            <div>
              <h3>Ask for lot-level evidence</h3>
              <p>For older FPGA and CPLD parts, request date code, packaging condition, traceability notes, and inspection scope before purchase.</p>
            </div>
            <div>
              <h3>Check approved alternates early</h3>
              <p>When the exact part is constrained, pre-approved alternates or same-family package equivalents can protect repair and production timelines.</p>
            </div>
          </div>
          <p style={{ marginTop: 'var(--space-lg)', fontSize: '14px', color: 'var(--color-text-secondary)' }}>
            Engineering resources:{' '}
            {series.guideSlug && (
              <>
                <Link href={`/blog/${series.guideSlug}`}>{series.guideTitle || `${series.shortTitle} Sourcing Guide`}</Link>
                {' · '}
              </>
            )}
            <Link href="/tools/fpga-part-number-decoder">FPGA Part Number Decoder</Link>
            {' · '}
            <Link href="/blog/idea-std-1010-counterfeit-detection-guide">IDEA-STD-1010 Counterfeit Inspection Standard</Link>
          </p>
        </section>
      </div>
    </>
  );
}
