import { unstable_cache } from 'next/cache';
import { getCatalogSitemaps, getBlogSitemapInfo } from '@/lib/sitemap-data';
import { SITE_URL } from '@/lib/seo';

export const dynamic = 'force-dynamic';

// The index requires several aggregate queries (counts + latest-updated rows).
// Crawlers fetch sitemaps aggressively, so serve from a 6h server-side cache
// instead of hitting Postgres per request.
const getCachedSitemaps = unstable_cache(
  getCatalogSitemaps,
  ['catalog-sitemap-index-v5'],
  { revalidate: 21600, tags: ['sitemap'] }
);

export async function GET() {
  let sitemaps;
  try {
    const [catalog, blog] = await Promise.all([getCachedSitemaps(), getBlogSitemapInfo()]);
    sitemaps = [...catalog, blog];
  } catch (error) {
    console.error('[sitemap-index] Failed to generate sitemap index:', error);
    return new Response(
      `<?xml version="1.0" encoding="UTF-8"?>\n<error>Sitemap temporarily unavailable</error>\n`,
      {
        status: 503,
        headers: {
          'Content-Type': 'application/xml; charset=utf-8',
          'Cache-Control': 'no-store',
          'Retry-After': '300',
        },
      }
    );
  }
  const body = `<?xml version="1.0" encoding="UTF-8"?>\n` +
    `<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n` +
    sitemaps.map(({ id, lastModified }) =>
      `  <sitemap>\n` +
      `    <loc>${SITE_URL}/sitemaps/${id}.xml</loc>\n` +
      (lastModified ? `    <lastmod>${lastModified}</lastmod>\n` : '') +
      `  </sitemap>`
    ).join('\n') +
    `\n</sitemapindex>\n`;

  return new Response(body, {
    headers: {
      'Content-Type': 'application/xml; charset=utf-8',
      'Cache-Control': 'no-cache, must-revalidate',
    },
  });
}
