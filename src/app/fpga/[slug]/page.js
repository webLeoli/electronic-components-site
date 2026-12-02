import Link from 'next/link';
import { notFound, permanentRedirect } from 'next/navigation';
import { unstable_cache } from 'next/cache';
import prisma from '@/lib/db';
import { SITE_NAME, SITE_URL, productPath, generateBreadcrumbJsonLd } from '@/lib/seo';
import { decodePartNumber, extractFpgaBasePart } from '@/lib/fpga-part-decode';
import { getAllBaseDevices, getBaseDeviceBySlug, getSiblingBaseDevices } from '@/lib/fpga-base-devices';
import { getFpgaSeriesBySlug } from '@/lib/fpga-series-data';
import { resolveOfficialFamilyDoc } from '@/lib/datasheet-resolver';
import { getStatusInfo } from '@/lib/product-status';

export const revalidate = 3600;
export const dynamicParams = true;

export function generateStaticParams() {
  return getAllBaseDevices().slice(0, 60).map(d => ({ slug: d.slug }));
}

const getBaseDeviceVariants = (basePart) => unstable_cache(
  async () => {
    const rows = await prisma.product.findMany({
      where: {
        catalogState: 'active',
        duplicateOfId: null,
        indexable: true,
        partNumber: { startsWith: basePart },
      },
      select: {
        partNumber: true,
        manufacturer: true,
        packageType: true,
        mountType: true,
        status: true,
        lifecycle: true,
        lifecycleConfidence: true,
        engineeringSample: true,
      },
      orderBy: [{ indexable: 'desc' }, { partNumber: 'asc' }],
      take: 400,
    });
    return rows.filter(row => extractFpgaBasePart(row.partNumber) === basePart);
  },
  ['fpga-base-device-variants-v3', basePart],
  { revalidate: 3600, tags: ['fpga-base-devices', `fpga-base:${basePart}`] }
)();

export async function generateMetadata({ params }) {
  const { slug } = await params;
  const device = getBaseDeviceBySlug(slug);
  if (!device) return { title: 'FPGA Device Not Found', robots: { index: false, follow: false } };

  const c1 = `${device.basePart} (${device.family}) Packages, Speeds & Sourcing`;
  const c2 = `${device.basePart} (${device.family}) Ordering Matrix`;
  const title = c1.length <= 51 ? c1 : c2.length <= 51 ? c2 : `${device.basePart} Ordering Codes & Packages`;
  const description = `Compare ${device.count} ${device.basePart} (${device.vendor} ${device.family}) ordering codes across ${device.packageCount} packages and ${device.speedCount} speed grades. Verify date code and lot provenance via RFQ at ${SITE_NAME}.`;
  const canonical = `${SITE_URL}/fpga/${device.slug}`;

  return {
    title,
    description: description.length <= 160 ? description : description.slice(0, 159).replace(/\s+\S*$/, '') + '.',
    alternates: { canonical },
    openGraph: {
      title: `${device.basePart} (${device.family}) Sourcing Matrix | ${SITE_NAME}`,
      description,
      url: canonical,
      siteName: SITE_NAME,
      type: 'website',
      images: [{ url: `${SITE_URL}/og-image.png`, width: 1200, height: 630, alt: `${device.basePart} ${device.family}` }],
    },
    twitter: {
      card: 'summary_large_image',
      title: `${device.basePart} (${device.family}) Sourcing Matrix | ${SITE_NAME}`,
      description,
      images: [`${SITE_URL}/og-image.png`],
    },
  };
}

function summarizeVariant(row) {
  const decoded = decodePartNumber(row.partNumber);
  const seg = (label) => decoded?.segments?.find(s => s.label === label);
  const pkg = seg('Package')?.part || row.packageType || '—';
  const speed = seg('Speed grade')?.part || seg('Speed')?.part || '—';
  const temp = seg('Temperature grade')?.meaning?.replace(/\s+temperature\s+(grade|range)/i, '') || '—';
  const leadFree = seg('Lead-free')?.part || seg('RoHS / Solder')?.part || '';
  return { row, pkg, speed, temp, leadFree, decoded };
}

export default async function FpgaBaseDevicePage({ params }) {
  const { slug } = await params;
  const device = getBaseDeviceBySlug(slug);
  if (!device) notFound();
  if (slug !== device.slug) permanentRedirect(`/fpga/${device.slug}`);

  const rawVariants = await getBaseDeviceVariants(device.basePart);
  if (rawVariants.length === 0) notFound();

  const variants = rawVariants.map(summarizeVariant);
  const series = device.seriesSlug ? getFpgaSeriesBySlug(device.seriesSlug) : null;
  const isStratixV = /Stratix V/i.test(device.family || '');
  const seriesLink = series
    ? { url: `/fpga-sourcing/${series.slug}`, label: series.shortTitle }
    : isStratixV
      ? { url: '/series/altera-stratix-v', label: 'Altera Stratix V' }
      : null;
  const siblings = getSiblingBaseDevices(device, 10);
  const familyDoc = resolveOfficialFamilyDoc(device.family);

  const uniquePackages = [...new Set(variants.map(v => v.pkg).filter(v => v && v !== '—'))];
  const uniqueSpeeds = [...new Set(variants.map(v => v.speed).filter(v => v && v !== '—'))];
  const uniqueTemps = [...new Set(variants.map(v => v.temp).filter(v => v && v !== '—'))];

  const breadcrumbItems = [
    { name: 'Home', url: '/' },
    { name: 'FPGA Sourcing', url: '/fpga-sourcing' },
    ...(seriesLink ? [{ name: seriesLink.label, url: seriesLink.url }] : []),
    { name: device.basePart },
  ];
  const breadcrumbJsonLd = generateBreadcrumbJsonLd(breadcrumbItems);
  const itemListJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'ItemList',
    name: `${device.basePart} Ordering Codes`,
    numberOfItems: variants.length,
    itemListElement: variants.slice(0, 20).map((v, idx) => ({
      '@type': 'ListItem',
      position: idx + 1,
      name: v.row.partNumber,
      url: `${SITE_URL}${productPath(v.row.partNumber, v.row.manufacturer)}`,
    })),
  };

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(itemListJsonLd) }} />

      <div className="container" style={{ paddingTop: 'var(--space-lg)', paddingBottom: 'var(--space-3xl)' }}>
        <nav className="breadcrumb" aria-label="Breadcrumb">
          {breadcrumbItems.map((item, i) => (
            <span key={item.name} style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-sm)' }}>
              {i > 0 && <span className="separator">/</span>}
              {item.url ? <Link href={item.url}>{item.name}</Link> : <span style={{ color: 'var(--color-text-primary)' }}>{item.name}</span>}
            </span>
          ))}
        </nav>

        <section className="series-detail-hero">
          <div>
            <span className="series-family">{device.vendor} · {device.family}</span>
            <h1>{device.basePart} Ordering Codes &amp; Package Matrix</h1>
            <p>
              Compare {variants.length} orderable {device.basePart} variants across packages, speed grades, and temperature ratings.
              Select an exact ordering code to inspect its full segment breakdown or submit an RFQ for lot and date-code verification.
            </p>
            <div className="series-intent-row">
              {uniquePackages.slice(0, 6).map(pkg => <span key={pkg}>{pkg}</span>)}
              {uniqueTemps.slice(0, 3).map(temp => <span key={temp}>{temp}</span>)}
            </div>
          </div>
          <aside className="series-detail-card">
            <div><strong>{variants.length}</strong><span>orderable part numbers</span></div>
            <div><strong>{uniquePackages.length || '—'}</strong><span>package options</span></div>
            <div><strong>{uniqueSpeeds.length || '—'}</strong><span>speed grades</span></div>
            <Link href={`/rfq?part=${encodeURIComponent(device.basePart)}&category=${encodeURIComponent(device.family)}`} rel="nofollow" className="btn btn-primary">
              Request {device.basePart} Quote
            </Link>
          </aside>
        </section>

        <section className="product-procurement-strip">
          <div>
            <strong>Verifying an alternate suffix for {device.basePart}?</strong>
            <span>Package footprint, speed-grade polarity, temperature range, and RoHS solder finish must match your board qualification before substitution.</span>
          </div>
          <div className="product-procurement-actions">
            {familyDoc && (
              <a href={familyDoc.url} target="_blank" rel="noopener noreferrer" className="btn btn-secondary btn-sm">
                {familyDoc.kind === 'family-pdf' ? 'Family Datasheet (PDF)' : 'Official Family Docs ↗'}
              </a>
            )}
            <Link href={`/tools/fpga-part-number-decoder?part=${encodeURIComponent(variants[0].row.partNumber)}`} rel="nofollow" className="btn btn-secondary btn-sm">
              Open Part Decoder
            </Link>
            <Link href={`/rfq?part=${encodeURIComponent(device.basePart)}`} rel="nofollow" className="btn btn-primary btn-sm">
              Send RFQ
            </Link>
          </div>
        </section>

        <section className="product-section">
          <h2 className="product-section-title">All {device.basePart} Ordering Variants ({variants.length})</h2>
          <div className="table-wrapper">
            <table className="table">
              <thead>
                <tr>
                  <th>Ordering Part Number</th>
                  <th>Manufacturer</th>
                  <th>Package</th>
                  <th>Speed</th>
                  <th>Temp Grade</th>
                  <th>Lifecycle</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {variants.map(({ row, pkg, speed, temp }) => {
                  const statusInfo = getStatusInfo(row.status, row);
                  return (
                    <tr key={`${row.manufacturer}:${row.partNumber}`}>
                      <td className="part-number">
                        <Link href={productPath(row.partNumber, row.manufacturer)}>{row.partNumber}</Link>
                      </td>
                      <td>{row.manufacturer}</td>
                      <td>{pkg}</td>
                      <td>{speed}</td>
                      <td>{temp}</td>
                      <td>
                        <span className={`badge ${statusInfo.badgeClass}`}>{statusInfo.short}</span>
                      </td>
                      <td>
                        <Link
                          href={`/rfq?part=${encodeURIComponent(row.partNumber)}&manufacturer=${encodeURIComponent(row.manufacturer)}`}
                          rel="nofollow"
                          className="btn btn-outline btn-sm"
                        >
                          RFQ
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        {siblings.length > 0 && (
          <section className="product-section">
            <div className="section-header" style={{ marginBottom: 'var(--space-md)' }}>
              <h2 className="product-section-title">Related {device.family} Base Devices</h2>
              {seriesLink && (
                <Link href={seriesLink.url} className="view-all">
                  All {seriesLink.label} →
                </Link>
              )}
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 'var(--space-md)' }}>
              {siblings.map(item => (
                <Link key={item.slug} href={`/fpga/${item.slug}`} className="card" style={{ padding: 'var(--space-md)', textDecoration: 'none' }}>
                  <div style={{ fontWeight: 700, fontFamily: 'var(--font-mono)', color: 'var(--color-accent)', fontSize: '14px' }}>
                    {item.basePart}
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', marginTop: '4px' }}>
                    {item.count} variants · {item.packageCount} pkgs
                  </div>
                </Link>
              ))}
            </div>
          </section>
        )}
      </div>
    </>
  );
}
