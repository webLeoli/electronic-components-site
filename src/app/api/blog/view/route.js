import { NextResponse } from 'next/server';
import prisma from '@/lib/db';
import { rateLimit, getClientIp } from '@/lib/rate-limit';
import { enforceMaxBody } from '@/lib/request-limits';

// Count client-side view beacons independently of editorial publication dates.
const VIEW_MAX_BODY = 4 * 1024;
const VIEW_RATE_LIMIT = { windowMs: 60 * 60 * 1000, max: 120, prefix: 'blog-view' };

const BOT_UA = /bot|crawl|spider|slurp|headless|lighthouse|facebookexternalhit|preview/i;

export async function POST(request) {
  try {
    const tooLarge = enforceMaxBody(request, VIEW_MAX_BODY);
    if (tooLarge) return tooLarge;

    const ip = getClientIp(request);
    if (!(await rateLimit(ip, VIEW_RATE_LIMIT))) {
      return new Response(null, { status: 429 });
    }

    const ua = request.headers.get('user-agent') || '';
    if (BOT_UA.test(ua)) return new Response(null, { status: 204 });

    const { slug } = await request.json();
    if (typeof slug !== 'string' || !/^[a-z0-9-]{1,200}$/.test(slug)) {
      return NextResponse.json({ error: 'Invalid slug' }, { status: 400 });
    }

    // Analytics must not advance the editorial timestamp used by the article sitemap.
    await prisma.$executeRaw`UPDATE "BlogPost" SET "viewCount" = "viewCount" + 1 WHERE slug = ${slug} AND status = 'published'`;

    return new Response(null, { status: 204 });
  } catch {
    return new Response(null, { status: 204 });
  }
}
