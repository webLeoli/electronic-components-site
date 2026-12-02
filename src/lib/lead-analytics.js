'use client';

const ENTRY_POINTS = new Set(['decoder', 'lifecycle_guide', 'family_guide', 'speed_guide', 'inspection_guide']);
const sentLeads = new Set();

export function rfqEntry(value) {
  return ENTRY_POINTS.has(value) ? value : 'standard';
}

// Analytics must never interrupt a successful enquiry. Contact details and
// free-text part numbers are deliberately excluded from these events.
export function trackFunnelEvent(name, params = {}) {
  if (typeof window === 'undefined' || window.location.pathname.startsWith('/admin')) return false;
  try {
    if (typeof window.gtag !== 'function') {
      window.dataLayer = window.dataLayer || [];
      window.gtag = function () { window.dataLayer.push(arguments); };
    }
    window.gtag('event', name, params);
    return true;
  } catch { return false; }
}

export function trackAcceptedLead(response, { lineCount, hasBom, entry } = {}) {
  if (response?.success !== true || response.analyticsEligible !== true || !Number.isSafeInteger(response.id) || response.id <= 0) return false;
  const key = `fpga-lead:${response.id}`;
  if (sentLeads.has(key)) return false;
  try { if (window.sessionStorage.getItem(key)) return false; } catch {}
  const sent = trackFunnelEvent('generate_lead', {
    method: 'rfq_form',
    rfq_line_count: Math.max(1, Math.min(1000, Number(lineCount) || 1)),
    has_bom: Boolean(hasBom),
    rfq_entry: rfqEntry(entry),
  });
  if (sent) {
    sentLeads.add(key);
    try { window.sessionStorage.setItem(key, '1'); } catch {}
  }
  return sent;
}
