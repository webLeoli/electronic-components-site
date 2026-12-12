import { NextResponse } from 'next/server';
import prisma from '@/lib/db';
import { requireAuth, requireAdmin } from '@/lib/admin-auth';
import { getSitemapSummary } from '@/lib/sitemap-data';
import { TIER2_ALLOWLIST_KEY, setTier2IndexAllowlist } from '@/lib/indexing-policy';
import { revalidateTag } from 'next/cache';

export async function GET(request) {
  const authError = await requireAuth(request);
  if (authError) return authError;
  try {
    const settings = await prisma.adminSetting.findMany({
      where: { key: { in: ['robots_txt', 'sitemap_urls', TIER2_ALLOWLIST_KEY, 'homepage_featured_parts'] } },
    });

    const result = {
      robots_txt: '',
      sitemap_urls: '',
      [TIER2_ALLOWLIST_KEY]: '',
      homepage_featured_parts: '',
    };

    settings.forEach(s => {
      result[s.key] = s.value;
    });

    const sitemap = await getSitemapSummary();

    return NextResponse.json({ ...result, sitemap });
  } catch (e) {
    return NextResponse.json({ error: 'Failed to fetch SEO settings' }, { status: 500 });
  }
}

export async function PUT(request) {
  // requireAdmin: robots.txt/sitemap settings can deindex the whole site.
  const authError = await requireAdmin(request);
  if (authError) return authError;
  try {
    const body = await request.json();
    
    const allowedKeys = ['robots_txt', 'sitemap_urls', TIER2_ALLOWLIST_KEY, 'homepage_featured_parts'];

    for (const key of allowedKeys) {
      if (body[key] !== undefined) {
        if (key === TIER2_ALLOWLIST_KEY) {
          await setTier2IndexAllowlist(body[key]);
          revalidateTag('sitemap', 'max');
        } else {
          await prisma.adminSetting.upsert({
            where: { key },
            update: { value: String(body[key]) },
            create: { key, value: String(body[key]) },
          });
          if (key === 'homepage_featured_parts') {
            revalidateTag('homepage', 'max');
            revalidateTag('homepage-products', 'max');
          }
        }
      }
    }

    return NextResponse.json({ success: true });
  } catch (e) {
    return NextResponse.json({ error: 'Failed to update SEO settings' }, { status: 500 });
  }
}
