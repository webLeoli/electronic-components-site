/**
 * Three-tier SEO index classification for product pages (A1–A3).
 *
 * Tier 1 (always indexable):
 *   - Category slug in ['fpgas', 'cplds', 'plds', 'fpga-config-proms', 'fpgas-with-mcu']
 *   - OR category slug === 'soc' AND specs.Architecture contains "FPGA" (case-insensitive)
 *
 * Tier 2 (controlled by AdminSetting `seo_tier2_index_allowlist`, initially empty):
 *   - Not Tier 1 AND lifecycle/status in ['obsolete', 'lastbuy', 'nrnd', 'eol']
 *
 * Tier 3 (never indexable):
 *   - All remaining products
 */

export const TIER1_CATEGORY_SLUGS = Object.freeze([
  'fpgas',
  'cplds',
  'plds',
  'fpga-config-proms',
  'fpgas-with-mcu',
]);

const TIER1_SLUG_SET = new Set(TIER1_CATEGORY_SLUGS);

export const TIER2_LIFECYCLE_STATUSES = Object.freeze([
  'obsolete',
  'lastbuy',
  'last_time_buy',
  'last time buy',
  'nrnd',
  'eol',
]);

const TIER2_STATUS_SET = new Set(TIER2_LIFECYCLE_STATUSES);

/**
 * Returns true if the product's `specs` contains an `Architecture` parameter
 * mentioning "FPGA" (e.g. XC7Z020-1CLG400CES -> Architecture: "MCU, FPGA").
 */
export function hasFpgaArchitecture(specs) {
  if (!specs) return false;
  if (typeof specs === 'object') {
    for (const [key, val] of Object.entries(specs)) {
      if (/^architecture$/i.test(String(key).trim()) && /fpga/i.test(String(val || ''))) {
        return true;
      }
    }
    return false;
  }
  const str = String(specs).trim();
  if (!str) return false;
  try {
    const parsed = JSON.parse(str);
    if (parsed && typeof parsed === 'object') {
      return hasFpgaArchitecture(parsed);
    }
  } catch {
    // Fall back to lightweight pattern match if specs is malformed JSON.
    return /"architecture"\s*:\s*"[^"]*fpga[^"]*"/i.test(str);
  }
  return false;
}

function normalizeLifecycleValue(value) {
  return String(value || '').trim().toLowerCase().replace(/[-]+/g, ' ');
}

function getCategorySlug(product) {
  return String(product?.category?.slug || product?.categorySlug || '').trim().toLowerCase();
}

/**
 * Compute indexTier (1, 2, or 3) from category slug, specs, and lifecycle/status.
 */
export function computeIndexTier(product) {
  if (!product) return 3;

  const slug = getCategorySlug(product);
  if (TIER1_SLUG_SET.has(slug)) return 1;
  if (slug === 'soc' && hasFpgaArchitecture(product.specs)) return 1;

  const lifecycle = normalizeLifecycleValue(product.lifecycle);
  const status = normalizeLifecycleValue(product.status);
  if (TIER2_STATUS_SET.has(lifecycle) || TIER2_STATUS_SET.has(status)) {
    return 2;
  }

  return 3;
}

/**
 * Resolve the effective indexTier for a product. When category metadata is
 * loaded, compute directly so route rendering stays accurate even before an
 * offline backfill finishes; otherwise fall back to the persisted column.
 */
export function resolveProductIndexTier(product) {
  if (!product) return 3;
  if (product.category?.slug || product.categorySlug) {
    return computeIndexTier(product);
  }
  const stored = Number(product.indexTier);
  if (stored === 1 || stored === 2 || stored === 3) return stored;
  return 3;
}

/**
 * Parse the comma- or newline-separated Tier 2 category allowlist setting.
 */
export function parseTier2Allowlist(rawValue) {
  if (!rawValue) return new Set();
  if (rawValue instanceof Set) return rawValue;
  const items = Array.isArray(rawValue)
    ? rawValue
    : String(rawValue).split(/[\s,;]+/);
  return new Set(
    items
      .map(s => String(s || '').trim().toLowerCase())
      .filter(Boolean)
  );
}

/**
 * Collect category and ancestor slugs for Tier 2 allowlist matching so
 * enabling a parent category (e.g. `memory`) covers its subcategories.
 */
function collectCategorySlugs(product) {
  const slugs = [];
  let node = product?.category;
  let depth = 0;
  while (node && depth < 5) {
    if (node.slug) slugs.push(String(node.slug).trim().toLowerCase());
    node = node.parent;
    depth++;
  }
  if (product?.categorySlug) {
    slugs.push(String(product.categorySlug).trim().toLowerCase());
  }
  return slugs;
}

/**
 * Determine whether a product page is allowed to be indexed under the
 * three-tier policy (A2 & A3).
 */
export function isProductTierIndexable(product, tier2Allowlist = new Set()) {
  if (!product) return false;
  if (product.catalogState === 'deleted' || product.duplicateOfId != null) return false;

  const tier = resolveProductIndexTier(product);
  if (tier === 1) return true;
  if (tier === 2) {
    const allowlist = parseTier2Allowlist(tier2Allowlist);
    if (allowlist.size === 0) return false;
    return collectCategorySlugs(product).some(slug => allowlist.has(slug));
  }
  return false;
}
