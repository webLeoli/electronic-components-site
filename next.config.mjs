/** @type {import('next').NextConfig} */
const nextConfig = {
  // Explicitly normalize URLs — redirect /path/ → /path (prevents duplicate content)
  trailingSlash: false,

  // Don't advertise the framework in response headers
  poweredByHeader: false,

  // Compression — enable gzip/brotli at the framework level
  compress: true,

  // Image optimization — AVIF > WebP > original, with aggressive caching
  images: {
    formats: ['image/avif', 'image/webp'],
    minimumCacheTTL: 60 * 60 * 24 * 30, // 30 days
  },

  // Permanent redirects for retired/duplicate URLs.
  async redirects() {
    return [
      {
        // Duplicate taxonomy entry: /category/clock-dds and /category/dds both
        // rendered "Direct Digital Synthesis (DDS)" as their H1. clock-dds held
        // zero products and had no seoTitle/seoDesc, so it was a thin duplicate
        // of the real page (82 products). Consolidate the link equity.
        source: '/category/clock-dds',
        destination: '/category/dds',
        permanent: true,
      },
    ];
  },

  // Security & caching response headers
  async rewrites() {
    // Blog media can be uploaded while this process is serving traffic.
    return { beforeFiles: [
      { source: '/uploads/blog/:file([\\w.-]+\\.(?:webp|png|jpe?g))', destination: '/api/blog-media/:file' },
      { source: '/uploads/blog/:year(\\d{4})/:month(\\d{2})/:file([\\w.-]+\\.(?:webp|png|jpe?g))', destination: '/api/blog-media/:year/:month/:file' },
      { source: '/data/datasheets/:file([\\w.-]+\\.pdf)', destination: '/api/datasheets/:file' },
    ] };
  },

  async headers() {
    return [
      {
        // Authentication and machine-readable endpoints must never appear in
        // search results, even if a crawler discovers their URLs externally.
        source: '/admin/:path*',
        headers: [
          { key: 'X-Robots-Tag', value: 'noindex, nofollow, noarchive' },
        ],
      },
      {
        source: '/api/:path*',
        headers: [
          { key: 'X-Robots-Tag', value: 'noindex, nofollow, noarchive' },
        ],
      },
      {
        source: '/:path*',
        has: [{ type: 'query', key: '_rsc' }],
        headers: [
          { key: 'X-Robots-Tag', value: 'noindex, nofollow' },
        ],
      },
      {
        // Apply to all routes
        source: '/:path*',
        headers: [
          // Clickjacking protection (modern CSP replacement for X-Frame-Options)
          { key: 'Content-Security-Policy', value: "frame-ancestors 'self'" },
          // MIME sniffing protection
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          // Referrer policy
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          // HSTS — force HTTPS for 1 year, include subdomains
          { key: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains; preload' },
          // Limit browser feature access
          { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=(), interest-cohort=()' },
          // Basic XSS protection for older browsers
          { key: 'X-XSS-Protection', value: '1; mode=block' },
        ],
      },
      {
        // Static assets — immutable 1-year cache
        source: '/uploads/:path((?!blog/).*)',
        headers: [
          { key: 'Cache-Control', value: 'public, max-age=31536000, immutable' },
        ],
      },
      {
        // Font files — long cache (they never change)
        source: '/:path*.woff2',
        headers: [
          { key: 'Cache-Control', value: 'public, max-age=31536000, immutable' },
        ],
      },
      {
        // Icons, generated social cards & manifest — medium cache
        source: '/(icon|icon-:size*|apple-icon|opengraph-image|twitter-image|manifest.webmanifest|favicon.ico)',
        headers: [
          { key: 'Cache-Control', value: 'public, max-age=86400, s-maxage=604800' },
        ],
      },
      {
        // Sitemap handlers set their own policy for live blog and cached catalogue XML.
        source: '/robots.txt',
        headers: [
          { key: 'Cache-Control', value: 'public, max-age=3600, s-maxage=3600' },
        ],
      },
      {
        // Static marketing images in /public (hero backgrounds, og-image,
        // package photos) — without this Next serves them with max-age=0 and
        // every page view revalidates a ~150KB background image.
        source: '/:path((?!uploads/blog/).*)\\.:ext(png|webp|jpg|jpeg|svg|gif)',
        headers: [
          { key: 'Cache-Control', value: 'public, max-age=86400, s-maxage=604800, stale-while-revalidate=86400' },
        ],
      },
    ];
  },
};

export default nextConfig;
