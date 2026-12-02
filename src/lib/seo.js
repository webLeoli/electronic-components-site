import {
  getProductDisplayImage,
  generateRepresentativeImageAlt,
} from './product-image-resolver.js';
import { getStatusInfo } from './product-status.js';
import { canonicalManufacturer, isDistributorBrand, manufacturerSlug } from './manufacturer-canonical.js';
import { getCoreProductSeo } from '../data/core-product-seo.js';
import { rfqProduct, lifecyclePresentation } from './catalog-policy.js';
import { buildProductSeoCopy, getVerifiedPartDecode } from './product-seo-copy.js';
import { normalizeSpecEntries } from './spec-normalizer.js';

const SITE_NAME = 'FPGACenter';
const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || process.env.SITE_URL || 'https://fpgacenter.com';
// Brand positioning (2026-05-17): obsolete & hard-to-find sourcing is the
// primary business; FPGA/CPLD depth (24K+ FPGAs, 4.6K+ CPLDs) is the named
// specialty and matches the domain. This string is reused by every page that
// lacks a more specific description, so it must stand alone as a one-line
// pitch.
// Aim for ≤160 chars so Google doesn't truncate. The current copy is 155.
const SITE_DESC = 'Sourcing for hard-to-find and obsolete electronic components — 720K+ part numbers including 24K+ FPGAs and CPLDs. No MOQ, IDEA-1010 inspected, global shipping.';
// Short tagline used in <title> tags (must keep `${SITE_NAME} — ${SITE_TAGLINE}`
// under ~60 chars so Google doesn't truncate the brand keyword).
const SITE_TAGLINE = 'Obsolete & FPGA Component Sourcing';
// Longer brand-positioning line for hero subtitles and OG descriptions where
// truncation isn't a concern.
const SITE_PITCH = 'Hard-to-find and obsolete electronic components, with deep FPGA, CPLD & IC catalogue coverage';

// Warn if SITE_URL is still localhost in production — all canonical/sitemap URLs will be wrong
if (process.env.NODE_ENV === 'production' && SITE_URL.includes('localhost')) {
  console.warn(
    '\x1b[33m⚠️  SEO WARNING: SITE_URL is set to localhost in production!\x1b[0m\n' +
    '   All canonical URLs, sitemap entries, and OG tags will point to localhost.\n' +
    '   Set NEXT_PUBLIC_SITE_URL and SITE_URL to your production domain in .env'
  );
}

// Generate URL path for product pages: /product/{manufacturer-slug}/{partNumber}
// This is the single source of truth for product URLs across the entire site.
//
// The brand segment is canonicalized (lib/manufacturer-canonical.js), not just
// slugified: a row still carrying a duplicate feed spelling would otherwise get
// its own parallel URL space. The product route compares the requested segment
// against this path and 301s mismatches, so canonicalizing here is what retires
// the old brand slugs — with or without the data migration having run.
export function productPath(partNumber, manufacturer) {
  const mfrSlug = manufacturerSlug(canonicalManufacturer(manufacturer) || 'unknown');
  return `/product/${mfrSlug}/${encodeURIComponent(partNumber)}`;
}

export function hasConfirmedStock() {
  return false;
}

export function getAvailabilityText() {
  return 'Request a quote';
}

export function getAvailabilityTone(product) {
  if (hasConfirmedStock(product)) return 'success';
  if (product?.status === 'obsolete' || product?.status === 'eol') return 'muted';
  return 'warning';
}

export function getSchemaAvailability() {
  return undefined;
}

function absoluteSiteUrl(url) {
  if (!url) return null;
  return url.startsWith('http')
    ? url
    : `${SITE_URL}${url.startsWith('/') ? '' : '/'}${url}`;
}

function getProductSeoImage(product) {
  const image = getProductDisplayImage(product);
  if (!image?.src) return null;

  return {
    url: absoluteSiteUrl(image.src),
    alt: image.kind === 'exact'
      ? `${product.partNumber} ${product.manufacturer} Electronic Component`
      : generateRepresentativeImageAlt(product, image),
    kind: image.kind,
  };
}

export function resolveEffectiveProduct(product, curatedSeo = null) {
  if (!product) return product;
  const seo = curatedSeo ?? (!/Stratix V/.test(product.catalogFamily || '') ? getCoreProductSeo(product) : null);
  const mfrStatus = seo?.manufacturerStatus || '';
  if (mfrStatus && product.status === 'active') {
    if (/not recommended|nrnd|nrfnd/i.test(mfrStatus)) {
      return { ...product, status: 'nrnd' };
    }
    if (/obsolete|no longer available|discontinued/i.test(mfrStatus)) {
      return { ...product, status: 'obsolete' };
    }
  }
  return product;
}

export function generateProductMeta(product) {
  product = rfqProduct(product);
  const mfr = product.manufacturer || 'Electronic Component';

  // Root layout appends " | FPGACenter". Do not add "Buy Online" — most of the
  // catalogue is RFQ, and Google rewrites titles that don't match the page.
  const curatedSeo = getCoreProductSeo(product);
  const pilot = product.catalogContent?.state === 'approved' ? product.catalogContent : null;
  const generatedCopy = buildProductSeoCopy(product, SITE_NAME);
  const title = pilot?.title ? { absolute: pilot.title } : curatedSeo?.title || generatedCopy.title;
  const ogTitle = `${product.partNumber} - ${mfr}`;

  const description = pilot?.meta || curatedSeo?.description || generatedCopy.description;
  const productUrl = `${SITE_URL}${productPath(product.partNumber, product.manufacturer)}`;

  const meta = {
    title,
    description,
    openGraph: {
      title: ogTitle,
      description,
      url: productUrl,
      siteName: SITE_NAME,
      // Note: Next.js metadata API only supports 'website'|'article'|'book'|'profile'|'video.*'.
      // 'product' crashes Next.js 16. Product semantics are conveyed via JSON-LD instead.
      type: 'website',
    },
    twitter: {
      card: 'summary',
      title: ogTitle,
      description,
    },
    alternates: {
      canonical: productUrl,
    },
  };

  // Include exact images when available; otherwise use package-family images.
  // Representative images are generic package visuals, not exact part photos.
  const seoImage = getProductSeoImage(product);
  if (seoImage) {
    meta.openGraph.images = [{
      url: seoImage.url,
      alt: seoImage.alt,
      width: 600,
      height: 600,
    }];
    meta.twitter.images = [seoImage.url];
  }

  return meta;
}

export function generateCategoryMeta(category, { page = 1 } = {}) {
  const description = category.seoDesc || `Browse ${category.name} electronic components. Find hard-to-find and obsolete parts at ${SITE_NAME}. Fast delivery, no minimum order.`;
  const baseUrl = `${SITE_URL}/category/${category.slug}`;
  // Paginated views self-canonicalize. Pointing page 2+ at page 1 declares them
  // duplicates, so Google drops them and every product listed past the first 20
  // loses its only internal link. Filter permutations (?status=, ?mount=) are
  // deliberately excluded from the canonical: those ARE facets of the same
  // listing and should consolidate onto the plain paginated URL.
  const canonicalUrl = page > 1 ? `${baseUrl}?page=${page}` : baseUrl;

  // Title precision — stay under SERP width budget (49 chars + " | FPGACenter" = 62)
  const defaultBase = `${category.name} - Electronic Components`;
  const titleBase = category.seoTitle || (defaultBase.length <= 49 ? defaultBase : `${category.name} Components`);
  const pagedCandidate = `${titleBase} - Page ${page}`;
  const title = page > 1
    ? (pagedCandidate.length <= 49 ? pagedCandidate : `${category.name} - Page ${page}`)
    : titleBase;

  return {
    title,
    description,
    openGraph: {
      title: `${category.name} | ${SITE_NAME}`,
      description,
      url: canonicalUrl,
      siteName: SITE_NAME,
      type: 'website',
      images: [{ url: `${SITE_URL}/og-image.png`, width: 1200, height: 630, alt: `${category.name} Electronic Components` }],
    },
    twitter: {
      card: 'summary_large_image',
      title: `${category.name} | ${SITE_NAME}`,
      description,
      images: [`${SITE_URL}/og-image.png`],
    },
    alternates: {
      canonical: canonicalUrl,
    },
  };
}

export function generateProductJsonLd(product) {
  product = resolveEffectiveProduct(rfqProduct(product));
  const productUrl = `${SITE_URL}${productPath(product.partNumber, product.manufacturer)}`;
  const hasCustomDesc = product.description && !/^The \S+ is an? /i.test(String(product.description).trim());
  const baseDescription = product.catalogContent?.state === 'approved'
    ? product.catalogContent.description
    : hasCustomDesc
      ? product.description
      : `${product.partNumber} by ${product.manufacturer || 'the listed manufacturer'}.`;
  const descriptionText = [
    baseDescription,
    lifecyclePresentation(product).text,
    product.engineeringSample ? 'Engineering Sample (ES) – not production qualified.' : '',
    'Request a quote.',
  ].filter(Boolean).join(' ');

  // schema.org brand is the maker of the product. For rows filed under a
  // distributor (Rochester Electronics et al.) the real brand is unknown, and
  // naming the reseller was a false claim in structured data — omit instead.
  const brandObj = product.manufacturer && !isDistributorBrand(product.manufacturer) ? {
    '@type': 'Brand',
    name: product.manufacturer,
  } : undefined;

  // Prefer exact photos; fall back to package-family representative images.
  const seoImage = getProductSeoImage(product);
  const imageUrl = seoImage?.url || `${SITE_URL}/og-image.png`;

  // Additional properties for richer structured data
  const additionalProperties = [];
  if (product.packageType) {
    additionalProperties.push({
      '@type': 'PropertyValue',
      name: 'Package Type',
      value: product.packageType,
    });
  }
  if (product.mountType) {
    additionalProperties.push({
      '@type': 'PropertyValue',
      name: 'Mount Type',
      value: product.mountType,
    });
  }
  const lifecycleStatus = getStatusInfo(product.status, product).schemaLabel;
  if (lifecycleStatus) {
    additionalProperties.push({
      '@type': 'PropertyValue',
      name: 'Lifecycle Status',
      value: lifecycleStatus,
    });
  }
  // Parse specs JSON and add clean, prioritized technical parameters
  if (product.specs && !/Stratix V/.test(product.catalogFamily || '') && !['invalid', 'partial'].includes(product.pnSyntax)) {
    const duplicatePropKeys = new Set([
      'package type', 'package / case', 'mount type', 'mounting type', 'lifecycle status',
    ]);
    normalizeSpecEntries(product.specs)
      .filter(([key, value]) => value.length < 100 && !duplicatePropKeys.has(key.toLowerCase()))
      .slice(0, 12)
      .forEach(([key, value]) => {
        additionalProperties.push({
          '@type': 'PropertyValue',
          name: key,
          value,
        });
      });
  }
  const decoded = getVerifiedPartDecode(product);
  if (decoded) {
    const existingNames = new Set(additionalProperties.map(p => p.name.toLowerCase()));
    if (decoded.family && !existingNames.has('device family')) {
      additionalProperties.push({
        '@type': 'PropertyValue',
        name: 'Device Family',
        value: decoded.family,
      });
    }
    for (const seg of decoded.segments) {
      if (seg.label && seg.meaning && seg.meaning.length < 120 && !existingNames.has(seg.label.toLowerCase())) {
        existingNames.add(seg.label.toLowerCase());
        additionalProperties.push({
          '@type': 'PropertyValue',
          name: seg.label,
          value: `${seg.part}: ${seg.meaning}`,
        });
      }
    }
  }

  return {
    '@context': 'https://schema.org',
    '@type': 'WebPage',
    name: `${product.partNumber} Specifications & Sourcing`,
    url: productUrl,
    description: descriptionText,
    primaryImageOfPage: imageUrl,
    mainEntity: {
      '@type': 'Table',
      name: `${product.partNumber} Technical Specifications`,
      about: {
        '@type': 'Thing',
        name: product.partNumber,
        identifier: product.partNumber,
        ...(brandObj ? { brand: brandObj } : {}),
        ...(product.category?.name ? { category: product.category.name } : {}),
        ...(additionalProperties.length > 0 ? { additionalProperty: additionalProperties } : {}),
      },
    },
  };
}

export function generateBreadcrumbJsonLd(items) {
  return {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: items.map((item, index) => {
      const entry = {
        '@type': 'ListItem',
        position: index + 1,
        name: item.name,
      };
      if (item.url) entry.item = `${SITE_URL}${item.url}`;
      return entry;
    }),
  };
}

/**
 * Shared Organization JSON-LD — used on homepage and about page.
 * Contains all recommended fields for Google rich results.
 */
export function generateOrganizationJsonLd() {
  return {
    '@context': 'https://schema.org',
    '@type': 'Organization',
    name: SITE_NAME,
    alternateName: 'FPGA Center',
    url: SITE_URL,
    logo: `${SITE_URL}/icon-512.png`,
    description: SITE_DESC,
    slogan: SITE_TAGLINE,
    knowsAbout: [
      'FPGA sourcing',
      'CPLD sourcing',
      'Obsolete electronic components',
      'End-of-life IC sourcing',
      'NRND component supply',
      'Last-time-buy procurement',
      'BOM scrubbing',
    ],
    foundingDate: '2016',
    contactPoint: [
      {
        '@type': 'ContactPoint',
        email: 'sales@fpgacenter.com',
        contactType: 'sales',
        availableLanguage: ['English'],
      },
    ],
    address: {
      '@type': 'PostalAddress',
      addressLocality: 'Shenzhen',
      addressRegion: 'Guangdong',
      addressCountry: 'CN',
    },
    // Note: add sameAs URLs when social profiles are available, e.g.:
    // sameAs: ['https://linkedin.com/company/fpgacenter', 'https://www.erai.com/...'],
  };
}

/**
 * WebSite JSON-LD. SearchAction is omitted on purpose: /search is noindex and
 * robots-disallowed, so a sitelinks searchbox target would contradict crawl
 * policy. Re-add only if the search landing is allowed to be indexed.
 */
export function generateWebSiteJsonLd() {
  return {
    '@context': 'https://schema.org',
    '@type': 'WebSite',
    name: SITE_NAME,
    url: SITE_URL,
  };
}

export { SITE_NAME, SITE_URL, SITE_DESC, SITE_TAGLINE, SITE_PITCH };
