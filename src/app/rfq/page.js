import { Suspense } from 'react';
import Link from 'next/link';
import RfqForm from './RfqForm';
import { SITE_NAME, SITE_URL } from '@/lib/seo';

export const metadata = {
  title: 'Request for Quote',
  description: 'Can\'t find the electronic components you need? Submit a quote request and our global procurement team will source hard-to-find, obsolete, and end-of-life parts. Response within 24 hours.',
  openGraph: {
    title: `Request for Quote | ${SITE_NAME}`,
    description: 'Can\'t find the electronic components you need? Submit a quote request and our global procurement team will source hard-to-find, obsolete, and end-of-life parts.',
    url: `${SITE_URL}/rfq`,
    siteName: SITE_NAME,
    type: 'website',
    images: [{ url: `${SITE_URL}/og-image.png`, width: 1200, height: 630, alt: `${SITE_NAME} RFQ` }],
  },
  twitter: {
    card: 'summary_large_image',
    title: `Request for Quote | ${SITE_NAME}`,
    description: 'Submit a quote request for hard-to-find electronic components. Response within 24 hours.',
    images: [`${SITE_URL}/og-image.png`],
  },
  alternates: { canonical: `${SITE_URL}/rfq` },
};

const breadcrumbJsonLd = {
  '@context': 'https://schema.org',
  '@type': 'BreadcrumbList',
  itemListElement: [
    { '@type': 'ListItem', position: 1, name: 'Home', item: SITE_URL },
    { '@type': 'ListItem', position: 2, name: 'Request for Quote' },
  ],
};

export default function RFQPage() {
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }} />
      <Suspense fallback={
        <div className="container" style={{ paddingTop: 'var(--space-xl)', paddingBottom: 'var(--space-3xl)' }}>
          <nav className="breadcrumb" aria-label="Breadcrumb">
            <Link href="/">Home</Link>
            <span className="separator">›</span>
            <span style={{ color: 'var(--color-text-primary)' }}>Request for Quote</span>
          </nav>

          <div className="rfq-header">
            <div>
              <div className="eyebrow">Procurement request</div>
              <h1 style={{ fontSize: '32px', fontWeight: 800, marginBottom: 'var(--space-sm)' }}>
                Request for Quote
              </h1>
              <p style={{ color: 'var(--color-text-muted)', fontSize: '15px', maxWidth: '600px', lineHeight: 1.7 }}>
                Can&apos;t find what you need? Submit a quote request and our procurement team will
                source it for you — including hard-to-find, obsolete, and end-of-life components.
              </p>
            </div>
            <div className="rfq-benefits">
              <div className="rfq-benefit"><span>24h</span> Target response</div>
              <div className="rfq-benefit"><span>BOM</span> Multi-line quoting</div>
              <div className="rfq-benefit"><span>QA</span> Quality review</div>
            </div>
          </div>

          <div className="rfq-section" style={{ textAlign: 'center', padding: 'var(--space-2xl)' }}>
            <p style={{ color: 'var(--color-text-muted)', margin: 0 }}>Loading quote form...</p>
          </div>
        </div>
      }>
        <RfqForm />
      </Suspense>
    </>
  );
}
