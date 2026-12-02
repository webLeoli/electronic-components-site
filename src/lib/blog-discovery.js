import { DomUtils, parseDocument } from 'htmlparser2';
import { escapeHtml } from './text.js';

// Generic catalogue and editorial terms alone do not make two guides related.
const generic = new Set(('a an and are as at by can for from how in into is of on or the to vs what when which with ' +
  'all best buyer buying choose choosing common complete explained guide introduction new old practical understanding using ' +
  'application applications board boards chip chips circuit circuits component components design designs device devices ' +
  'electronic electronics engineering family families fpga fpgas cpld cplds ic ics industrial legacy part parts ' +
  'procurement product products programmable selection series semiconductor sourcing supply system technical xilinx amd altera intel lattice microchip ' +
  'about analog automotive bus chain compliance cross data discontinued distribution eol interface lifecycle logic memory number numbers ' +
  'obsolete obsolescence quality reference replacement required risk second source suppliers use used').split(' '));

function normalize(text) {
  return String(text || '').normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
}

function terms(text) {
  return normalize(text).split(' ').filter(word => word.length >= 3 && !generic.has(word) && !/^\d+$/.test(word));
}

function phrases(value) {
  return [...new Set(String(value || '').split(/[,;]/).map(normalize)
    .filter(phrase => terms(phrase).length || (/[a-z]/.test(phrase) && /\d/.test(phrase))))];
}

function containsPhrase(text, phrase) {
  return (' ' + text + ' ').includes(' ' + phrase + ' ');
}

function publishedTime(post) {
  return new Date(post.publishedAt || post.createdAt).getTime();
}

function isBodyParagraph(node) {
  if (node.name !== 'p') return false;
  let parent = node.parent;
  while (parent?.name === 'div') parent = parent.parent;
  return parent?.type === 'root';
}

// Insert after an intact paragraph. Leave author markup, lists, tables, and hand-written links intact.
export function linkNewerArticles(html, source, candidates, siteUrl) {
  const document = parseDocument(html, { withEndIndices: true });
  const paragraphs = DomUtils.findAll(isBodyParagraph, document.children)
    .map(node => ({ end: node.endIndex + 1, text: normalize(DomUtils.textContent(node)) }));
  const linked = new Set();
  const siteHost = new URL(siteUrl).hostname.replace(/^www\./, '');
  for (const a of DomUtils.findAll(node => node.name === 'a', document.children)) {
    try {
      const url = new URL(a.attribs.href, siteUrl);
      if (['http:', 'https:'].includes(url.protocol) && url.hostname.replace(/^www\./, '') === siteHost) {
        linked.add(decodeURIComponent(url.pathname).replace(/\/$/, ''));
      }
    } catch { /* Non-URL anchors do not identify a related article. */ }
  }
  const sourceTags = phrases(source.tags);
  const untagged = !String(source.tags || '').trim();
  const sourceParts = new Set(phrases(source.relatedProducts));
  const sourceTitle = normalize(source.title);
  const sourceTerms = new Set(terms(source.title));
  const matches = [];
  const sourceDate = publishedTime(source);
  for (const candidate of candidates) {
    const date = publishedTime(candidate);
    if (candidate.id === source.id || date < sourceDate || (date === sourceDate && candidate.id <= source.id)) continue;
    if (linked.has('/blog/' + candidate.slug)) continue;
    const title = normalize(candidate.title);
    const tags = phrases(candidate.tags);
    const mentioned = topic => paragraphs.some(p => containsPhrase(p.text, topic));
    const shared = new Set(sourceTags.filter((topic, index) =>
      containsPhrase(title, topic) && (index < 2 || containsPhrase(sourceTitle, topic) || mentioned(topic))));
    for (const [index, topic] of tags.entries()) {
      const inTitle = containsPhrase(title, topic);
      const inSourceTitle = containsPhrase(sourceTitle, topic);
      const primaryOnBoth = index < 2 && sourceTags.slice(0, 2).includes(topic);
      const identifier = /\d/.test(topic) || / [ivx]+$/.test(topic);
      if (sourceTags.includes(topic) && (inTitle || inSourceTitle || primaryOnBoth)) shared.add(topic);
      else if ((inTitle || index < 2) && (identifier || topic.includes(' ')) &&
               (inSourceTitle || (untagged && mentioned(topic)))) shared.add(topic);
    }
    // Recommended product lists often reuse the same examples across unrelated guides.
    // A model identifies the topic when a headline names it, or when the newer guide tags it explicitly.
    for (const part of phrases(candidate.relatedProducts)) {
      if (containsPhrase(sourceTitle, part) ||
          ((containsPhrase(title, part) || tags.includes(part)) && (sourceParts.has(part) || mentioned(part)))) shared.add(part);
    }
    const sharedWords = [...new Set(terms(title).filter(word => sourceTerms.has(word)))];
    if (!shared.size && sharedWords.length < 2) continue;
    const topics = [...shared, ...sharedWords];
    const paragraph = paragraphs.find(p => topics.some(topic => containsPhrase(p.text, topic)));
    matches.push({ candidate, date, end: paragraph?.end ?? html.length, score: shared.size * 2 + sharedWords.length });
  }
  // Reserve the first link for the newest genuinely related publication; the second can be the strongest match.
  matches.sort((a, b) => b.date - a.date || b.candidate.id - a.candidate.id);
  const newest = matches.shift();
  if (!newest) return html;
  matches.sort((a, b) => b.score - a.score || b.date - a.date || b.candidate.id - a.candidate.id);
  const insertions = new Map();
  for (const { candidate, end } of [newest, ...matches.slice(0, 1)]) {
    const anchor = '<a href="/blog/' + escapeHtml(encodeURIComponent(candidate.slug)) + '">' + escapeHtml(candidate.title) + '</a>';
    if (!insertions.has(end)) insertions.set(end, []);
    insertions.get(end).push(anchor);
  }
  let output = html;
  for (const [end, anchors] of [...insertions].sort(([a], [b]) => b - a)) {
    const related = '<p class="blog-inline-reading">Further reading &middot; ' + anchors.join(' &middot; ') + '</p>';
    output = output.slice(0, end) + related + output.slice(end);
  }
  return output;
}

const CONTEXTUAL_RESOURCE_RULES = [
  {
    match: /(spartan-?6|xc6slx)/i,
    links: [
      { href: '/fpga-sourcing/xilinx-spartan-6', label: 'Xilinx Spartan-6 Sourcing Hub' },
      { href: '/fpga/xc6slx9', label: 'XC6SLX9 Ordering Code & Package Matrix' },
    ],
  },
  {
    match: /(cyclone|ep4ce|5ce)/i,
    links: [
      { href: '/fpga-sourcing/altera-cyclone', label: 'Altera Cyclone Legacy Sourcing Hub' },
      { href: '/fpga/ep4ce22', label: 'EP4CE22 Package & Speed Grade Matrix' },
    ],
  },
  {
    match: /(max-?cpld|max\s*(?:3000|7000|ii|\bii\b)|epm7|epm2)/i,
    links: [
      { href: '/fpga-sourcing/altera-max', label: 'Altera MAX CPLD Sourcing Hub' },
      { href: '/tools/fpga-part-number-decoder', label: 'FPGA & CPLD Part Number Decoder' },
    ],
  },
  {
    match: /(machxo|lattice|ecp\d)/i,
    links: [
      { href: '/fpga-sourcing/lattice-machxo', label: 'Lattice MachXO & ECP Sourcing Hub' },
      { href: '/fpga/lcmxo2-1200', label: 'LCMXO2-1200 Ordering Matrix' },
    ],
  },
  {
    match: /(proasic|actel|igloo)/i,
    links: [
      { href: '/fpga-sourcing/microsemi-actel-fpga', label: 'Actel / Microchip ProASIC & IGLOO Hub' },
      { href: '/fpga/m2gl025', label: 'M2GL025 Package & Ordering Matrix' },
    ],
  },
  {
    match: /(choose-right-fpga|fpga-obsolescence|fpga|cpld)/i,
    links: [
      { href: '/fpga-sourcing', label: 'Obsolete & Legacy FPGA/CPLD Sourcing' },
      { href: '/tools/fpga-part-number-decoder', label: 'FPGA Part Number Decoder Tool' },
    ],
  },
  {
    match: /(counterfeit|idea-std-1010|bom-scrubbing|obsolete-electronic)/i,
    links: [
      { href: '/quality', label: 'IDEA-STD-1010 Inspection & Quality Controls' },
      { href: '/bom', label: 'Upload BOM for Lifecycle & Quote Review' },
    ],
  },
  {
    match: /(ldo-cross-reference|analog-power)/i,
    links: [
      { href: '/category/linear-regulators-ldo', label: 'Linear Regulators (LDO) Catalog' },
      { href: '/blog/dc-dc-regulator-replacement-guide', label: 'DC-DC Switching Regulator Replacement Guide' },
    ],
  },
  {
    match: /(dc-dc-regulator)/i,
    links: [
      { href: '/category/dc-dc-switching-regulators', label: 'DC-DC Switching Regulators Catalog' },
      { href: '/blog/ldo-cross-reference-guide', label: 'LDO Linear Regulator Cross-Reference Guide' },
    ],
  },
  {
    match: /(supervisor-reset)/i,
    links: [
      { href: '/category/supervisors-reset', label: 'Supervisors & Reset ICs Catalog' },
      { href: '/blog/analog-power-second-sourcing-guide', label: 'Analog & Power Second-Sourcing Guide' },
    ],
  },
  {
    match: /(op-amp)/i,
    links: [
      { href: '/category/op-amps', label: 'Op Amps & Instrumentation Amplifiers' },
      { href: '/blog/analog-power-second-sourcing-guide', label: 'Analog & Power Second-Sourcing Guide' },
    ],
  },
  {
    match: /(clock-generator|pll)/i,
    links: [
      { href: '/category/clock-generators-plls', label: 'Clock Generators, PLLs & Synthesizers' },
      { href: '/blog/eol-nrnd-obsolete-ic-lifecycle-explained', label: 'EOL, NRND & Obsolete IC Lifecycle Guide' },
    ],
  },
  {
    match: /(stm32|gd32|mcu-second-source)/i,
    links: [
      { href: '/category/microcontrollers', label: 'Microcontrollers (MCU) Catalog' },
      { href: '/robotics-sourcing/mcu-control', label: 'Robotics MCU Cross-Reference Hub' },
    ],
  },
  {
    match: /(mlcc|capacitor)/i,
    links: [
      { href: '/category/capacitors', label: 'Capacitors Catalog' },
      { href: '/blog/bom-scrubbing-lifecycle-risk-analysis', label: 'BOM Scrubbing & Lifecycle Risk Analysis' },
    ],
  },
];

// Connect guides that have zero or one inline link to their core sourcing hubs,
// category listings, or free engineering tools without duplicating existing links.
export function linkContextualResources(html, post, siteUrl = 'https://fpgacenter.com') {
  if (!html || !post) return html;
  const document = parseDocument(html, { withEndIndices: true });
  const existingPaths = new Set();
  const siteHost = new URL(siteUrl).hostname.replace(/^www\./, '');
  let internalCount = 0;

  for (const a of DomUtils.findAll(node => node.name === 'a', document.children)) {
    const href = a.attribs?.href || '';
    if (!href) continue;
    try {
      const url = new URL(href, siteUrl);
      if (['http:', 'https:'].includes(url.protocol) && url.hostname.replace(/^www\./, '') === siteHost) {
        existingPaths.add(decodeURIComponent(url.pathname).replace(/\/$/, '') || '/');
        internalCount += 1;
      }
    } catch { /* Ignore non-URL anchors. */ }
  }

  if (internalCount >= 2) return html;

  const haystack = `${post.slug || ''} ${post.title || ''} ${post.tags || ''}`;
  const candidates = [];
  const seenHref = new Set(existingPaths);
  for (const rule of CONTEXTUAL_RESOURCE_RULES) {
    if (!rule.match.test(haystack)) continue;
    for (const link of rule.links) {
      if (seenHref.has(link.href)) continue;
      seenHref.add(link.href);
      candidates.push(link);
      if (candidates.length >= 2 - internalCount) break;
    }
    if (candidates.length >= 2 - internalCount) break;
  }

  if (candidates.length === 0) return html;

  const paragraphs = DomUtils.findAll(isBodyParagraph, document.children)
    .map(node => ({ end: node.endIndex + 1 }));
  const insertAt = paragraphs.length >= 2
    ? paragraphs[Math.min(2, paragraphs.length - 1)].end
    : html.length;
  const anchors = candidates.map(
    link => '<a href="' + escapeHtml(link.href) + '">' + escapeHtml(link.label) + '</a>'
  );
  const block = '<p class="blog-inline-reading">Sourcing resources &middot; ' + anchors.join(' &middot; ') + '</p>';
  return html.slice(0, insertAt) + block + html.slice(insertAt);
}
