import prisma from '@/lib/db';
import { SITE_URL } from '@/lib/seo';

export const dynamic = 'force-dynamic';

const SHARED_DISALLOWS = `Allow: /
Disallow: /admin/
Disallow: /api/
Disallow: /data/
Disallow: /search
Disallow: /rfq?*
Disallow: /tools/fpga-part-number-decoder?*
Disallow: /*?*_rsc=
Disallow: /*?*sort=
Disallow: /*?*order=
Disallow: /*?*status=
Disallow: /*?*mount=
Disallow: /*?*stock=`;

const DEFAULT_ROBOTS = `User-Agent: *
${SHARED_DISALLOWS}

User-Agent: Googlebot
${SHARED_DISALLOWS}

User-Agent: Bingbot
${SHARED_DISALLOWS}

User-Agent: OAI-SearchBot
${SHARED_DISALLOWS}

User-Agent: ChatGPT-User
${SHARED_DISALLOWS}

User-Agent: PerplexityBot
${SHARED_DISALLOWS}

User-Agent: Claude-SearchBot
${SHARED_DISALLOWS}
Crawl-delay: 5

User-Agent: Amzn-SearchBot
${SHARED_DISALLOWS}
Crawl-delay: 5

User-Agent: AhrefsBot
Crawl-delay: 10

User-Agent: SemrushBot
Crawl-delay: 10

User-Agent: MJ12bot
Disallow: /

User-Agent: DotBot
Disallow: /

User-Agent: BLEXBot
Disallow: /

User-Agent: DataForSeoBot
Disallow: /

Sitemap: ${SITE_URL}/sitemap.xml`;

export async function GET() {
  let content = DEFAULT_ROBOTS;

  try {
    const setting = await prisma.adminSetting.findUnique({
      where: { key: 'robots_txt' },
    });

    if (setting && setting.value && setting.value.trim()) {
      content = setting.value;
      // Always preserve the Sitemap declaration. A custom robots.txt that
      // omits it would silently de-list the sitemap from crawlers, so append
      // it when the admin-provided content doesn't already reference one.
      if (!/^\s*Sitemap:/im.test(content)) {
        content = `${content.trimEnd()}\n\nSitemap: ${SITE_URL}/sitemap.xml`;
      }
    }
  } catch {
    // DB error — use default
  }

  return new Response(content, {
    headers: {
      'Content-Type': 'text/plain; charset=utf-8',
      'Cache-Control': 'public, max-age=60',
    },
  });
}
