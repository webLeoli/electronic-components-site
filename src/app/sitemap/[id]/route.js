import { unstable_cache } from 'next/cache';
import { getSitemapEntries, STATIC_CONTENT_DATE } from '@/lib/sitemap-data';
import { packSitemapEntries, unpackSitemapEntries } from '@/lib/sitemap-cache';
import { SITE_URL } from '@/lib/seo';

export const dynamic = 'force-dynamic';

// Each shard can require a heavy query (product shards page through 50,000 rows;
// category/manufacturer shards run GROUP BY lastmod maps). Cache per shard id
// for 6h so crawler traffic doesn't hit Postgres per request. Dates survive the
// cache as ISO strings, which formatDate() below already handles.
const getCachedSitemapPayload = unstable_cache(
  async (id) => packSitemapEntries(await getSitemapEntries(id)),
  ['sitemap-entries-gzip-v5'],
  { revalidate: 21600, tags: ['sitemap'] }
);

function escapeXml(value) {
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;');
}

function formatDate(value) {
  if (!value) return STATIC_CONTENT_DATE;
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(value)) return value;
  const date = value instanceof Date ? value : new Date(value);
  return isNaN(date.getTime()) ? STATIC_CONTENT_DATE : date.toISOString();
}

export async function GET(_request, { params }) {
  const { id } = await params;
  const isBlog = /^blog(?:\.xml)?$/i.test(id);
  let entries;
  try {
    entries = isBlog ? await getSitemapEntries('blog') : unpackSitemapEntries(await getCachedSitemapPayload(id));
  } catch (error) {
    console.error(`[sitemap-shard] Failed to generate ${id}:`, error);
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

  if (entries.length === 0 && !isBlog) {
    if (/^products-\d+(?:\.xml)?$/i.test(id)) {
      return Response.redirect(`${SITE_URL}/sitemap.xml`, 301);
    }
    return new Response(
      `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"/>\n`,
      {
        status: 404,
        headers: { 'Content-Type': 'application/xml; charset=utf-8' },
      }
    );
  }

  const body = `<?xml version="1.0" encoding="UTF-8"?>\n` +
    `<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n` +
    entries.map(entry => [
      '  <url>',
      `    <loc>${escapeXml(entry.url)}</loc>`,
      `    <lastmod>${formatDate(entry.lastModified)}</lastmod>`,
      `    <changefreq>${escapeXml(entry.changeFrequency || 'monthly')}</changefreq>`,
      `    <priority>${entry.priority ?? 0.5}</priority>`,
      '  </url>',
    ].join('\n')).join('\n') +
    `\n</urlset>\n`;

  if (entries.length > 50000 || new TextEncoder().encode(body).length > 50 * 1024 * 1024) {
    return new Response('Sitemap limit exceeded', { status: 503, headers: { 'Cache-Control': 'no-store' } });
  }

  return new Response(body, {
    headers: {
      'Content-Type': 'application/xml; charset=utf-8',
      'Cache-Control': isBlog ? 'no-cache, must-revalidate' : 'public, max-age=3600, s-maxage=3600',
    },
  });
}
