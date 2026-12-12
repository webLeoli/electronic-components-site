// No verified inventory or pricing feed is connected. Catalogue numbers must
// never be interpreted as on-hand stock or a commercial offer.
import neutralReviewPaths from '../data/catalog-review-lifecycle.js';
import { canonicalManufacturer, isDistributorBrand, manufacturerSlug } from './manufacturer-canonical.js';

const neutralReviews = new Set(neutralReviewPaths);
const UNSAFE_DESC_RE = /currently in active production|maintains verified stock|FPGACenter stocks|certified supply chain partners|inventoryLevel|schema\.org\/InStock|\d[\d,]*\s+(?:units|pcs)\s+in stock|unit price from|reference unit price/i;
const TAINTED_SENTENCE_RE = /^Designed for\b|currently in active production|no longer produced by|maintains verified stock|FPGACenter|certified supply chain|in stock|unit price|inventoryLevel|schema\.org/i;

// Supplier prose is not evidence of current factory status, stock or prices.
// Suppress descriptions making those claims; retain their original DB values.
export function safeCatalogDescription(description) {
  if (!description) return description;
  return UNSAFE_DESC_RE.test(description) ? null : description;
}

export function formatListingDescription(product) {
  if (!product) return '';
  if (typeof product.listingDescription === 'string' && product.listingDescription.trim()) {
    return product.listingDescription.trim();
  }
  const normalizeAttribution = (text) => (
    isDistributorBrand(product.manufacturer)
      ? text.replace(/\bmanufactured by\b/i, 'supplied by')
      : text
  );
  const direct = safeCatalogDescription(product.description);
  if (direct) {
    return normalizeAttribution(String(direct).trim());
  }
  if (product.description) {
    const kept = String(product.description)
      .trim()
      .split(/(?<=\.)\s+/)
      .filter((sentence) => sentence && !TAINTED_SENTENCE_RE.test(sentence))
      .map((sentence) => sentence
        .replace(/;\s*design review should[^.]*(?=\.)/i, '')
        .replace(/^Design review should[^.]*\.?\s*/i, '')
        .trim())
      .filter(Boolean)
      .slice(0, 2);
    const joined = normalizeAttribution(kept.join(' ').trim());
    if (joined && safeCatalogDescription(joined)) {
      return joined;
    }
  }
  const fallback = [
    product.category?.name || 'Electronic component',
    product.packageType ? `(${product.packageType})` : '',
  ].filter(Boolean).join(' ');
  return fallback || 'Electronic component';
}

export function rfqProduct(product) {
  if (!product) return product;
  return { ...product, description: safeCatalogDescription(product.description), stock: 0, minPrice: null, leadTime: null };
}

export function lifecyclePresentation(product) {
  if (product?.engineeringSample) return { status: 'es', text: '', sourceType: 'part_verified', sourceLabel: 'Part-level verified' };
  const lc = product?.lifecycle || '';
  if ((!lc || lc === 'Not assessed') && product?.partNumber && product?.manufacturer) {
    const path = `/product/${manufacturerSlug(canonicalManufacturer(product.manufacturer))}/${encodeURIComponent(product.partNumber)}`;
    if (neutralReviews.has(path)) return { status: 'unknown', text: 'Lifecycle status: please verify with RFQ', sourceType: 'unverified', sourceLabel: 'Verify via RFQ' };
  }
  const confidence = product?.lifecycleConfidence;
  const discontinued = /obsolete|discontinued|^legacy/i.test(lc);
  if (lc === 'Not applicable (non-chip)') return { status: null, text: '', sourceType: 'unverified', sourceLabel: '' };
  if (!lc || lc === 'Not assessed') return { status: product?.status, text: '', sourceType: 'unverified', sourceLabel: 'Catalog feed' };
  if (confidence === 'low') {
    return { status: discontinued && product?.status === 'active' ? 'unknown' : product?.status,
      text: 'Lifecycle status: please verify with RFQ', sourceType: 'unverified', sourceLabel: 'Verify via RFQ' };
  }
  if (lc === 'Obsolete/Discontinued') {
    const basis = product.lifecycleBasis || '';
    const policy = /owner policy|replacement named/i.test(basis);
    const notices = [...new Set(basis.match(/PDN\d+/g) || [])].join(' / ');
    return { status: 'obsolete',
      sourceType: policy ? 'family_inferred' : 'part_verified',
      sourceLabel: policy ? 'Inferred by family rule' : 'Part-level verified',
      text: policy
        ? `Obsolete family (catalogue policy). ${basis}. Confirm exact factory status with Altera or an authorized distributor.`
        : `Obsolete – discontinued${notices ? ` per Intel/Altera ${notices}` : ''}` };
  }
  if (/^Discontinued at original maker/.test(lc)) return { status: 'obsolete', sourceType: 'family_inferred', sourceLabel: 'Inferred by family rule', text: 'Discontinued by original manufacturer; available via authorised aftermarket (family-level status)' };
  if (/^Obsolete/.test(lc)) return { status: 'obsolete', sourceType: 'family_inferred', sourceLabel: 'Inferred by family rule', text: 'Obsolete (family discontinued; family-level status)' };
  if (/^Legacy/.test(lc)) return { status: 'nrnd', sourceType: 'family_inferred', sourceLabel: 'Inferred by family rule', text: 'Legacy / NRND – not recommended for new designs (family-level status)' };
  if (/^Mature/.test(lc)) return { status: 'mature', sourceType: 'family_inferred', sourceLabel: 'Inferred by family rule', text: 'Mature – in production, legacy node (family-level status)' };
  if (/^Active/.test(lc) && ['high', 'medium'].includes(confidence)) return { status: 'active', sourceType: 'family_inferred', sourceLabel: 'Inferred by family rule', text: 'In production (family-level status)' };
  return { status: discontinued ? 'unknown' : product?.status, sourceType: 'unverified', sourceLabel: 'Verify via RFQ', text: 'Lifecycle status: please verify with RFQ' };
}

export function safeDecode(value) {
  if (!/%[0-9a-f]{2}/i.test(value)) return value;
  try { return decodeURIComponent(value); } catch { return value; }
}

// Canonicalize only path components. '+' is a literal PN character, never a
// space as it would be in form data. Encoded slashes remain part of the PN.
export function normalizeProductPath(pathname) {
  const match = pathname.match(/^\/product\/([^/]+)\/(.+)$/);
  if (!match) return pathname;
  const pn = match[2].split('/').map(safeDecode).join('/');
  return `/product/${safeDecode(match[1]).toLowerCase()}/${encodeURIComponent(pn)}`;
}

export const VISIBLE_PRODUCT_WHERE = { catalogState: 'active', duplicateOfId: null };
