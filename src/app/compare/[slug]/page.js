import Link from 'next/link';
import { notFound } from 'next/navigation';
import { comparisons } from '@/data/stratix-comparisons';
import { SITE_NAME, SITE_URL, productPath, generateBreadcrumbJsonLd } from '@/lib/seo';
import styles from './comparison.module.css';

export const dynamicParams = false;
export const generateStaticParams = () => comparisons.map(({ slug }) => ({ slug }));

async function getPair(params) {
  const { slug } = await params;
  return comparisons.find(pair => pair.slug === slug) || notFound();
}

export async function generateMetadata({ params }) {
  const p = await getPair(params);
  const title = p.original + ' vs ' + p.alternate;
  const url = SITE_URL + '/compare/' + p.slug;
  const change = p.notice === '2009'
    ? 'leaded bumps and solder balls change to lead-free materials'
    : 'leaded first-level solder bumps change to lead-free bumps';
  const description = `${title}: ${change} in the ${p.packageCode} package. See Intel PDN${p.notice}, page ${p.page}.`;
  const images = [SITE_URL + '/og-image.png'];
  return {
    title,
    description,
    alternates: { canonical: url },
    openGraph: { type: 'website', siteName: SITE_NAME, locale: 'en_US', title, description, url, images },
    twitter: { card: 'summary_large_image', title, description, images },
  };
}

export default async function ComparisonPage({ params }) {
  const p = await getPair(params);
  const bothLevels = p.notice === '2009';
  const doc = bothLevels ? '6OdCJXwTGLbI81aPS0eBQQ' : '92OUiV7XGZ0LpW51BAG7zw';
  const rows = [
    ['Interconnect material', bothLevels ? 'Tin-lead bumps and leaded solder balls' : 'Leaded first-level solder bumps', 'Fully lead-free'],
    ['Package code', p.packageCode, p.packageCode],
    ['Pin count', p.pins, p.pins],
    ['Temperature / core speed grade', p.grade, p.grade],
  ];
  const breadcrumbJsonLd = generateBreadcrumbJsonLd([
    { name: 'Home', url: '/' },
    { name: p.original, url: productPath(p.original, 'Altera') },
    { name: `${p.original} vs ${p.alternate}` },
  ]);
  return <article className={'container ' + styles.page}>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }} />
    <nav aria-label="Breadcrumb"><Link href="/">Home</Link> / <Link href={productPath(p.original, 'Altera')}>{p.original}</Link> / Ordering code comparison</nav>
    <header><p>Altera · Stratix V {p.variant || 'GX'}</p><h1>{p.original} <small>vs</small> {p.alternate}</h1>
    <p>Intel lists {p.alternate} as the lead-free migration code for {p.original} in PDN{p.notice}.</p></header>
    <section><h2>What changes at assembly?</h2><p>{bothLevels ? 'Both the die-to-package bumps and package-to-board solder balls change to lead-free materials.' : 'The notice identifies lead in the original die-to-package solder bumps. The G ordering code identifies the fully lead-free version.'} Ask your assembly team to check the reflow profile and rework process for the replacement package.</p>
    <a href={'https://docs.altera.com/api/khub/documents/' + doc + '/content#page=' + p.page}>Intel PDN{p.notice} · page {p.page} ↗</a></section>
    <section><h2>Ordering specifications</h2><table><thead><tr><th>Specification</th><th>Original</th><th>Replacement</th></tr></thead><tbody>
    <tr><th>Ordering code</th>{[p.original,p.alternate].map(code => <td key={code}><Link href={productPath(code, 'Altera')}>{code}</Link></td>)}</tr>
    {rows.map(([label,a,b]) => <tr key={label}><th>{label}</th><td>{a}</td><td>{b}</td></tr>)}</tbody></table><p>Confirm the pin assignment and board qualification for your design. Current availability, lot details and lead time require a supplier quote.</p></section>
    <section><h2>Request pricing for either ordering code</h2><p>Enter your total requirement once. Both ordering codes will accompany the inquiry as alternatives.</p>
    <form action="/rfq"><input type="hidden" name="part" value={p.original}/><input type="hidden" name="manufacturer" value="Altera"/><input type="hidden" name="alternate" value={p.alternate}/><input type="hidden" name="from" value="comparison"/>
    <label>Quantity <input className="input" type="number" name="qty" min="1" required defaultValue="1"/></label><button className="btn btn-primary">Request a quote</button></form></section></article>;
}
