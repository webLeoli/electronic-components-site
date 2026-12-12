import Link from 'next/link';
import LatestBlogPosts from '@/components/LatestBlogPosts';
import { formatCount } from '@/lib/text';
import prisma from '@/lib/db';
import { productPath, SITE_NAME, SITE_URL, SITE_DESC, SITE_TAGLINE, hasConfirmedStock, getAvailabilityText } from '@/lib/seo';
import CategoryIcon from '@/components/CategoryIcon';
import { ProductIcon } from '@/components/ProductImage';
import { FALLBACK_CATEGORIES, FALLBACK_PARTS, FALLBACK_BRANDS } from '@/lib/fallbacks';
import { DISTRIBUTOR_BRANDS, isDistributorBrand } from '@/lib/manufacturer-canonical';
import { buildProgrammableLogicWhere, getFpgaSeries } from '@/lib/fpga-growth';
import { getSubsystems } from '@/lib/robotics-growth';
import { getStatusInfo } from '@/lib/product-status';
import { getSiteStats } from '@/lib/site-stats';
import { TIER1_CATEGORY_SLUGS } from '@/lib/index-tier';
import { unstable_cache } from 'next/cache';


export const revalidate = 300;

const HOME_TITLE = `Independent FPGA Distributor for Obsolete & Legacy Parts | ${SITE_NAME}`;

export const metadata = {
  title: { absolute: HOME_TITLE },
  description: SITE_DESC,
  alternates: { canonical: SITE_URL },
  openGraph: {
    title: HOME_TITLE,
    description: SITE_DESC,
    url: SITE_URL,
    siteName: SITE_NAME,
    type: 'website',
    images: [{ url: `${SITE_URL}/og-image.png`, width: 1200, height: 630, alt: HOME_TITLE }],
  },
  twitter: {
    card: 'summary_large_image',
    title: HOME_TITLE,
    description: SITE_DESC,
    images: [`${SITE_URL}/og-image.png`],
  },
};


const FEATURES = [
  { icon: 'QA', title: 'Verified Supply', desc: 'Inspection, traceability review, and source checks before order confirmation.' },
  { icon: '24', title: '24h RFQ Response', desc: 'Send a part number or BOM and receive availability, lead time, and quote options.' },
  { icon: 'MOQ', title: 'Flexible Quantity', desc: 'Support for prototypes, repairs, spot buys, and production replenishment.' },
  { icon: 'ALT', title: 'Alternate Sourcing', desc: 'Lifecycle-aware suggestions for obsolete, EOL, and constrained components.' },
];

const DAILY_ROTATION_SIZE = 8;
const PRODUCT_SELECT = {
  id: true,
  partNumber: true,
  manufacturer: true,
  stock: true,
  minPrice: true,
  status: true,
  lifecycle: true,
  lifecycleConfidence: true,
  engineeringSample: true,
  packageType: true,
  leadTime: true,
  category: { select: { name: true } },
};

const FPGA_SERIES_SHORTCUTS = getFpgaSeries().slice(0, 8);
const ROBOTICS_SUBSYSTEM_SHORTCUTS = getSubsystems();

// Default curated FPGA & CPLD part numbers (B4). Overridden by AdminSetting
// `homepage_featured_parts` (newline or comma separated part numbers).
const DEFAULT_FEATURED_PARTS = [
  'XC6SLX9-2TQG144C',
  'XC7A35T-1CPG236C',
  'XC3S500E-4FTG256I',
  'XC7K325T-2FFG900I',
  'EP4CE22E22C8N',
  '5SGXEA7N2F45C2N',
  'LCMXO2-7000HE-4TG144C',
  'A3P250-VQG100I',
];

const FEATURED_OEM_ALLOWLIST = [
  'Xilinx', 'AMD', 'Altera', 'Intel', 'Lattice Semiconductor', 'Lattice',
  'Microchip', 'Microsemi', 'Actel', 'Atmel', 'QuickLogic', 'Efinix', 'Gowin', 'Achronix',
];

function parseFeaturedPartNumbers(raw) {
  if (!raw) return [];
  return String(raw)
    .split(/[\r\n,;]+/)
    .map(s => s.trim())
    .filter(Boolean);
}

const getFeaturedProducts = unstable_cache(
  async () => {
    let configuredParts = [];
    try {
      const setting = await prisma.adminSetting.findUnique({
        where: { key: 'homepage_featured_parts' },
        select: { value: true },
      });
      configuredParts = parseFeaturedPartNumbers(setting?.value);
    } catch {}

    const targetList = configuredParts.length > 0 ? configuredParts : DEFAULT_FEATURED_PARTS;
    const matched = await prisma.product.findMany({
      where: {
        partNumber: { in: targetList },
        duplicateOfId: null,
        catalogState: 'active',
      },
      select: PRODUCT_SELECT,
    });

    // Preserve configured order and deduplicate by partNumber
    const byPn = new Map();
    for (const row of matched) {
      if (!byPn.has(row.partNumber)) byPn.set(row.partNumber, row);
    }
    const ordered = [];
    for (const pn of targetList) {
      const hit = byPn.get(pn);
      if (hit) ordered.push(hit);
      if (ordered.length >= DAILY_ROTATION_SIZE) break;
    }

    if (ordered.length < DAILY_ROTATION_SIZE) {
      const seen = new Set(ordered.map(p => p.partNumber));
      const fallback = await prisma.product.findMany({
        where: {
          duplicateOfId: null,
          catalogState: 'active',
          category: { slug: { in: TIER1_CATEGORY_SLUGS } },
          manufacturer: { in: FEATURED_OEM_ALLOWLIST },
          ...(seen.size ? { partNumber: { notIn: Array.from(seen) } } : {}),
        },
        select: PRODUCT_SELECT,
        orderBy: [{ qualityScore: 'desc' }, { partNumber: 'asc' }],
        take: DAILY_ROTATION_SIZE - ordered.length,
      });
      ordered.push(...fallback);
    }

    return ordered;
  },
  ['homepage-featured-products-v1'],
  { revalidate: 3600, tags: ['homepage', 'homepage-products'] }
);

// Fetch dynamic data from database (cached for 5 minutes)
const getHomeData = unstable_cache(
  async () => {
    try {
      const [siteStats, popularProducts, rawManufacturers] = await Promise.all([
        getSiteStats(),
        getFeaturedProducts(),
        // Homepage equity goes to real OEM brands with active products
        prisma.$queryRawUnsafe(`
          SELECT m.name, m.slug
          FROM "Manufacturer" m
          INNER JOIN (
            SELECT "manufacturer", COUNT(*)::int AS cnt
            FROM "Product"
            WHERE "duplicateOfId" IS NULL AND "catalogState" = 'active'
            GROUP BY "manufacturer"
          ) p ON p."manufacturer" = m.name
          WHERE p.cnt > 0
          ORDER BY p.cnt DESC
          LIMIT 40
        `),
      ]);
      const manufacturers = rawManufacturers.filter(m => !isDistributorBrand(m.name)).slice(0, 24);

      return {
        categories: siteStats.rootCategories,
        popularProducts: popularProducts.length > 0 ? popularProducts : null,
        manufacturers: manufacturers.length > 0 ? manufacturers : null,
        totalProducts: siteStats.totalProducts,
        totalManufacturers: siteStats.totalManufacturers,
      };
    } catch (e) {
      console.error('Homepage data fetch error:', e.message);
      return {
        categories: FALLBACK_CATEGORIES,
        popularProducts: null,
        manufacturers: null,
        totalProducts: 490000,
        totalManufacturers: 275,
      };
    }
  },
  ['homepage-data-v4'],
  { revalidate: 300, tags: ['homepage', 'site-stats'] }
);



export default async function HomePage() {
  const { categories, popularProducts, manufacturers, totalProducts, totalManufacturers } = await getHomeData();

  const parts = popularProducts || FALLBACK_PARTS;
  const brands = manufacturers || FALLBACK_BRANDS.map(b => ({ name: b, slug: b.toLowerCase().replace(/[\s\/]+/g, '-') }));

  const orgJsonLd = (await import('@/lib/seo')).generateOrganizationJsonLd();
  const websiteJsonLd = (await import('@/lib/seo')).generateWebSiteJsonLd();

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(orgJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(websiteJsonLd) }} />

      <section className="hero b2b-hero" id="hero-section">
        <div className="container">
          <div className="hero-content b2b-hero-grid">
            <div className="b2b-hero-copy">
              <div className="eyebrow">FPGA/CPLD sourcing specialist</div>
            <h1 className="animate-fade-in">
              Independent <span className="highlight">FPGA distributor and supplier</span> for obsolete and legacy parts
            </h1>
            <p className="animate-fade-in animate-fade-in-delay-1">
              Search {formatCount(totalProducts)} part numbers with deep programmable logic coverage across Xilinx, Altera, Intel, Lattice, Actel, and Microchip. Verify stock, date code, package, lead time, MOQ, and alternates before purchase.
            </p>

            <form className="hero-search animate-fade-in animate-fade-in-delay-2" action="/search" method="GET" role="search" id="hero-search-form">
              <svg className="search-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <circle cx="11" cy="11" r="8" />
                <path d="M21 21l-4.35-4.35" />
              </svg>
              <input type="search" name="q" className="input" placeholder="Enter FPGA part number, e.g. XC6SLX9 or EP4CE22..." id="hero-search-input" />
              <button type="submit" className="search-btn" id="hero-search-btn">Search FPGA Parts</button>
            </form>
            <div className="hero-actions">
              <Link href="/rfq?category=FPGA%20and%20CPLD" rel="nofollow" className="btn btn-primary btn-lg">Request FPGA Quote</Link>
              <Link href="/bom" className="btn btn-secondary btn-lg">Upload BOM</Link>
            </div>
            </div>

            <div className="hero-stats animate-fade-in animate-fade-in-delay-3">
              <div className="hero-stat">
                <div className="hero-stat-value">{formatCount(totalProducts)}</div>
                <div className="hero-stat-label">Searchable part numbers</div>
              </div>
              <div className="hero-stat">
                <div className="hero-stat-value">{formatCount(totalManufacturers)}</div>
                <div className="hero-stat-label">Manufacturers</div>
              </div>
              <div className="hero-stat">
                <div className="hero-stat-value">24h</div>
                <div className="hero-stat-label">Target RFQ reply</div>
              </div>
              <div className="hero-stat">
                <div className="hero-stat-value">FPGA</div>
                <div className="hero-stat-label">CPLD and logic focus</div>
              </div>
              <div className="hero-rfq-panel">
                <h2>FPGA quote workflow</h2>
                <ol>
                  <li><span>1</span>Search exact ordering code or upload a BOM</li>
                  <li><span>2</span>Confirm package, speed grade, quantity, and date-code needs</li>
                  <li><span>3</span>Receive stock, lead time, MOQ, alternates, and quote options</li>
                </ol>
                <Link href="/rfq?category=FPGA%20and%20CPLD" rel="nofollow" className="btn btn-primary">Start FPGA RFQ</Link>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="home-service-nav" aria-label="Sourcing shortcuts">
        <div className="container">
          <div className="home-service-nav-grid">
            <Link href="/fpga-sourcing" className="home-service-nav-item">
              <span>FPGA</span>
              <strong>Legacy FPGA/CPLD sourcing</strong>
            </Link>
            <Link href="/robotics-sourcing" className="home-service-nav-item">
              <span>Robotics</span>
              <strong>Chinese alternatives for robot BOMs</strong>
            </Link>
            <Link href="/manufacturers" className="home-service-nav-item">
              <span>Brands</span>
              <strong>Xilinx, Altera, Lattice lines</strong>
            </Link>
            <Link href="/rfq" className="home-service-nav-item primary">
              <span>RFQ</span>
              <strong>Get targeted quotations</strong>
            </Link>
            <Link href="/blog" className="home-service-nav-item">
              <span>Insights</span>
              <strong>Lifecycle and sourcing guides</strong>
            </Link>
          </div>
        </div>
      </section>

      {/* Popular Parts Table */}
      <section className="section" id="popular-parts-section">
        <div className="container">
          <div className="section-header">
            <div>
              <h2 className="section-title">Featured FPGA and CPLD parts</h2>
              <p className="section-subtitle">Programmable logic quote targets with package, ordering-code, and lifecycle signals</p>
            </div>
            <Link href="/fpga-sourcing" className="view-all">View FPGA Sourcing</Link>
          </div>

          <div className="table-wrapper">
            <table className="table catalog-table" role="table" id="popular-parts-table">
              <thead>
                <tr>
                  <th>Part Number</th>
                  <th>Manufacturer</th>
                  <th>Category</th>
                  <th>Package</th>
                  <th>Stock</th>
                  <th>Unit Price</th>
                  <th>Status</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {parts.map((part) => (
                  <tr key={part.partNumber}>
                    <td data-label="Part" className="part-number">
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <ProductIcon product={part} size={28} />
                        <Link href={productPath(part.partNumber, part.manufacturer)}>{part.partNumber}</Link>
                      </div>
                    </td>
                    <td data-label="Manufacturer">{part.manufacturer}</td>
                    <td data-label="Category">{part.category?.name || '-'}</td>
                    <td data-label="Package">{part.packageType || 'Check'}</td>
                    <td data-label="Availability">
                      <span className={hasConfirmedStock(part) ? 'text-success' : 'text-muted'}>
                        {getAvailabilityText(part)}
                      </span>
                    </td>
                    <td data-label="Price" style={{ fontWeight: 600 }}>
                    {'RFQ'}
                    </td>
                    <td data-label="Lifecycle">
                      <span className={`badge ${getStatusInfo(part.status, part).badgeClass}`}>
                        {getStatusInfo(part.status, part).short}
                      </span>
                    </td>
                    <td className="catalog-row-action">
                      <Link href={`/rfq?part=${encodeURIComponent(part.partNumber)}`} rel="nofollow" className="btn btn-outline btn-sm">
                        Quote
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* FPGA/CPLD Series */}
      <section className="section" style={{ background: 'var(--color-bg-secondary)' }} id="fpga-series-section">
        <div className="container">
          <div className="section-header">
            <div>
              <h2 className="section-title">High-intent FPGA and CPLD families</h2>
              <p className="section-subtitle">Built for the searches procurement teams use when an exact programmable logic part is constrained.</p>
            </div>
            <Link href="/fpga-sourcing" className="view-all">All FPGA Series</Link>
          </div>

          <div className="series-grid compact">
            {FPGA_SERIES_SHORTCUTS.map(series => (
              <Link href={`/fpga-sourcing/${series.slug}`} key={series.slug} className="series-card">
                <span className="series-family">{series.family}</span>
                <h3>{series.shortTitle}</h3>
                <p>{series.searchIntent}</p>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* Robotics alternatives */}
      <section className="section" id="robotics-sourcing-section">
        <div className="container">
          <div className="section-header">
            <div>
              <h2 className="section-title">Robotics Chinese alternative sourcing</h2>
              <p className="section-subtitle">Cross-reference Western robot BOM parts to vetted Chinese functional alternatives for new and cost-down designs.</p>
            </div>
            <Link href="/robotics-sourcing" className="view-all">Robotics Sourcing</Link>
          </div>

          <div className="series-grid compact">
            {ROBOTICS_SUBSYSTEM_SHORTCUTS.map(subsystem => (
              <Link
                href={subsystem.live ? `/robotics-sourcing/${subsystem.slug}` : `/rfq?category=${encodeURIComponent(subsystem.shortTitle + ' Alternatives')}`}
                rel={subsystem.live ? undefined : 'nofollow'}
                key={subsystem.slug}
                className="series-card"
              >
                <span className="series-family">{subsystem.family}</span>
                <h3>{subsystem.shortTitle}</h3>
                <p>{subsystem.role}</p>
                <div className="series-card-stats">
                  <span>{subsystem.chineseBrands.join(' / ')}</span>
                  <span>{subsystem.live ? 'Guide live' : 'RFQ on request'}</span>
                </div>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* Product Categories */}
      <section className="section" style={{ background: 'var(--color-bg-secondary)' }} id="categories-section">
        <div className="container">
          <div className="section-header">
            <div>
              <h2 className="section-title">Browse supporting component categories</h2>
              <p className="section-subtitle">Use category pages for BOM completion after the FPGA/CPLD sourcing path.</p>
            </div>
            <Link href="/category" className="view-all">All Categories</Link>
          </div>

          <div className="category-grid">
            {categories.map((cat, i) => (
              <Link
                key={cat.slug}
                href={`/category/${cat.slug}`}
                prefetch={false}
                className={`category-card animate-fade-in animate-fade-in-delay-${(i % 4) + 1}`}
              >
                <div className="category-icon"><CategoryIcon slug={cat.slug} size={48} variant="card" /></div>
                <h3>{cat.name}</h3>
                <div className="count">
                  {(cat._count?.products || 0) > 0
                    ? `${formatCount(cat._count.products)} parts`
                    : 'Browse'}
                </div>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* Features / Why Choose Us */}
      <section className="section quality-showcase" id="features-section">
        <div className="container">
          <div className="section-header quality-showcase-header">
            <div>
              <span className="eyebrow">Know our service</span>
              <h2 className="section-title">Quality controls for high-value programmable logic</h2>
              <p className="section-subtitle">Quote decisions supported by inspection, traceability review, and lifecycle-aware sourcing.</p>
            </div>
            <Link href="/quality" className="btn btn-secondary">Quality Assurance</Link>
          </div>

          <div className="features-grid">
            {FEATURES.map((feat, i) => (
              <div key={i} className={`feature-card animate-fade-in animate-fade-in-delay-${i + 1}`}>
                <div className="feature-icon">{feat.icon}</div>
                <h3>{feat.title}</h3>
                <p>{feat.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Manufacturers */}
      <section className="section" style={{ background: 'var(--color-bg-secondary)' }} id="brands-section">
        <div className="container">
          <div className="section-header">
            <div>
              <h2 className="section-title">Manufacturer coverage</h2>
              <p className="section-subtitle">Xilinx, Altera, Intel, Lattice, Microchip, Actel, and broader BOM support across {formatCount(totalManufacturers)} manufacturers</p>
            </div>
            <Link href="/manufacturers" className="view-all">All Manufacturers</Link>
          </div>

          <div className="brands-marquee-wrapper">
            <div className="brands-scroll">
              {/* First set */}
              {brands.map((brand) => (
                <Link key={`a-${brand.name}`} href={`/manufacturer/${brand.slug}`} className="brand-item">
                  {brand.name}
                </Link>
              ))}
              {/* Duplicate set for seamless loop */}
              {brands.map((brand) => (
                <Link key={`b-${brand.name}`} href={`/manufacturer/${brand.slug}`} className="brand-item" aria-hidden="true" rel="nofollow" tabIndex={-1}>
                  {brand.name}
                </Link>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* CTA Section */}
      <section className="section" id="cta-section">
        <div className="container">
          <div className="card-glass" style={{ textAlign: 'center', padding: 'var(--space-3xl) var(--space-2xl)' }}>
            <h2 style={{ fontSize: '28px', fontWeight: 800, marginBottom: 'var(--space-md)' }}>
              Ready to verify an FPGA or CPLD part?
            </h2>
            <p style={{ color: 'var(--color-text-secondary)', maxWidth: '500px', margin: '0 auto var(--space-xl)', fontSize: '16px' }}>
              Send the exact ordering code, target quantity, package preference, date-code requirement, or a full BOM. Our team will confirm stock, lead time, MOQ, pricing, and alternates.
            </p>
            <div style={{ display: 'flex', gap: 'var(--space-md)', justifyContent: 'center', flexWrap: 'wrap' }}>
              <Link href="/rfq?category=FPGA%20and%20CPLD" rel="nofollow" className="btn btn-primary btn-lg">Submit FPGA RFQ</Link>
              <Link href="/contact" className="btn btn-secondary btn-lg">Contact Sales</Link>
            </div>
          </div>
        </div>
      </section>
      <LatestBlogPosts />
    </>
  );
}
