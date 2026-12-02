import { decodePartNumber } from './fpga-part-decode.js';
import { extractHighlightSpecs } from './spec-normalizer.js';

const MAX_TITLE_BASE_LEN = 51; // Leaves room for root layout's " | FPGACenter" (<= 64 chars total)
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

function compactDecodedSummary(decoded) {
  if (!decoded) return '';
  const pkg = decoded.segments.find(s => s.label === 'Package')?.part;
  const speed = decoded.segments.find(s => s.label === 'Speed grade' || s.label === 'Speed')?.part;
  const tempSeg = decoded.segments.find(s => s.label === 'Temperature grade');
  const tempWord = tempSeg?.meaning?.split(/\s+/)[0]; // e.g. Commercial / Industrial / Automotive
  return [decoded.family, pkg, speed, tempWord].filter(Boolean).join(', ');
}

/**
 * Build clean, high-CTR title and meta description without trailing-space
 * punctuation bugs or unverified stock/pricing claims.
 */
export function buildProductSeoCopy(product, siteName = 'FPGACenter') {
  const mfr = product.manufacturer || 'Electronic Component';
  const categoryName = product.category?.name || '';
  const decoded = getVerifiedPartDecode(product);

  const pn = product.partNumber;
  const titleCandidates = decoded?.family
    ? [
        `${pn} ${decoded.family} — Datasheet & Specs`,
        `${pn} (${decoded.family}) — Specs & Pinout`,
        `${pn} ${mfr} — Datasheet & Specs`,
        `${pn} — Datasheet & Specs`,
        pn,
      ]
    : [
        `${pn} ${mfr} — Datasheet, Specs & Quote`,
        `${pn} (${mfr}) — Specs & Sourcing`,
        `${pn} — Datasheet, Specs & Sourcing`,
        `${pn} — Specs & Sourcing`,
        `${pn} (${mfr})`,
        `${pn} - ${mfr}`,
        pn,
      ];
  const defaultTitle = titleCandidates.find(c => c.length <= MAX_TITLE_BASE_LEN) || pn;

  const isConstrained = ['obsolete', 'eol', 'nrnd', 'lastbuy'].includes(product.status);
  const tail = isConstrained
    ? `Obsolete/EOL sourcing with lot & date-code verification at ${siteName}.`
    : `Request a quote with lot & date-code verification at ${siteName}.`;

  let lead;
  if (decoded) {
    const summary = compactDecodedSummary(decoded);
    lead = `${product.partNumber} (${summary}) by ${mfr}.`;
  } else {
    const leadParts = [`${product.partNumber} by ${mfr}`];
    if (categoryName) leadParts.push(`(${categoryName})`);
    if (product.packageType) leadParts.push(`in ${product.packageType} package`);
    if (product.specs && !['invalid', 'partial'].includes(product.pnSyntax)) {
      const quickSpecs = extractHighlightSpecs(product.specs, 2)
        .filter(([, val]) => val.length <= 28)
        .map(([k, v]) => `${k}: ${v}`);
      if (quickSpecs.length > 0) {
        const withSpecs = `${leadParts.join(' ')} (${quickSpecs.join(', ')}). ${tail}`;
        if (withSpecs.length <= MAX_META_DESC_LEN) {
          leadParts.push(`(${quickSpecs.join(', ')})`);
        }
      }
    }
    lead = `${leadParts.join(' ')}.`;
  }

  let description = `${lead} ${tail}`;
  if (description.length > MAX_META_DESC_LEN) {
    const shortTail = isConstrained
      ? `Verified EOL sourcing & RFQ at ${siteName}.`
      : `Request a quote at ${siteName}.`;
    description = `${lead} ${shortTail}`;
  }
  if (description.length > MAX_META_DESC_LEN) {
    description = description.slice(0, MAX_META_DESC_LEN - 1).replace(/\s+\S*$/, '') + '.';
  }

  return {
    title: defaultTitle,
    description,
    decoded,
  };
}
