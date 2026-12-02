import Link from 'next/link';
import { SITE_NAME, SITE_URL } from '@/lib/seo';
import DecoderTool from './DecoderTool';

export const metadata = {
  title: 'FPGA Part Number Decoder: Xilinx, Altera & Lattice',
  description: 'Free FPGA/CPLD part number decoder. Paste a Xilinx, Altera/Intel, Lattice, or Microchip part number and see the family, speed grade, package, and temperature grade explained segment by segment.',
  alternates: { canonical: `${SITE_URL}/tools/fpga-part-number-decoder` },
  openGraph: {
    title: `FPGA Part Number Decoder | ${SITE_NAME}`,
    description: 'Decode Xilinx, Altera/Intel, Lattice, and Microchip FPGA/CPLD part numbers: family, speed grade, package, and temperature grade explained.',
    url: `${SITE_URL}/tools/fpga-part-number-decoder`,
    siteName: SITE_NAME,
    type: 'website',
    images: [{ url: `${SITE_URL}/og-image.png`, width: 1200, height: 630, alt: 'FPGA Part Number Decoder' }],
  },
  twitter: {
    card: 'summary_large_image',
    title: `FPGA Part Number Decoder | ${SITE_NAME}`,
    description: 'Decode Xilinx, Altera/Intel, Lattice, and Microchip FPGA/CPLD part numbers segment by segment.',
    images: [`${SITE_URL}/og-image.png`],
  },
};

const FAQS = [
  {
    q: 'What does the T in XC7A35T mean?',
    a: 'The trailing T on a Xilinx 7-series device name means the die carries serial transceivers (GTP/GTX). Its absence, in families where both variants exist, means the transceivers are not present — and no configuration bitstream can add them.',
  },
  {
    q: 'Is a higher FPGA speed grade always faster?',
    a: 'On Xilinx FPGAs, yes: -3 is faster than -1. On Altera/Intel FPGAs the numbering is inverted: a Cyclone IV C6 is faster than a C8. And on the old Xilinx XC9500 CPLDs the number is a propagation delay in nanoseconds, so lower is faster. Always check which convention the family uses before cross-referencing.',
  },
  {
    q: 'What is the difference between XC, XA, and XQ prefixes?',
    a: 'XC is the standard commercial product line, XA is automotive (AEC-Q100 qualified), and XQ is defense-grade. The silicon design is the same family, but qualification, temperature range, and traceability requirements differ — they are not drop-in substitutes for each other in a controlled BOM.',
  },
  {
    q: 'Do the digits in the package code mean pin count or body size?',
    a: 'It depends on the vendor and generation. Xilinx package digits are the pin/ball count (CPG236 = 236 balls). Altera MAX-series digits are the pin count (T100 = TQFP-100), but Cyclone/Stratix digits are the package body size in millimeters (F17 = 17×17 mm FBGA). This is one of the most common misreads in procurement.',
  },
  {
    q: 'How do you read a Xilinx Versal or Altera part number?',
    a: 'Versal adaptive SoCs start with XC/XA/XQ followed by VM, VC, VE, AI, or VP density codes (such as XCVM1802 or XCVC1902), then speed grade and package/temperature tokens. Classic Altera parts follow family prefix (EP2C, EP3C, EP4CE, 5CEBA, 10M08), package/pin code, speed grade (C6–C8, where lower is faster), and temperature/lead-free suffix (N). Paste any ordering code above to inspect each segment.',
  },
  {
    q: 'Can I substitute a different speed grade or temperature suffix?',
    a: 'Often yes, but only in one direction and after timing/qualification review. A faster speed grade (such as Xilinx -2 for -1, or Altera C6 for C8) or wider temperature range (Industrial -40°C to 100°C for Commercial 0°C to 85°C) typically covers the tighter grade, whereas automotive (XA) and defense (XQ) qualifications require exact prefix parity.',
  },
];

const VENDOR_CONVENTIONS = [
  {
    vendor: 'AMD / Xilinx',
    families: 'Spartan-3/6/7, Artix-7, Kintex-7, Virtex-7, UltraScale+, Zynq-7000/MPSoC, Versal, XC9500, CoolRunner-II',
    pattern: '[XC|XA|XQ]<Family><Size>[-<Speed>][<Pkg><Pins>][C|I|Q|M]',
    notes: 'Higher speed number (-3 vs -1) is faster, except legacy XC9500 ns grades; C=Commercial, I=Industrial.',
    links: [
      { slug: 'xc7a35t', label: 'XC7A35T' },
      { slug: 'xc6slx9', label: 'XC6SLX9' },
      { slug: 'xc3s1400an', label: 'XC3S1400AN' },
    ],
  },
  {
    vendor: 'Altera / Intel',
    families: 'Cyclone II–V/10, Stratix II–V/10, Arria II/V/10, MAX II/V/10, Agilex',
    pattern: '<Prefix><Density>[Package][Speed][Temp][N]',
    notes: 'Lower speed digit (C6 vs C8) is faster; Cyclone/Stratix numeric suffix is body mm (F17 = 17×17 mm), MAX is pin count.',
    links: [
      { slug: 'ep4ce22', label: 'EP4CE22' },
      { slug: 'ep4ce75', label: 'EP4CE75' },
      { slug: '10m08sc', label: '10M08SC' },
    ],
  },
  {
    vendor: 'Lattice Semiconductor',
    families: 'iCE40, MachXO2/3, ECP3/ECP5, CrossLink-NX, CertusPro-NX',
    pattern: '<Series>-<Density>[-<Speed><Pkg><Pins><Temp>]',
    notes: 'Speed grades use numeric or speed+power tokens (e.g. -6/-7 or ZE/HC); verify bank voltage and package pitch.',
    links: [
      { slug: 'lcmxo2-1200', label: 'LCMXO2-1200' },
    ],
  },
  {
    vendor: 'Microchip / Actel',
    families: 'ProASIC3 (A3P/A3PE), IGLOO2 (M2GL), SmartFusion2 (M2S), PolarFire (MPF)',
    pattern: '<Family><Density>[T|S|L][-FGG|-FCS|-VFG]<Pins>[I]',
    notes: 'Trailing I indicates industrial temperature; check flash/freeze security and SERDES transceiver (T/S) letters.',
    links: [
      { slug: 'm2gl025', label: 'M2GL025' },
    ],
  },
];

export default function DecoderPage() {
  const breadcrumbJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: 'Home', item: SITE_URL },
      { '@type': 'ListItem', position: 2, name: 'Tools', item: `${SITE_URL}/tools` },
      { '@type': 'ListItem', position: 3, name: 'FPGA Part Number Decoder' },
    ],
  };

  const faqJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: FAQS.map(f => ({
      '@type': 'Question',
      name: f.q,
      acceptedAnswer: { '@type': 'Answer', text: f.a },
    })),
  };

  const webAppJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'WebApplication',
    name: 'FPGA Part Number Decoder',
    url: `${SITE_URL}/tools/fpga-part-number-decoder`,
    applicationCategory: 'DeveloperApplication',
    operatingSystem: 'All',
    offers: { '@type': 'Offer', price: '0', priceCurrency: 'USD' },
  };

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(faqJsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(webAppJsonLd) }} />

      <div className="container" style={{ paddingTop: 'var(--space-xl)', paddingBottom: 'var(--space-3xl)', maxWidth: '900px' }}>
        <nav className="breadcrumb" aria-label="Breadcrumb">
          <Link href="/">Home</Link>
          <span className="separator">›</span>
          <Link href="/tools">Tools</Link>
          <span className="separator">›</span>
          <span style={{ color: 'var(--color-text-primary)' }}>FPGA Part Number Decoder</span>
        </nav>

        <h1 style={{ fontSize: '32px', fontWeight: 800, marginBottom: 'var(--space-sm)' }}>
          FPGA Part Number <span className="text-accent">Decoder</span>
        </h1>
        <p style={{ color: 'var(--color-text-muted)', fontSize: '15px', marginBottom: 'var(--space-xl)', lineHeight: 1.7 }}>
          Decode supported Xilinx, Altera/Intel, Lattice, and Microchip (Actel) FPGA/CPLD ordering codes:
          family, capacity, speed grade, package, and temperature grade. Unsupported schemes show a family hint or a review option.
          Free and instant. Part-number decoding runs in your browser.
        </p>

        <DecoderTool />

        <div className="product-section">
          <h2 className="product-section-title">Supported FPGA &amp; CPLD part number conventions</h2>
          <p style={{ fontSize: '14px', color: 'var(--color-text-secondary)', lineHeight: 1.7, marginBottom: 'var(--space-md)' }}>
            Summary of supported ordering code syntax across the four major programmable logic vendors, with direct links to ordering-code matrices:
          </p>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', textAlign: 'left' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--color-border)' }}>
                  <th style={{ padding: '10px 12px' }}>Vendor</th>
                  <th style={{ padding: '10px 12px' }}>Supported Families</th>
                  <th style={{ padding: '10px 12px' }}>Typical Ordering Syntax</th>
                  <th style={{ padding: '10px 12px' }}>Base-Device Matrices</th>
                </tr>
              </thead>
              <tbody>
                {VENDOR_CONVENTIONS.map(row => (
                  <tr key={row.vendor} style={{ borderBottom: '1px solid var(--color-border)', verticalAlign: 'top' }}>
                    <td style={{ padding: '10px 12px', fontWeight: 700, whiteSpace: 'nowrap' }}>{row.vendor}</td>
                    <td style={{ padding: '10px 12px', color: 'var(--color-text-secondary)' }}>{row.families}</td>
                    <td style={{ padding: '10px 12px', color: 'var(--color-text-secondary)' }}>
                      <code>{row.pattern}</code>
                      <div style={{ marginTop: '4px', fontSize: '12px', color: 'var(--color-text-muted)' }}>{row.notes}</div>
                    </td>
                    <td style={{ padding: '10px 12px' }}>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                        {row.links.map(link => (
                          <Link key={link.slug} href={`/fpga/${link.slug}`} style={{ fontSize: '12px', fontWeight: 600 }}>
                            {link.label}
                          </Link>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="product-section">
          <h2 className="product-section-title">Why part-number segments matter in procurement</h2>
          <p style={{ fontSize: '14px', color: 'var(--color-text-secondary)', lineHeight: 1.8, marginBottom: 'var(--space-md)' }}>
            An FPGA part number is a complete order specification. Two parts that differ only in the
            speed grade, the temperature suffix, or one package letter are different orderable items
            with different stock, different prices, and — for EOL families — different remaining supply.
            A substitution that ignores one segment can be electrically genuine and still unusable on
            your board. When a supplier offers you a &ldquo;same&rdquo; part with a different suffix,
            decode both before accepting.
          </p>
          <p style={{ fontSize: '14px', color: 'var(--color-text-secondary)', lineHeight: 1.8 }}>
            For deep family sourcing and migration context, see our{' '}
            <Link href="/blog/sourcing-xilinx-spartan-6-guide">Xilinx Spartan-6 sourcing guide</Link>,{' '}
            <Link href="/blog/sourcing-altera-cyclone-legacy">Altera Cyclone legacy guide</Link>, and{' '}
            <Link href="/blog/lattice-machxo-ecp-sourcing">Lattice MachXO &amp; ECP guide</Link>, or browse families at{' '}
            <Link href="/fpga-sourcing">FPGA &amp; CPLD sourcing</Link>.
          </p>
        </div>

        <div className="product-section" id="decoder-faq">
          <h2 className="product-section-title">Frequently asked questions</h2>
          {FAQS.map((f, i) => (
            <div key={i} style={{ marginBottom: 'var(--space-lg)' }}>
              <h3 style={{ fontSize: '15px', fontWeight: 700, marginBottom: '6px' }}>{f.q}</h3>
              <p style={{ fontSize: '14px', color: 'var(--color-text-secondary)', lineHeight: 1.7 }}>{f.a}</p>
            </div>
          ))}
        </div>
      </div>
    </>
  );
}
