import { decodePartNumber } from './fpga-part-decode.js';
import { extractHighlightSpecs } from './spec-normalizer.js';
import { resolveProductIndexTier } from './index-tier.js';
import { getStatusInfo } from './product-status.js';

const MAX_FULL_TITLE_LEN = 65; // Total including " | FPGACenter" (13 chars) -> base <= 52 chars
const MAX_META_DESC_LEN = 160;

/**
 * Return a verified, full ordering-code decode for programmable logic parts,
 * or null when the part number is unrecognized, partial, or syntax-flagged.
 */
export function getVerifiedPartDecode(product) {
  if (!product?.partNumber) return null;
  if (['invalid', 'partial'].includes(product.pnSyntax)) return null;
  if (/Stratix V/i.test(product.catalogFamily || '')) return null;

  const decoded = decodePartNumber(product.partNumber);
  if (!decoded || decoded.partial || !Array.isArray(decoded.segments) || decoded.segments.length === 0) {
    return null;
  }
  return decoded;
}

const CATEGORY_TYPE_MAP = {
  'fpgas': 'FPGA',
  'cplds': 'CPLD',
  'plds': 'PLD',
  'fpga-config-proms': 'Config PROM',
  'fpgas-with-mcu': 'FPGA',
  'soc': 'SoC',
  'microcontrollers': 'MCU',
  'memory': 'Memory',
};

function resolveProductType(product, tier) {
  const slug = String(product?.category?.slug || '').toLowerCase();
  if (slug === 'soc' && tier === 1) return 'SoC FPGA';
  if (CATEGORY_TYPE_MAP[slug]) return CATEGORY_TYPE_MAP[slug];

  const rawName = String(product?.category?.name || '').trim();
  if (!rawName) return tier === 1 ? 'FPGA' : 'IC';
  if (/^FPGAs?$/i.test(rawName)) return 'FPGA';
  if (/^CPLDs?$/i.test(rawName)) return 'CPLD';
  if (/^PLDs?$/i.test(rawName)) return 'PLD';
  return rawName
    .replace(/\s*\([^)]*\)\s*/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function cleanSeriesName(rawSeries, mfr, type) {
  if (!rawSeries) return '';
  let s = String(rawSeries).trim();
  // Strip leading manufacturer name if already present
  if (mfr) {
    const mfrWords = mfr.split(/[\s/]+/).filter(Boolean);
    for (const w of [mfr, ...mfrWords]) {
      if (w.length >= 3) {
        const re = new RegExp(`^${w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s+`, 'i');
        s = s.replace(re, '');
      }
    }
  }
  // Strip trailing type word if already appended separately
  if (type) {
    const reEnd = new RegExp(`\\s+${type.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`, 'i');
    s = s.replace(reEnd, '');
  }
  return s.trim();
}

function cleanPackage(product, decoded) {
  const raw = String(product?.packageType || '').trim();
  if (raw && !/^[-—/]+$/.test(raw)) {
    // Prefer concise package code before parenthetical details if very long
    const short = raw.replace(/\s*\([^)]*\)/g, '').trim();
    return short.length <= 24 ? short : raw.slice(0, 24).trim();
  }
  const decodedPkg = decoded?.segments?.find(s => s.label === 'Package')?.part;
  return decodedPkg ? String(decodedPkg).trim() : '';
}

function extractTemperatureGrade(product, decoded) {
  const tempSeg = decoded?.segments?.find(s => /temperature/i.test(s.label || ''));
  if (tempSeg?.meaning) {
    return tempSeg.meaning.split(/\s*[(,]/)[0].trim();
  }
  if (product?.specs) {
    try {
      const parsed = typeof product.specs === 'object' ? product.specs : JSON.parse(product.specs);
      for (const [k, v] of Object.entries(parsed || {})) {
        if (/operating\s*temp|temperature/i.test(k) && v && String(v).trim() !== '-') {
          return String(v).trim();
        }
      }
    } catch {}
  }
  return '';
}

/**
 * Unified single template for product page <title> (C2) and <meta description> (C3).
 *
 * Title template (root layout appends " | FPGACenter"):
 *   Tier 1:   {MPN} - {Manufacturer} {Series} {Type}, {Package} | FPGACenter
 *   Tier 2/3: {MPN} - {Manufacturer} {Type}, {Package} | FPGACenter
 *   If total length > 65 chars, drop Package first, then Series.
 *   Never include "Datasheet" unless a real datasheet link exists on the page.
 *
 * Meta description template:
 *   {MPN}: {Manufacturer} {Series} {Type}, {Spec1}, {Spec2}, {Package}, {Temp}.
 *   Lifecycle: {Status}. Request a quote with lot and date-code verification.
 */
export function buildProductSeoCopy(product, siteName = 'FPGACenter') {
  const pn = String(product?.partNumber || '').trim();
  const mfr = String(product?.manufacturer || 'Electronic Component').trim();
  const decoded = getVerifiedPartDecode(product);
  const tier = resolveProductIndexTier(product);
  const isTier1 = tier === 1 || Boolean(decoded?.family);
  const type = resolveProductType(product, isTier1 ? 1 : tier);
  const rawSeries = decoded?.family || product?.catalogFamily || '';
  const series = cleanSeriesName(rawSeries, mfr, type);
  const pkg = cleanPackage(product, decoded);

  const suffixLen = ` | ${siteName}`.length;
  const maxBaseLen = MAX_FULL_TITLE_LEN - suffixLen;

  // Build ordered title candidates: full -> without package -> without series -> MPN - Mfr -> MPN
  const subjectWithSeries = [mfr, series, type].filter(Boolean).join(' ');
  const subjectNoSeries = [mfr, type].filter(Boolean).join(' ');

  const candidates = isTier1
    ? [
        pkg ? `${pn} - ${subjectWithSeries}, ${pkg}` : `${pn} - ${subjectWithSeries}`,
        `${pn} - ${subjectWithSeries}`,
        `${pn} - ${subjectNoSeries}`,
        `${pn} - ${mfr}`,
        pn,
      ]
    : [
        pkg ? `${pn} - ${subjectNoSeries}, ${pkg}` : `${pn} - ${subjectNoSeries}`,
        `${pn} - ${subjectNoSeries}`,
        `${pn} - ${mfr}`,
        pn,
      ];

  const title = candidates.find(c => c.length <= maxBaseLen) || pn;

  // Build C3 meta description
  const specPieces = [];
  if (product?.specs && !['invalid', 'partial'].includes(product.pnSyntax)) {
    const highlights = extractHighlightSpecs(product.specs, 2)
      .filter(([, val]) => val && val.length <= 28 && !/in\s*stock|\$|usd/i.test(val))
      .map(([k, v]) => `${v} ${k}`.length <= 30 ? `${k}: ${v}` : v);
    specPieces.push(...highlights);
  }
  const tempGrade = extractTemperatureGrade(product, decoded);
  const statusLabel = getStatusInfo(product?.status, product)?.label || 'Verify via RFQ';
  const tail = `Lifecycle: ${statusLabel}. Request a quote with lot and date-code verification.`;

  const identity = isTier1 && series ? subjectWithSeries : subjectNoSeries;
  const detailParts = [identity, ...specPieces, pkg, tempGrade].filter(Boolean);

  // Progressively trim optional details so description stays <= 160 chars cleanly
  let description = `${pn}: ${detailParts.join(', ')}. ${tail}`;
  if (description.length > MAX_META_DESC_LEN && tempGrade) {
    const withoutTemp = [identity, ...specPieces, pkg].filter(Boolean);
    description = `${pn}: ${withoutTemp.join(', ')}. ${tail}`;
  }
  if (description.length > MAX_META_DESC_LEN && specPieces.length > 0) {
    const withoutSpecs = [identity, pkg].filter(Boolean);
    description = `${pn}: ${withoutSpecs.join(', ')}. ${tail}`;
  }
  if (description.length > MAX_META_DESC_LEN) {
    description = `${pn}: ${identity}. ${tail}`;
  }
  if (description.length > MAX_META_DESC_LEN) {
    description = description.slice(0, MAX_META_DESC_LEN - 1).replace(/\s+\S*$/, '') + '.';
  }

  return {
    title,
    description,
    decoded,
  };
}
