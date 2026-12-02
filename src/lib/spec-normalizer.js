const JUNK_SPEC_VALUES = new Set([
  '',
  '-',
  '—',
  '–',
  'n/a',
  'na',
  'null',
  'undefined',
  'tbd',
  '?',
]);

const MOJIBAKE_RE = /[掳碌虏庐鈥卤惟鈮]/;
const SCRAPE_JUNK_VALUE_RE = /vendor is not defined|vendor omitted|provided as per user requirements|discontinued at digi-?key|\bdigi-?key\b|\bmouser\b|\bfarnell\b|\bnewark\b|\belement14\b/i;
const EXCLUDED_SPEC_KEY_RE = /^(?:category|product\s*status|part\s*status|lifecycle\s*status)$/i;
const COMPLIANCE_OR_PACKAGING_KEY_RE = /^(?:china\s+rohs|eu\s+rohs|rohs|reach|us\s+eccn|eccn|hts|msl|moisture\s+sensitivity|package\s*\/\s*case|supplier\s+device\s+package|mounting\s+type|base\s+product\s+number|series|packaging)/i;

export function isJunkSpecValue(value) {
  if (value === null || value === undefined) return true;
  const trimmed = String(value).replace(/\s+/g, ' ').trim();
  if (JUNK_SPEC_VALUES.has(trimmed.toLowerCase())) return true;
  if (MOJIBAKE_RE.test(trimmed)) return true;
  if (SCRAPE_JUNK_VALUE_RE.test(trimmed)) return true;
  return false;
}

export function isExcludedSpecKey(rawKey) {
  const collapsed = String(rawKey || '').replace(/\s+/g, ' ').trim();
  return !collapsed || EXCLUDED_SPEC_KEY_RE.test(collapsed);
}

export function cleanSpecKey(rawKey) {
  if (!rawKey) return '';
  let key = String(rawKey);
  if (!key.includes(' ')) {
    key = key.replace(/([a-z0-9])([A-Z])/g, '$1 $2');
  }
  key = key
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/\(\s+/g, '(')
    .replace(/\s+\)/g, ')')
    .replace(/\s+,/g, ',')
    .replace(/\b([A-Za-z0-9]+)\/\s+([A-Za-z0-9]+)\b/g, '$1/$2')
    .replace(/\bRo\s+Hs\b/gi, 'RoHS')
    .replace(/(^|\s)-3db\b/gi, '$1-3dB')
    .replace(/\b((?:[A-Z]\s+)+[A-Z])(s\b|\b)/g, (_, caps, suffix) => caps.replace(/\s+/g, '') + (suffix || ''));
  return key;
}

export function cleanSpecValue(rawValue) {
  return String(rawValue ?? '').replace(/\s{2,}/g, ' ').trim();
}

export function isComplianceOrPackagingKey(cleanKey) {
  return COMPLIANCE_OR_PACKAGING_KEY_RE.test(String(cleanKey || '').trim());
}

export function normalizeSpecEntries(specsInput) {
  if (!specsInput) return [];
  let specsObj = specsInput;
  if (typeof specsInput === 'string') {
    try {
      specsObj = JSON.parse(specsInput);
    } catch {
      return [];
    }
  }
  if (!specsObj || typeof specsObj !== 'object' || Array.isArray(specsObj)) return [];

  const seen = new Set();
  const electrical = [];
  const secondary = [];

  for (const [rawKey, rawValue] of Object.entries(specsObj)) {
    if (isExcludedSpecKey(rawKey) || isJunkSpecValue(rawValue)) continue;
    const key = cleanSpecKey(rawKey);
    const value = cleanSpecValue(rawValue);
    if (!key || !value) continue;
    const dedupeKey = key.toLowerCase();
    if (seen.has(dedupeKey)) continue;
    seen.add(dedupeKey);

    if (isComplianceOrPackagingKey(key)) {
      secondary.push([key, value]);
    } else {
      electrical.push([key, value]);
    }
  }

  return [...electrical, ...secondary];
}

export function extractHighlightSpecs(specsInput, limit = 5) {
  const candidates = normalizeSpecEntries(specsInput)
    .filter(([key, value]) => !isComplianceOrPackagingKey(key) && value.length <= 80);
  const electrical = [];
  const temp = [];
  for (const entry of candidates) {
    if (/^operating temperature$/i.test(entry[0])) temp.push(entry);
    else electrical.push(entry);
  }
  return [...electrical, ...temp].slice(0, limit);
}
