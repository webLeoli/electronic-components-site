import { NextResponse } from 'next/server';
import redirects from './data/catalog-redirects.json';
import { normalizeProductPath } from './lib/catalog-policy.js';
import { retiredManufacturerSlugs } from './lib/manufacturer-canonical.js';

const retiredBrands = retiredManufacturerSlugs();

// Pages accessible only by role (matches admin layout NAV_ITEMS)
const ROLE_RESTRICTED_PAGES = {
  // editor & viewer: cannot access these
  admin_only: ['/admin/users', '/admin/settings'],
  // viewer: cannot access these  
  editor_and_above: ['/admin/blog', '/admin/analytics'],
};

const SESSION_SECRET = process.env.SESSION_SECRET;
const SESSION_MAX_AGE = 24 * 60 * 60 * 1000; // 24 hours

// Required in EVERY environment - a known fallback secret would allow forged
// admin sessions whenever the env var is missing (see src/lib/admin-auth.js).
if (!SESSION_SECRET) {
  throw new Error('SESSION_SECRET environment variable is required. Set it in .env.');
}

const EFFECTIVE_SESSION_SECRET = SESSION_SECRET;

/**
 * Verify a session token using Web Crypto API (Edge Runtime compatible).
 * Only accepts 4-part HMAC-SHA256 signed tokens: userId:role:timestamp:hmac
 * Returns { userId, role } or null.
 */
async function verifySessionToken(token) {
  if (!token) return null;
  try {
    const parts = token.split(':');
    // Reject anything that isn't a 4-part signed token
    if (parts.length < 4) return null;

    const hmac = parts[parts.length - 1];
    const payload = parts.slice(0, -1).join(':');

    // Validate structure before crypto
    if (!hmac || hmac.length !== 64) return null;
    if (!/^\d+:(admin|editor|viewer):\d+$/.test(payload)) return null;

    // Cryptographic HMAC-SHA256 verification using Web Crypto API
    const encoder = new TextEncoder();
    const key = await crypto.subtle.importKey(
      'raw',
      encoder.encode(EFFECTIVE_SESSION_SECRET),
      { name: 'HMAC', hash: 'SHA-256' },
      false,
      ['sign'],
    );
    const sigBuf = await crypto.subtle.sign('HMAC', key, encoder.encode(payload));
    const expectedHmac = Array.from(new Uint8Array(sigBuf))
      .map(b => b.toString(16).padStart(2, '0'))
      .join('');

    // Constant-time comparison to prevent timing attacks
    if (hmac.length !== expectedHmac.length) return null;
    let mismatch = 0;
    for (let i = 0; i < hmac.length; i++) {
      mismatch |= hmac.charCodeAt(i) ^ expectedHmac.charCodeAt(i);
    }
    if (mismatch !== 0) return null;

    // Extract and validate fields
    const userId = parseInt(parts[0]);
    const role = parts[1];
    const timestamp = parseInt(parts[2]);

    if (isNaN(userId) || isNaN(timestamp)) return null;
    if (Date.now() - timestamp > SESSION_MAX_AGE) return null;

    return { userId, role };
  } catch {
    return null;
  }
}

const LEGACY_PHP_REDIRECT_PREFIXES = [
  { prefix: '/fpga/', target: '/fpga-sourcing' },
  { prefix: '/examples/vga/', target: '/fpga-sourcing' },
  { prefix: '/examples/characterlcd/', target: '/fpga-sourcing' },
  { prefix: '/examples/seven_segment/', target: '/fpga-sourcing' },
  { prefix: '/examples/period/', target: '/fpga-sourcing' },
  { prefix: '/vhdl/', target: '/blog/how-to-choose-right-fpga' },
  { prefix: '/vhdl_dic/', target: '/blog/how-to-choose-right-fpga' },
  { prefix: '/simulation/', target: '/blog/how-to-choose-right-fpga' },
  { prefix: '/examples/myfirstmicroblaze/', target: '/blog/artix-7-vs-spartan-7-vs-kintex-7' },
  { prefix: '/examples/chipscope/', target: '/blog/artix-7-vs-spartan-7-vs-kintex-7' },
  { prefix: '/examples/myfirstnios/', target: '/blog/sourcing-altera-cyclone-legacy' },
  { prefix: '/digit_dsgn/', target: '/blog/cpld-vs-fpga' },
  { prefix: '/examples/basic/', target: '/blog/cpld-vs-fpga' },
  { prefix: '/examples/servo/', target: '/robotics-sourcing/fpga-logic' },
  { prefix: '/pcb/', target: '/bom' },
];

function resolveLegacyPhpRedirectTarget(lowerPath) {
  if (lowerPath === '/index.php') return '/';
  if (lowerPath === '/examples/index.php') return '/blog/how-to-choose-right-fpga';
  for (const rule of LEGACY_PHP_REDIRECT_PREFIXES) {
    if (lowerPath.startsWith(rule.prefix)) return rule.target;
  }
  return null;
}

function buildLegacyPhpGoneHtml(pathname) {
  const safePath = String(pathname || '').replace(/[<>&"']/g, ch => ({
    '<': '&lt;',
    '>': '&gt;',
    '&': '&amp;',
    '"': '&quot;',
    "'": '&#39;',
  }[ch]));
  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="robots" content="noindex, nofollow" />
  <title>410 Gone — Retired Tutorial Page | FPGACenter</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 48px 20px; background: #f8fafc; color: #0f172a; }
    main { max-width: 640px; margin: 0 auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 32px; }
    h1 { font-size: 24px; margin: 0 0 12px; }
    p { line-height: 1.65; color: #475569; margin: 0 0 16px; }
    code { background: #f1f5f9; padding: 2px 6px; border-radius: 4px; font-size: 13px; }
    .links { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 20px; }
    a { display: inline-block; padding: 10px 16px; border-radius: 8px; text-decoration: none; font-weight: 600; font-size: 14px; }
    .primary { background: #0f766e; color: #fff; }
    .secondary { background: #f1f5f9; color: #0f172a; border: 1px solid #cbd5e1; }
  </style>
</head>
<body>
  <main>
    <h1>Page Permanently Retired (410 Gone)</h1>
    <p>The legacy tutorial URL <code>${safePath}</code> from the archived website has been permanently retired and is no longer served.</p>
    <p>Visit our active FPGA sourcing catalog or engineering part-number decoder instead:</p>
    <div class="links">
      <a class="primary" href="/fpga-sourcing">FPGA &amp; CPLD Sourcing</a>
      <a class="secondary" href="/tools/fpga-part-number-decoder">FPGA Part Number Decoder</a>
      <a class="secondary" href="/">FPGACenter Home</a>
    </div>
  </main>
</body>
</html>`;
}

export async function proxy(request) {
  const { pathname } = request.nextUrl;

  if (/\.php$/i.test(pathname)) {
    const lowerPath = pathname.toLowerCase();
    const redirectTarget = resolveLegacyPhpRedirectTarget(lowerPath);
    if (redirectTarget) {
      const targetUrl = request.nextUrl.clone();
      targetUrl.pathname = redirectTarget;
      return NextResponse.redirect(targetUrl, 301);
    }
    return new NextResponse(buildLegacyPhpGoneHtml(pathname), {
      status: 410,
      headers: {
        'Content-Type': 'text/html; charset=utf-8',
        'X-Robots-Tag': 'noindex, nofollow',
        'Cache-Control': 'public, max-age=86400',
      },
    });
  }

  // Supplier ordering codes frequently contain a literal slash (for example
  // PIC18F87K22T-I/PT and LM2679SD-3.3/NOPB). Old feeds and external links can
  // expose that slash as an extra path segment, which cannot match the
  // /product/[manufacturer]/[partNumber] route and previously returned 404.
  // Consolidate those URLs onto the encoded canonical product path. Keep the
  // query string intact and use a permanent redirect so crawl signals merge.
  if (pathname.startsWith('/product/')) {
    const normalized = normalizeProductPath(pathname);
    const segments = normalized.split('/');
    const target = redirects[normalized] || redirects[pathname] ||
      (retiredBrands[segments[2]] ? `/product/${retiredBrands[segments[2]]}/${segments.slice(3).join('/')}` : null);
    if (target || normalized !== pathname) {
      const canonicalUrl = request.nextUrl.clone();
      canonicalUrl.pathname = target || normalized;
      return NextResponse.redirect(canonicalUrl, 301);
    }
    const requestHeaders = new Headers(request.headers);
    requestHeaders.set('x-catalog-original-path', new URL(request.url).pathname);
    return NextResponse.next({ request: { headers: requestHeaders } });
  }

  const manufacturerPath = pathname.match(/^\/manufacturer\/([^/]+)$/);
  if (manufacturerPath) {
    const slug = manufacturerPath[1].toLowerCase();
    const nextSlug = retiredBrands[slug] || slug;
    if (nextSlug !== manufacturerPath[1]) {
      const canonicalUrl = request.nextUrl.clone();
      canonicalUrl.pathname = `/manufacturer/${nextSlug}`;
      return NextResponse.redirect(canonicalUrl, 301);
    }
  }

  // Only protect /admin/* routes (except login page)
  if (pathname.startsWith('/admin') && !pathname.startsWith('/admin/login')) {
    const sessionToken = request.cookies.get('admin_session')?.value;
    const session = await verifySessionToken(sessionToken);

    if (!session) {
      const loginUrl = new URL('/admin/login', request.url);
      loginUrl.searchParams.set('from', pathname);
      return NextResponse.redirect(loginUrl);
    }

    const { role } = session;

    // Role-based page access control
    const dashboardUrl = new URL('/admin', request.url);

    // Only admins can access users & settings pages
    if (role !== 'admin' && ROLE_RESTRICTED_PAGES.admin_only.some(p => pathname.startsWith(p))) {
      return NextResponse.redirect(dashboardUrl);
    }

    // Viewers cannot access blog & analytics pages (editor or above required)
    if (role === 'viewer' && ROLE_RESTRICTED_PAGES.editor_and_above.some(p => pathname.startsWith(p))) {
      return NextResponse.redirect(dashboardUrl);
    }
  }

  // Protect /api/admin/* (except auth endpoints)
  if (pathname.startsWith('/api/admin') && !pathname.startsWith('/api/admin/auth')) {
    const sessionToken = request.cookies.get('admin_session')?.value;
    const session = await verifySessionToken(sessionToken);

    if (!session) {
      return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
    }

    const { role } = session;

    // Role-based access control for write operations
    if (request.method !== 'GET') {
      // CSRF second layer on top of sameSite=lax: when a browser sends an
      // Origin header on a mutating request, it must match our own host.
      // Requests without an Origin (curl, server-to-server) pass through -
      // they cannot carry a victim's cookie anyway.
      const origin = request.headers.get('origin');
      if (origin) {
        let originHost = null;
        try { originHost = new URL(origin).host; } catch {}
        // Compare against the host the browser actually addressed, NOT
        // request.nextUrl.host: under `next start` that resolves to
        // localhost:<port> and ignores both Host and X-Forwarded-Host, so
        // behind the reverse proxy every admin write from the real domain
        // was rejected as cross-origin (it only ever matched in local dev).
        // X-Forwarded-Host first — nginx sets it to the public hostname.
        const forwardedHost = request.headers.get('x-forwarded-host');
        const expectedHost = (forwardedHost || request.headers.get('host') || '')
          .split(',')[0]
          .trim();
        if (!expectedHost || originHost !== expectedHost) {
          return NextResponse.json({ error: 'Cross-origin request rejected' }, { status: 403 });
        }
      }

      // Viewers can only read
      if (role === 'viewer') {
        return NextResponse.json({ error: 'Viewer accounts have read-only access' }, { status: 403 });
      }

      // Editors cannot modify users or settings
      if (role === 'editor') {
        if (pathname.startsWith('/api/admin/users') || pathname.startsWith('/api/admin/settings')) {
          return NextResponse.json({ error: 'Editor accounts cannot modify users or settings' }, { status: 403 });
        }
      }
    }
  }

  return NextResponse.next();
}

export const config = {
  matcher: ['/admin', '/admin/:path*', '/api/admin/:path*', '/product/:path*', '/manufacturer/:path*', '/((?!_next/).+\\.php)'],
};
