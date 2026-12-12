import prisma from './db.js';
import { isIndexable, DEFAULT_INDEX_THRESHOLD } from './quality-score.js';
import { parseTier2Allowlist } from './index-tier.js';

// 2026-08-15: 50 → 44. Same story a second time — scoreSpecs stopped paying for
// "-" placeholder spec slots, so every score moved down by the number of blanks
// the supplier feed padded. The full measurement table is in lib/quality-score.js
// next to the constant. Note the STORED policy (AdminSetting
// quality_index_threshold) overrides this default, so it has to be updated too:
// scripts/set-indexing-policy.mjs, or the /admin/quality screen.
//
// 2026-08-02: 70 → 50, because the scoring scale underneath it changed.
//
// The old 100-point scale had 20 unreachable points (datasheet: 383 of 719,342
// products; image: 0) and 30 constant ones (every description is the same
// generated template), so scores bunched at 70-77 and a "≥ 70" gate admitted
// 76% of the catalogue — it was not selecting anything. lib/quality-score.js
// now weights the dimensions that actually vary and the distribution spans
// 13-75 (p25=49, p50=57, p75=65, p90=69).
//
// 50 is calibrated to be roughly SIZE-neutral against the old gate (≈532K
// indexable vs the current 547K) while making the selection quality-based
// rather than arbitrary. Raise it to tighten: ≥55 ≈ 443K, ≥60 ≈ 285K,
// ≥65 ≈ 191K. Leaving it at 70 against the new scale would index ~4.5K pages.
//
// The value itself lives in lib/quality-score.js, beside the scale it is
// calibrated against; re-exported here so existing importers keep working.
const THRESHOLD_KEY = 'quality_index_threshold';
const DISABLED_KEY = 'quality_indexing_disabled';
const CORE_THRESHOLD_KEY = 'seo_core_quality_threshold';
const NONCORE_THRESHOLD_KEY = 'seo_noncore_quality_threshold';
const IMPRESSION_FLOOR_KEY = 'seo_gsc_impression_floor';
const TIER2_ALLOWLIST_KEY = 'seo_tier2_index_allowlist';

let tier2AllowlistCache = { value: null, expiresAt: 0 };
const TIER2_CACHE_TTL_MS = 60_000;

async function getTier2IndexAllowlist() {
  const now = Date.now();
  if (tier2AllowlistCache.value && now < tier2AllowlistCache.expiresAt) {
    return tier2AllowlistCache.value;
  }
  try {
    const setting = await prisma.adminSetting.findUnique({
      where: { key: TIER2_ALLOWLIST_KEY },
      select: { value: true },
    });
    const parsed = parseTier2Allowlist(setting?.value || '');
    tier2AllowlistCache = { value: parsed, expiresAt: now + TIER2_CACHE_TTL_MS };
    return parsed;
  } catch {
    return new Set();
  }
}

async function setTier2IndexAllowlist(slugs) {
  const normalized = Array.from(parseTier2Allowlist(slugs)).join(',');
  await prisma.adminSetting.upsert({
    where: { key: TIER2_ALLOWLIST_KEY },
    create: { key: TIER2_ALLOWLIST_KEY, value: normalized },
    update: { value: normalized },
  });
  tier2AllowlistCache = { value: parseTier2Allowlist(normalized), expiresAt: Date.now() + TIER2_CACHE_TTL_MS };
  return normalized;
}

const DEFAULT_COHORT_POLICY = Object.freeze({
  coreThreshold: 48,
  nonCoreThreshold: 75,
  impressionFloor: 5,
});

async function getIndexingPolicy() {
  try {
    const settings = await prisma.adminSetting.findMany({
      where: { key: { in: [
        THRESHOLD_KEY, DISABLED_KEY, CORE_THRESHOLD_KEY,
        NONCORE_THRESHOLD_KEY, IMPRESSION_FLOOR_KEY,
      ] } },
      select: { key: true, value: true },
    });
    const byKey = new Map(settings.map(setting => [setting.key, setting.value]));
    const threshold = Number.parseInt(byKey.get(THRESHOLD_KEY), 10);
    const coreThreshold = Number.parseInt(byKey.get(CORE_THRESHOLD_KEY), 10);
    const nonCoreThreshold = Number.parseInt(byKey.get(NONCORE_THRESHOLD_KEY), 10);
    const impressionFloor = Number.parseInt(byKey.get(IMPRESSION_FLOOR_KEY), 10);

    return {
      threshold: Number.isFinite(threshold) ? threshold : DEFAULT_INDEX_THRESHOLD,
      disabled: byKey.get(DISABLED_KEY) === 'true',
      coreThreshold: Number.isFinite(coreThreshold) ? coreThreshold : DEFAULT_COHORT_POLICY.coreThreshold,
      nonCoreThreshold: Number.isFinite(nonCoreThreshold) ? nonCoreThreshold : DEFAULT_COHORT_POLICY.nonCoreThreshold,
      impressionFloor: Number.isFinite(impressionFloor) ? impressionFloor : DEFAULT_COHORT_POLICY.impressionFloor,
    };
  } catch {
    return {
      threshold: DEFAULT_INDEX_THRESHOLD,
      disabled: false,
      ...DEFAULT_COHORT_POLICY,
    };
  }
}

function isScoreIndexable(score, policy) {
  if (policy?.disabled) return false;
  return isIndexable(score, policy?.threshold ?? DEFAULT_INDEX_THRESHOLD);
}

/**
 * The production SEO gate. A single global quality threshold cannot represent
 * this catalogue: no core FPGA row currently reaches 75, while 40K unrelated
 * commodity rows do. Preserve the site's actual topic at its calibrated floor,
 * require stronger evidence elsewhere, and never discard a URL that has earned
 * a click or a meaningful number of Search impressions.
 */
function isProductIndexable(product, policy) {
  if (policy?.disabled || product?.duplicateOfId != null) return false;
  if (product?.indexOverride !== null && product?.indexOverride !== undefined) {
    return product.indexOverride === true;
  }
  if (['invalid', 'partial'].includes(product?.pnSyntax)) return false;

  const clicks = Number(product?.seoClicks) || 0;
  const impressions = Number(product?.seoImpressions) || 0;
  if (clicks > 0 || impressions >= (policy?.impressionFloor ?? DEFAULT_COHORT_POLICY.impressionFloor)) {
    return true;
  }

  const score = Number(product?.qualityScore) || 0;
  return product?.isProgrammableLogic
    ? score >= (policy?.coreThreshold ?? DEFAULT_COHORT_POLICY.coreThreshold)
    : score >= (policy?.nonCoreThreshold ?? DEFAULT_COHORT_POLICY.nonCoreThreshold);
}

async function shouldProductBeIndexable(productOrScore) {
  const policy = await getIndexingPolicy();
  // Backward-compatible fallback for callers not migrated yet. New code must
  // pass the product so topic and GSC evidence are not silently discarded.
  if (typeof productOrScore === 'number') return isScoreIndexable(productOrScore, policy);
  return isProductIndexable(productOrScore, policy);
}

async function setIndexingPolicy({ threshold, disabled }) {
  const writes = [];

  if (threshold !== undefined) {
    writes.push(prisma.adminSetting.upsert({
      where: { key: THRESHOLD_KEY },
      create: { key: THRESHOLD_KEY, value: String(threshold) },
      update: { value: String(threshold) },
    }));
  }

  if (disabled !== undefined) {
    writes.push(prisma.adminSetting.upsert({
      where: { key: DISABLED_KEY },
      create: { key: DISABLED_KEY, value: disabled ? 'true' : 'false' },
      update: { value: disabled ? 'true' : 'false' },
    }));
  }

  if (writes.length) {
    await prisma.$transaction(writes);
  }
}

export {
  DEFAULT_INDEX_THRESHOLD,
  DEFAULT_COHORT_POLICY,
  TIER2_ALLOWLIST_KEY,
  getIndexingPolicy,
  getTier2IndexAllowlist,
  setTier2IndexAllowlist,
  isProductIndexable,
  isScoreIndexable,
  setIndexingPolicy,
  shouldProductBeIndexable,
};
