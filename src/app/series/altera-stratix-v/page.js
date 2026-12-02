import { cache } from 'react';
import { unstable_cache } from 'next/cache';
import prisma from '@/lib/db';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { productPath, SITE_URL, SITE_NAME, generateBreadcrumbJsonLd } from '@/lib/seo';
import { parseListingPage, buildPageList } from '@/lib/pagination';
import { getAllBaseDevices } from '@/lib/fpga-base-devices';
import SeriesCopy from '@/components/SeriesCopy';
import blocks from '@/data/stratix-v-series.json';

export const revalidate = 3600;
const PAGE_SIZE = 50;
const path = '/series/altera-stratix-v';
const STRATIX_WHERE = { catalogFamily: 'Altera Stratix V', catalogState: 'active', duplicateOfId: null, indexable: true };

const getStratixTotalCached = unstable_cache(
  () => prisma.product.count({ where: STRATIX_WHERE }),
  ['stratix-v-indexable-total-v1'],
  { revalidate: 3600 }
);
const getStratixTotal = cache(() => getStratixTotalCached());

export async function generateMetadata({ searchParams }) {
  const sp = await searchParams;
  const page = parseListingPage(sp?.page);
  if (page === null) {
    return { title: 'Page Not Found', robots: { index: false, follow: false } };
  }
  const total = await getStratixTotal();
  const pages = Math.ceil(total / PAGE_SIZE);
  if (page > 1 && page > pages) {
    return { title: 'Page Not Found', robots: { index: false, follow: false } };
  }
  const canonicalUrl = `${SITE_URL}${path}${page > 1 ? `?page=${page}` : ''}`;
  const ogTitle = page > 1
    ? `Altera Stratix V FPGA Parts - Page ${page} | ${SITE_NAME}`
    : `Altera Stratix V FPGA Parts: GX/GT/GS/E Decoder & Sourcing`;
  const description = 'Obsolete Altera Stratix V FPGAs (GX, GT, GS, E): 28-nm specs, ordering-code decoder, PDN dates and RFQ sourcing for legacy builds.';
  return {
    title: {
      absolute: ogTitle,
    },
    description,
    openGraph: {
      title: ogTitle,
      description,
      url: canonicalUrl,
      siteName: SITE_NAME,
      type: 'website',
      images: [{ url: `${SITE_URL}/og-image.png`, width: 1200, height: 630, alt: 'Altera Stratix V FPGA Parts' }],
    },
    twitter: {
      card: 'summary_large_image',
      title: ogTitle,
      description,
      images: [`${SITE_URL}/og-image.png`],
    },
    alternates: { canonical: canonicalUrl },
    ...(total === 0 || page > 1 ? { robots: { index: false, follow: true } } : {}),
  };
}

export default async function StratixVPage({ searchParams }) {
  const sp = await searchParams;
  const page = parseListingPage(sp?.page);
  if (page === null) notFound();
  const total = await getStratixTotal();
  const pages = Math.ceil(total / PAGE_SIZE);
  if (page > 1 && page > pages) notFound();
  const products = await prisma.product.findMany({ where: STRATIX_WHERE, select: { partNumber: true, manufacturer: true, lifecycleBasis: true },
    orderBy: [{ indexable: 'desc' }, { partNumber: 'asc' }], skip: (page - 1) * PAGE_SIZE, take: PAGE_SIZE });
  const breadcrumbJsonLd = generateBreadcrumbJsonLd([
    { name: 'Home', url: '/' },
    { name: 'FPGA Sourcing', url: '/fpga-sourcing' },
    { name: 'Altera Stratix V' },
  ]);
  const collectionJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'CollectionPage',
    name: `Altera Stratix V FPGA Parts${page > 1 ? ` - Page ${page}` : ''} | ${SITE_NAME}`,
    url: `${SITE_URL}${path}${page > 1 ? `?page=${page}` : ''}`,
    description: 'Obsolete Altera Stratix V FPGAs (GX, GT, GS, E): 28-nm specs, ordering-code decoder, PDN dates and RFQ sourcing.',
    mainEntity: { '@type': 'ItemList', numberOfItems: total },
  };
  const stratixBaseDevices = page === 1
    ? getAllBaseDevices().filter(d => /Stratix V/i.test(d.family)).slice(0, 16)
    : [];
  return <div className="container series-catalogue" style={{ paddingBlock: 'var(--space-xl)' }}>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }} />
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(collectionJsonLd) }} />
    <nav className="breadcrumb"><Link href="/">Home</Link><Link href="/fpga-sourcing">FPGA sourcing</Link><span>Stratix V</span></nav>
    <h1>Altera Stratix V FPGA Parts: GX, GT, GS and E</h1>
    <Link className="btn btn-primary" href="/rfq">Request a quote</Link>
    {page === 1 && <article className="product-rich-desc"><SeriesCopy blocks={blocks} /></article>}
    {stratixBaseDevices.length > 0 && (
      <section style={{ marginBlock: '24px' }}>
        <h2>Stratix V Base-Device Package &amp; Speed Matrices</h2>
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '12px' }}>
          {stratixBaseDevices.map(dev => (
            <Link key={dev.slug} href={`/fpga/${dev.slug}`} className="btn btn-secondary btn-sm">
              {dev.basePart} ({dev.count})
            </Link>
          ))}
        </div>
      </section>
    )}
    <h2>Browse Stratix V parts</h2>
    <p>{total.toLocaleString('en-US')} catalogue parts. Obsolete family; verify the exact factory status and notice for each ordering code.</p>
    <div className="table-wrapper" tabIndex={0} role="region" aria-label="Stratix V parts"><table className="table"><thead><tr><th>Part number</th><th>Lifecycle evidence</th></tr></thead><tbody>
      {products.map(p => <tr key={p.partNumber}><td><Link href={productPath(p.partNumber, p.manufacturer)}>{p.partNumber}</Link></td><td>{p.lifecycleBasis}</td></tr>)}
    </tbody></table></div>
    <nav aria-label="Stratix V pages" style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', marginBlock: '24px' }}>
      {buildPageList(page, pages).map((n, i) => n === '…' ? <span key={i}>…</span> : <Link key={i} href={`${path}${n > 1 ? `?page=${n}` : ''}`} aria-current={n === page ? 'page' : undefined}>{n}</Link>)}
    </nav>
  </div>;
}
