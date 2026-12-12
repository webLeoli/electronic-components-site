import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { buildProductSeoCopy, getVerifiedPartDecode } from '../src/lib/product-seo-copy.js';
import { generateProductJsonLd } from '../src/lib/seo.js';
import { computeQualityScore } from '../src/lib/quality-score.js';
import { cleanSpecKey, normalizeSpecEntries, extractHighlightSpecs } from '../src/lib/spec-normalizer.js';
import { formatListingDescription, safeCatalogDescription } from '../src/lib/catalog-policy.js';
import { isProductIndexable } from '../src/lib/indexing-policy.js';
import { getContextualGuides } from '../src/lib/editorial-guides.js';
import { resolveOfficialFamilyDoc, resolveServerDatasheet } from '../src/lib/datasheet-resolver.js';
import { getCoreProductSeo, CORE_PRODUCT_SEO_PARTS } from '../src/data/core-product-seo.js';
import { buildProgrammableLogicWhere } from '../src/lib/fpga-series-data.js';
import { decodePartNumber, extractFpgaBasePart, basePartSlug } from '../src/lib/fpga-part-decode.js';
import { getAllBaseDevices, getBaseDeviceBySlug, getBaseDeviceForPart, getBaseDevicesBySeries, getSiblingBaseDevices } from '../src/lib/fpga-base-devices.js';
import { computeIndexTier, isProductTierIndexable, hasFpgaArchitecture } from '../src/lib/index-tier.js';
import { generateRepresentativeImageAlt } from '../src/lib/product-image-resolver.js';
import { formatCount } from '../src/lib/text.js';
import { honestHtml } from './catalog-http-checks.mjs';

test('product SEO copy eliminates stray punctuation spaces and enriches verified FPGA parts', () => {
  const fpga = buildProductSeoCopy({
    partNumber: 'XC7A35T-1CPG236C',
    manufacturer: 'Xilinx',
    packageType: 'CSBGA-236',
    status: 'active',
    category: { name: 'FPGAs', slug: 'fpgas' },
  });
  assert.ok(!fpga.description.includes(' .'), `Unexpected space before period: ${fpga.description}`);
  assert.ok(fpga.description.length <= 160, `Meta description exceeds 160 chars: ${fpga.description.length}`);
  assert.match(fpga.title, /Artix-7/);
  assert.match(fpga.description, /Artix-7/);
  assert.match(fpga.description, /Request a quote with lot and date-code verification\./);
  assert.ok(!/Datasheet/i.test(fpga.title), 'Title must not claim Datasheet without a verified datasheet link');
  honestHtml(fpga.description, '/product/xilinx/XC7A35T-1CPG236C');

  const genericEol = buildProductSeoCopy({
    partNumber: 'AM26LS31MFKB',
    manufacturer: 'Texas Instruments',
    packageType: 'CFP-16',
    status: 'obsolete',
    category: { name: 'Line Drivers', slug: 'line-drivers' },
  });
  assert.ok(!genericEol.description.includes(' .'), `Unexpected space before period: ${genericEol.description}`);
  assert.ok(genericEol.description.length <= 160);
  assert.match(genericEol.description, /CFP-16/);
  assert.match(genericEol.description, /Lifecycle: Obsolete\./);
  honestHtml(genericEol.description, '/product/texas-instruments/AM26LS31MFKB');
});

test('expanded FPGA decoder accurately covers major Xilinx, Altera/Intel, Lattice and Microchip families', () => {
  const cases = [
    ['XC3S1600E-4FG320I', 'Spartan-3E', 'XC3S1600E'],
    ['XC5VLX85-1FFG676CES', 'Virtex-5', 'XC5VLX85'],
    ['XC2V3000-6FFG1152C', 'Virtex-II', 'XC2V3000'],
    ['XC4052XL-09HQ240C', 'XC4000XL', 'XC4052XL'],
    ['XCZU3CG-L1UBVA530I', 'Zynq UltraScale+', 'XCZU3CG'],
    ['XCZU48DR-L1FSVE1156I', 'Zynq UltraScale+', 'XCZU48DR'],
    ['5SGXEA7K2F40C2LG', 'Stratix V GX', '5SGXEA7'],
    ['5CEFA9U19I7N', 'Cyclone V E', '5CEFA9'],
    ['5M80ZE64I5N', 'MAX V', '5M80Z'],
    ['10AX090S2F45E1SG', 'Arria 10 GX', '10AX090'],
    ['10CL025YE144I7G', 'Cyclone 10 LP', '10CL025'],
    ['1SX280LH3F55I3VG', 'Stratix 10 SX (SoC)', '1SX280'],
    ['AGFB014R24C2I3V', 'Agilex F-Series (AGFB)', 'AGFB014'],
    ['EPM7064LI84-15', 'MAX 7000', 'EPM7064'],
    ['EP4SGX290NF45I3N', 'Stratix IV GX', 'EP4SGX290'],
    ['EP3SL200F1152I3', 'Stratix III L', 'EP3SL200'],
    ['EP20K60ETC144-2', 'APEX 20KE', 'EP20K60E'],
    ['LCMXO2-640HC-4MG132C2U', 'MachXO2', 'LCMXO2-640'],
    ['LCMXO3LF-4300C-5BG400I', 'MachXO3LF', 'LCMXO3LF-4300'],
    ['LFE2-35E-5F672C', 'LatticeECP2', 'LFE2-35E'],
    ['LFE3-150EA-6LFN672C', 'LatticeECP3', 'LFE3-150EA'],
    ['LC4064ZE-5MN144I', 'ispMACH 4000ZE', 'LC4064ZE'],
    ['M2GL025TS-1FGG484M', 'IGLOO2', 'M2GL025TS'],
    ['M2S150T-1FCVG484', 'SmartFusion2 (SoC FPGA)', 'M2S150T'],
    ['MPF300XT-1FCG1152I', 'PolarFire', 'MPF300XT'],
    ['AGL060V2-VQG100', 'IGLOO', 'AGL060V2'],
    ['A54SX16A-FGG256M', 'SX-A Antifuse FPGA', 'A54SX16A'],
    ['A42MX16-TQ176A', 'MX Antifuse FPGA', 'A42MX16'],
  ];

  for (const [pn, expectedFamily, expectedBase] of cases) {
    const decoded = decodePartNumber(pn);
    assert.ok(decoded && !decoded.partial, `Expected full decode for ${pn}`);
    assert.equal(decoded.family, expectedFamily, `Family mismatch for ${pn}`);
    assert.equal(decoded.basePart, expectedBase, `basePart mismatch for ${pn}`);
    assert.ok(pn.startsWith(decoded.basePart), `basePart ${decoded.basePart} must be prefix of ${pn}`);
    assert.equal(extractFpgaBasePart(pn), expectedBase);
  }

  // Non-FPGA parts that share XC/EP prefixes must never false-match.
  for (const nonFpga of ['XC7SH125GF,132', 'XC6501A49AGR-G', 'XC2361B24F66LAAHXUMA1', 'EP7311-IV']) {
    const d = decodePartNumber(nonFpga);
    assert.ok(!d || d.partial, `Non-FPGA ${nonFpga} must not fully decode`);
  }
});

test('verified decode skips Stratix V catalog overrides, syntax-flagged rows, and partial hints', () => {
  assert.equal(getVerifiedPartDecode({ partNumber: 'XC7A35T-1CPG236C', pnSyntax: 'invalid' }), null);
  assert.equal(getVerifiedPartDecode({ partNumber: '5SGXEA7K2F40C2', catalogFamily: 'Stratix V GX' }), null);
  assert.equal(getVerifiedPartDecode({ partNumber: 'ICE40HX4K-TQ144' }), null);
  assert.equal(getVerifiedPartDecode({ partNumber: 'EP4CE22F17C6N' })?.family, 'Cyclone IV E');
});

test('FPGA base-device allowlist is clean, unique, and supports bidirectional lookups', () => {
  const all = getAllBaseDevices();
  assert.ok(all.length >= 800, `Expected >= 800 verified base devices, got ${all.length}`);
  const slugs = new Set();
  for (const dev of all) {
    assert.ok(dev.slug && /^[a-z0-9-]+$/.test(dev.slug), `Invalid slug: ${dev.slug}`);
    assert.ok(!slugs.has(dev.slug), `Duplicate slug: ${dev.slug}`);
    slugs.add(dev.slug);
    assert.ok(dev.count >= 3, `Thin base device below threshold: ${dev.basePart}`);
    assert.equal(basePartSlug(dev.basePart), dev.slug);
  }
  const xc7a35t = getBaseDeviceBySlug('xc7a35t');
  assert.ok(xc7a35t && xc7a35t.basePart === 'XC7A35T');
  assert.equal(getBaseDeviceForPart('XC7A35T-1CPG236C')?.slug, 'xc7a35t');
  assert.ok(getBaseDevicesBySeries('xilinx-spartan-6').length > 0);
  assert.ok(getSiblingBaseDevices(xc7a35t).length > 0);
});

test('robots.txt allows pagination and AI search bots while blocking search/facet permutations', () => {
  const routeSrc = fs.readFileSync(new URL('../src/app/robots.txt/route.js', import.meta.url), 'utf8');
  assert.ok(!/User-Agent:\s*Bingbot[\s\S]*?Crawl-delay:/m.test(routeSrc.split('User-Agent: OAI-SearchBot')[0]));
  assert.ok(!/^Disallow:\s*\/\*\?\*\s*$/m.test(routeSrc), 'Wildcard query disallow blocks ?page=2 pagination');
  assert.match(routeSrc, /User-Agent:\s*OAI-SearchBot/);
  assert.match(routeSrc, /User-Agent:\s*PerplexityBot/);
  assert.match(routeSrc, /Disallow:\s*\/search/);
  assert.match(routeSrc, /Disallow:\s*\/\*\?\*sort=/);
});

test('OpenResty guard permits valid category pagination past page 99 up to 19,999', () => {
  const guardConf = fs.readFileSync(new URL('../ops/openresty/00-fpgacenter-guard.conf', import.meta.url), 'utf8');
  assert.ok(!guardConf.includes('[1-9][0-9][0-9]+$'), 'Legacy >=100 page 404 rule still present');
  const reMatch = guardConf.match(/~(\^\/category\/\.\*:[^\s"]+)"?\s+1;/);
  assert.ok(reMatch, 'Expected deep-page regex in 00-fpgacenter-guard.conf');
  const re = new RegExp(reMatch[1]);
  assert.equal(re.test('/category/power-management:100'), false);
  assert.equal(re.test('/category/power-management:11286'), false);
  assert.equal(re.test('/category/power-management:20000'), true);
  assert.equal(re.test('/category/power-management:999999'), true);
});

test('full-site SEO audit fixes: product formatInt import, decoder links, robots rfq guard, footer, 404, category title width, and trust copy', () => {
  const read = (rel) => fs.readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8');

  const productPage = read('src/app/product/[manufacturer]/[partNumber]/page.js');
  assert.match(productPage, /import\s*\{[^}]*\bformatInt\b[^}]*\}\s*from\s*['"]@\/lib\/text['"]/);

  const decoderPage = read('src/app/tools/fpga-part-number-decoder/page.js');
  assert.ok(!decoderPage.includes('/blog/xilinx-part-number-decoder'));
  assert.ok(!decoderPage.includes('/blog/altera-intel-part-number-decoder'));
  assert.match(decoderPage, /\/blog\/sourcing-xilinx-spartan-6-guide/);
  assert.match(decoderPage, /WebApplication/);

  const robotsSrc = read('src/app/robots.txt/route.js');
  assert.match(robotsSrc, /Disallow:\s*\/rfq\?\*/);
  assert.ok(!/^Disallow:\s*\/rfq\s*$/m.test(robotsSrc));

  const footerSrc = read('src/components/Footer.js');
  assert.match(footerSrc, /href="\/tools"/);
  assert.match(footerSrc, /href="\/search"[^>]*rel="nofollow"/);

  const notFoundSrc = read('src/app/not-found.js');
  assert.ok(!notFoundSrc.includes('/search?q='));
  assert.match(notFoundSrc, /\/fpga\/xc6slx9/);

  const seoSrc = read('src/lib/seo.js');
  assert.match(seoSrc, /defaultBase\.length <= 49/);

  const shippingSrc = read('src/app/shipping/page.js');
  assert.ok(!shippingSrc.includes('Free shipping on orders over $500'));
  assert.ok(!shippingSrc.includes('2:00 PM (EST)'));

  const termsSrc = read('src/app/terms/page.js');
  assert.ok(!termsSrc.includes('Insurance coverage is included at no additional charge'));

  const privacySrc = read('src/app/privacy/page.js');
  assert.ok(!privacySrc.includes('offices in China, Hong Kong, and the United States'));
});

test('Round 2 SEO fixes: product title compaction, pagination bounds & ?page=1 omission, SVG IDs, 404 metadata, distributor hubs, and media assets', () => {
  const read = (rel) => fs.readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8');

  // 1. Long MPN + Manufacturer titles stay within SERP pixel/char budget when combined with " | FPGACenter"
  const longMpn = buildProductSeoCopy({
    partNumber: 'RV-3129-C3-32.768KHZ-OPTION-A-TA-QC-T3',
    manufacturer: 'Micro Crystal',
    status: 'active',
  });
  assert.ok(`${longMpn.title} | FPGACenter`.length <= 68, `Overlong title: ${longMpn.title}`);
  const longAdlink = buildProductSeoCopy({
    partNumber: 'Type-C Hub& Adapter Kit JCDP385-1T+1E',
    manufacturer: 'ADLINK Technology',
    status: 'active',
  });
  assert.ok(`${longAdlink.title} | FPGACenter`.length <= 68, `Overlong title: ${longAdlink.title}`);

  // 2. Pagination bounds and zero ?page=1 link pollution
  const paginationSrc = read('src/lib/pagination.js');
  assert.match(paginationSrc, /LISTING_MAX_PAGES\s*=\s*19999/);
  assert.match(paginationSrc, /CATEGORY_MAX_PAGES\s*=\s*19999/);

  const categoryPage = read('src/app/category/[[...slug]]/page.js');
  assert.match(categoryPage, /if \(p > 1\) params\.set\('page', String\(p\)\)/);
  assert.match(categoryPage, /if \(page > 1 && page > totalPages\)/);
  assert.match(categoryPage, /permanentRedirect\(`\/category\/\$\{canonicalCat\.slug\}/);

  const mfrPage = read('src/app/manufacturer/[slug]/page.js');
  assert.match(mfrPage, /const buildPageUrl = \(p\) => \(p <= 1 \? `\/manufacturer\/\$\{slug\}` : `\/manufacturer\/\$\{slug\}\?page=\$\{p\}`\)/);
  assert.match(mfrPage, /isDistributorBrand\(manufacturer\.name\)/);
  assert.ok(!mfrPage.includes('available from verified stock'));

  // 3. Alt/description sanitization & SVG pattern ID sanitization
  const componentImages = read('src/lib/component-images.js');
  assert.match(componentImages, /safeCatalogDescription\(product\.description\)/);

  const productImgComp = read('src/components/ProductImage.js');
  assert.match(productImgComp, /replace\(\/\[\^a-zA-Z0-9_-\]\/g, '_'\)/);

  const product404 = read('src/app/product/[manufacturer]/[partNumber]/not-found.js');
  assert.ok(!product404.includes('Popular Products In Stock'));
  assert.match(product404, /indexable:\s*true/);
  assert.match(product404, /robots:\s*\{\s*index:\s*false,\s*follow:\s*false\s*\}/);

  // 4. Dynamic 404 robots, distributor exclusion & DESC NULLS FIRST guard in sitemap
  const stratixPage = read('src/app/series/altera-stratix-v/page.js');
  assert.match(stratixPage, /if \(page > 1 && page > pages\)/);
  assert.match(stratixPage, /openGraph:/);

  const blogIndex = read('src/app/blog/page.js');
  assert.match(blogIndex, /if \(categorySlug && !category\)/);
  assert.match(blogIndex, /page > totalPages/);

  const fpgaPage = read('src/app/fpga/[slug]/page.js');
  assert.match(fpgaPage, /orderBy:\s*\[\{\s*indexable:\s*'desc'\s*\},\s*\{\s*partNumber:\s*'asc'\s*\}\]/);
  assert.match(fpgaPage, /if \(slug !== device\.slug\) permanentRedirect/);

  const sitemapData = read('src/lib/sitemap-data.js');
  assert.match(sitemapData, /!isDistributorBrand\(m\.name\)/);
  assert.match(sitemapData, /contentUpdatedAt:\s*\{\s*not:\s*null\s*\}/);

  // 5. Real PNG brand assets & valid manifest.webmanifest
  const readPngDims = (rel) => {
    const buf = fs.readFileSync(new URL(`../${rel}`, import.meta.url));
    assert.equal(buf.subarray(0, 8).toString('hex'), '89504e470d0a1a0a', `${rel} must be a valid PNG`);
    return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
  };
  assert.deepEqual(readPngDims('public/og-image.png'), { width: 1200, height: 630 });
  assert.deepEqual(readPngDims('public/icon-192.png'), { width: 192, height: 192 });
  assert.deepEqual(readPngDims('public/icon-512.png'), { width: 512, height: 512 });

  const manifest = JSON.parse(read('public/manifest.webmanifest'));
  assert.equal(manifest.theme_color, '#0F766E');
  assert.ok(manifest.icons.some(i => i.src === '/icon-192.png' && i.sizes === '192x192'));
  assert.ok(!manifest.icons.some(i => i.src === '/icon-512.png' && i.sizes === '192x192'));
});

test('Round 3 SEO fixes: spec normalizer, listing descriptions, syntax gate, sitemapEligible, editorial guides, keywords removal & OpenResty guard', () => {
  const read = (rel) => fs.readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8');

  // 1. Spec key normalization repairs feed artifacts without splitting intact acronyms
  assert.equal(cleanSpecKey('EU RoHS Status'), 'EU RoHS Status');
  assert.equal(cleanSpecKey('US ECCN'), 'US ECCN');
  assert.equal(cleanSpecKey('MSL Rating'), 'MSL Rating');
  assert.equal(cleanSpecKey('P S R R'), 'PSRR');
  assert.equal(cleanSpecKey('I N L/ D N L ( L S B)'), 'INL/DNL (LSB)');
  assert.equal(cleanSpecKey('Number of  L A Bs/ C L Bs'), 'Number of LABs/CLBs');
  assert.equal(cleanSpecKey('Ratio -  S/ H: A D C'), 'Ratio - S/H: ADC');
  assert.equal(cleanSpecKey('Voltage -  Output ( Min/ Fixed)'), 'Voltage - Output (Min/Fixed)');
  assert.equal(cleanSpecKey('Ro Hs  Status'), 'RoHS Status');
  assert.equal(cleanSpecKey('-3db  Bandwidth'), '-3dB Bandwidth');
  assert.equal(cleanSpecKey('supplyVoltage'), 'supply Voltage');

  const dirtySpecs = {
    Category: 'Power Management / LDO',
    'China RoHS Status': 'Green Symbol',
    'EU RoHS Status': 'ROHS3 Compliant',
    'REACH Status': 'Vendor is not defined',
    'US ECCN': 'Provided as per user requirements',
    'Product  Status': 'Discontinued at Digi-Key',
    'Operating  Temperature': '-40°C ~ 125°C',
    'P S R R': '65dB (1kHz)',
    'Current -  Output': '800mA',
    'Voltage -  Output ( Min/ Fixed)': '1.2V',
  };
  const norm = normalizeSpecEntries(dirtySpecs);
  const normKeys = norm.map(([k]) => k);
  assert.ok(!normKeys.includes('Category'));
  assert.ok(!normKeys.includes('Product Status'));
  assert.ok(!norm.some(([, v]) => /Vendor is not defined|Provided as per user requirements|Discontinued at Digi-Key/i.test(v)));
  assert.equal(normKeys[0], 'Operating Temperature');
  assert.equal(normKeys[1], 'PSRR');
  assert.equal(normKeys.at(-1), 'EU RoHS Status');

  const highlights = extractHighlightSpecs(dirtySpecs, 3);
  assert.deepEqual(highlights.map(([k]) => k), ['PSRR', 'Current - Output', 'Voltage - Output (Min/Fixed)']);

  // 2. Listing descriptions sanitize unverified claims without blanking table cells
  const taintedObsolete = {
    partNumber: 'BOS1901CQT',
    manufacturer: 'Boréas Technologies',
    packageType: '20-WFQFN',
    category: { name: 'PMICs' },
    description: 'The BOS1901CQT is a specialized power management IC manufactured by Boréas Technologies. Key technical specifications include 3V ~ 5.5V input voltage, 710µA quiescent current, and -40°C ~ 85°C (TA) operating temperature; design review should also confirm input voltage. This Surface Mount component is supplied in a 20-WFQFN package. Designed for industrial automation, the BOS1901CQT is no longer produced by Boréas Technologies; FPGACenter maintains verified stock sourced through certified supply chain partners.',
  };
  assert.equal(safeCatalogDescription(taintedObsolete.description), null);
  const cleanListing = formatListingDescription(taintedObsolete);
  assert.match(cleanListing, /3V ~ 5\.5V input voltage/);
  assert.ok(!/maintains verified stock|FPGACenter/i.test(cleanListing));
  honestHtml(cleanListing, '/test/listing-desc');

  // 3. Indexing gate rejects partial/invalid pnSyntax unless indexOverride=true
  assert.equal(isProductIndexable({ qualityScore: 80, isProgrammableLogic: true, pnSyntax: 'partial' }, {}), false);
  assert.equal(isProductIndexable({ qualityScore: 80, isProgrammableLogic: true, pnSyntax: 'invalid' }, {}), false);
  assert.equal(isProductIndexable({ qualityScore: 40, isProgrammableLogic: true, pnSyntax: 'partial', indexOverride: true }, {}), true);

  // 4. Editorial guide links resolve for core categories
  assert.ok(getContextualGuides({ categorySlug: 'fpgas', manufacturer: 'Xilinx' }).some(g => g.slug === 'how-to-choose-right-fpga'));
  assert.ok(getContextualGuides({ categorySlug: 'linear-regulators-ldo' }).some(g => g.slug === 'ldo-cross-reference-guide'));
  assert.ok(getContextualGuides({ categorySlug: 'capacitors' }).some(g => g.slug === 'understanding-mlcc-capacitors-guide'));

  // 5. Tier 1 sitemap predicate, OpenResty guard, metadata keywords & distributor exclusions
  const sitemapData = read('src/lib/sitemap-data.js');
  assert.match(sitemapData, /TIER1_SQL_PREDICATE/);
  assert.match(sitemapData, /products-fpga-/);

  const guardConf = read('ops/openresty/00-fpgacenter-guard.conf');
  assert.match(guardConf, /\^\/manufacturer\/\.\*/);
  assert.match(guardConf, /Googlebot\|Bingbot/);
  assert.match(guardConf, /\$fpga_retry_after/);
  const nginxConf = read('ops/openresty/fpgacenter.com.conf');
  assert.match(nginxConf, /Retry-After \$fpga_retry_after always/);

  const seoJs = read('src/lib/seo.js');
  assert.ok(!seoJs.includes('keywords: curatedSeo.keywords'));
  const blogPage = read('src/app/blog/[slug]/page.js');
  assert.ok(!blogPage.includes('keywords: post.seoKeywords || undefined'));

  const homeJs = read('src/app/page.js');
  assert.match(homeJs, /!isDistributorBrand\(m\.name\)/);
  assert.match(homeJs, /getStatusInfo\(part\.status, part\)/);

  const manufacturersPage = read('src/app/manufacturers/page.js');
  assert.match(manufacturersPage, /!isDistributorBrand\(m\.name\)/);
  assert.match(manufacturersPage, /mainEntity:\s*\{\s*'@type':\s*'ItemList'/);

  const fpgaHub = read('src/app/fpga-sourcing/[slug]/page.js');
  assert.match(fpgaHub, /getStatusInfo\(product\.status, product\)/);
  const roboticsHub = read('src/app/robotics-sourcing/[slug]/page.js');
  assert.match(roboticsHub, /getStatusInfo\(product\.status, product\)/);
});

test('Round 4 SEO fixes: OEM datasheet resolver, VERIFIED_SOURCES integrity, Config PROM coverage & backlink guardrail', () => {
  const read = (rel) => fs.readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8');

  // 1. Nonexistent /data/datasheets/*.pdf DB paths are ignored instead of rendering broken 404 links
  const missingLocal = resolveServerDatasheet({
    partNumber: 'STM32F103C8T6',
    datasheet: '/data/datasheets/STM32F103C8T6.pdf',
  }, null);
  assert.equal(missingLocal, null);

  // 2. Decoded FPGAs resolve to verified official family PDFs or documentation hubs
  const artixDoc = resolveServerDatasheet(
    { partNumber: 'XC7A35T-1CPG236C', datasheet: null },
    getVerifiedPartDecode({ partNumber: 'XC7A35T-1CPG236C' }),
  );
  assert.equal(artixDoc?.isPdf, true);
  assert.match(artixDoc?.url || '', /ds180_7Series_Overview\.pdf$/);

  const machxo2Doc = resolveServerDatasheet(
    { partNumber: 'LCMXO2-1200HC-4SG32C', datasheet: '/data/datasheets/MISSING.pdf' },
    getVerifiedPartDecode({ partNumber: 'LCMXO2-1200HC-4SG32C' }),
  );
  assert.equal(machxo2Doc?.isPdf, true);
  assert.match(machxo2Doc?.url || '', /document_id=38834/);

  const cycloneDoc = resolveOfficialFamilyDoc('Cyclone IV E');
  assert.equal(cycloneDoc?.kind, 'family-docs');
  assert.match(cycloneDoc?.url || '', /intel\.com\/content\/www\/us\/en\/products\/details\/fpga\/cyclone\/iv\/docs\.html/);

  const polarfireDoc = resolveOfficialFamilyDoc('PolarFire');
  assert.equal(polarfireDoc?.kind, 'family-docs');
  assert.match(polarfireDoc?.url || '', /microchip\.com/);

  // 3. VERIFIED_SOURCES contains zero retired 404/403 endpoints
  for (const pn of CORE_PRODUCT_SEO_PARTS) {
    const seo = getCoreProductSeo({ partNumber: pn, manufacturer: 'Test', status: 'active' });
    const url = seo?.source?.url || '';
    assert.ok(!/latticesemi\.com\/-\/media\/.*\.ashx/i.test(url), `Retired Lattice ashx URL on ${pn}`);
    assert.ok(!/cdrdv2-public\.intel\.com/i.test(url), `Retired Intel 403 URL on ${pn}`);
    assert.ok(!/community\.intel\.com\/cipcp26785/i.test(url), `Retired Intel community 404 URL on ${pn}`);
    assert.ok(!/spc564l54l3\.html/i.test(url), `Retired ST 404 URL on ${pn}`);
  }

  // 4. buildProgrammableLogicWhere includes Configuration PROMs for FPGAs
  const plWhere = buildProgrammableLogicWhere();
  const hasProms = plWhere.AND[0].OR.some(clause => clause?.category?.is?.name?.equals === 'Configuration PROMs for FPGAs');
  assert.equal(hasProms, true);

  // 5. Backlink campaign guardrail blocks fpgacenter.com bulk runs & gitignores runtime folder
  const campaignPy = read('ops/backlink-automation/backlink-automation/scripts/campaign.py');
  assert.match(campaignPy, /allow_fpgacenter_vetted/);
  assert.match(campaignPy, /Bulk directory campaigns are disabled for fpgacenter\.com/);
  const gitignore = read('.gitignore');
  assert.match(gitignore, /\/ops\/backlink-automation\/runtime\//);
});

test('Round 5 SEO fixes: ISR restore, .php 301/410 handling, _rsc crawl/index guard, 404 title & decoder reference matrix', () => {
  const read = (rel) => fs.readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8');

  // 1. Homepage & blog posts use 300s ISR instead of await connection() dynamic rendering
  const homePage = read('src/app/page.js');
  assert.match(homePage, /export const revalidate = 300;/);
  assert.ok(!/connection\s*\(/.test(homePage), 'src/app/page.js must not call connection()');

  const blogPage = read('src/app/blog/[slug]/page.js');
  assert.match(blogPage, /export const revalidate = 300;/);
  assert.match(blogPage, /export const dynamicParams = true;/);
  assert.match(blogPage, /export async function generateStaticParams/);
  assert.ok(!/connection\s*\(/.test(blogPage), 'src/app/blog/[slug]/page.js must not call connection()');

  // 2. robots.txt blocks _rsc query crawling and next.config.mjs adds noindex X-Robots-Tag for ?_rsc=
  const robotsRoute = read('src/app/robots.txt/route.js');
  assert.match(robotsRoute, /Disallow: \/\*\?\*_rsc=/);

  const nextConfig = read('next.config.mjs');
  assert.match(nextConfig, /key:\s*'X-Robots-Tag',\s*value:\s*'noindex, nofollow'/);
  assert.match(nextConfig, /key:\s*'_rsc'/);

  // 3. proxy.js reclaims legacy .php tutorial paths via 301 & rejects bogus probes with 410 Gone
  const proxyJs = read('src/proxy.js');
  assert.match(proxyJs, /lowerPath === '\/index\.php'/);
  assert.match(proxyJs, /LEGACY_PHP_REDIRECT_PREFIXES/);
  assert.match(proxyJs, /\/examples\/basic\/', target: '\/blog\/cpld-vs-fpga'/);
  assert.match(proxyJs, /status:\s*410/);
  assert.match(proxyJs, /\\\.php/);

  // 4. 404 page includes 404 in metadata title for GA4 visibility
  const notFoundPage = read('src/app/not-found.js');
  assert.match(notFoundPage, /title:\s*'404 — Page Not Found'/);

  // 5. Decoder page includes vendor conventions table & verified /fpga/ base-device links
  const decoderPage = read('src/app/tools/fpga-part-number-decoder/page.js');
  assert.match(decoderPage, /VENDOR_CONVENTIONS/);
  assert.match(decoderPage, /\/fpga\/\$\{link\.slug\}/);
  assert.match(decoderPage, /slug:\s*'xc7a35t'/);
  assert.match(decoderPage, /slug:\s*'10m08sc'/);

  // 6. /fpga-sourcing metadata targets obsolete/legacy FPGA queries (C4)
  const fpgaSourcingPage = read('src/app/fpga-sourcing/page.js');
  assert.match(fpgaSourcingPage, /Obsolete & Legacy FPGA Sourcing & Supplier/);
});

test('Round 6 practitioner SEO fixes: search-intent titles, WebPage/Table JSON-LD, sitemap priority, pagination noindex, Header flow, FPGA ISR & rebalanced scoring', () => {
  const read = (rel) => fs.readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8');

  // 1. Product titles use unified template (C2) and stay within 65-char budget
  const artixMeta = buildProductSeoCopy({
    partNumber: 'XC7A35T-1CPG236C',
    manufacturer: 'Xilinx',
    packageType: 'CSBGA-236',
    status: 'active',
    category: { name: 'FPGAs', slug: 'fpgas' },
  });
  assert.ok(!artixMeta.title.includes('| RFQ'), `Unexpected RFQ suffix in title: ${artixMeta.title}`);
  assert.match(artixMeta.title, /^XC7A35T-1CPG236C - Xilinx Artix-7 FPGA/);
  assert.ok(`${artixMeta.title} | FPGACenter`.length <= 65);

  const genericMeta = buildProductSeoCopy({
    partNumber: 'AM26LS31MFKB',
    manufacturer: 'Texas Instruments',
    packageType: 'CFP-16',
    status: 'obsolete',
    category: { name: 'Line Drivers', slug: 'line-drivers' },
  });
  assert.ok(!genericMeta.title.includes('| RFQ'));
  assert.ok(`${genericMeta.title} | FPGACenter`.length <= 65);

  // 2. Product JSON-LD uses valid WebPage + Table + Thing and preserves curated description
  const curatedDesc = 'MSP430FR59941IPN is an 80-pin LQFP microcontroller with 256 KB FRAM.';
  const jsonLd = generateProductJsonLd({
    partNumber: 'MSP430FR59941IPN',
    manufacturer: 'Texas Instruments',
    description: curatedDesc,
    status: 'active',
    category: { name: 'Microcontrollers (MCU)' },
    specs: JSON.stringify({ 'Operating Temperature': '-40°C ~ 85°C' }),
  });
  assert.equal(jsonLd['@type'], 'WebPage');
  assert.equal(jsonLd.mainEntity?.['@type'], 'Table');
  assert.equal(jsonLd.mainEntity?.about?.['@type'], 'Thing');
  assert.match(jsonLd.description, /256 KB FRAM/);

  // 3. No SiteNavigationElement boilerplate in layout, no templated FAQPage on manufacturer hub
  const layoutJs = read('src/app/layout.js');
  assert.ok(!layoutJs.includes('SiteNavigationElement'));
  const mfrPage = read('src/app/manufacturer/[slug]/page.js');
  assert.ok(!mfrPage.includes('FAQPage'));
  assert.match(mfrPage, /page > 1 \? \{ robots: \{ index: false, follow: true \} \}/);

  // 4. Product page nofollow on ?part= decoder link + robots.txt guard + part-specific headings
  const productPage = read('src/app/product/[manufacturer]/[partNumber]/page.js');
  assert.match(productPage, /fpga-part-number-decoder\?part=.*rel="nofollow"/);
  assert.match(productPage, /\{product\.partNumber\} Technical Specifications/);
  assert.match(productPage, /Equivalents &amp; Package Matrix/);
  const robotsRoute = read('src/app/robots.txt/route.js');
  assert.match(robotsRoute, /Disallow: \/tools\/fpga-part-number-decoder\?\*/);

  // 5. Sitemap Tier 1 shard, exclusion of thin utility/filter URLs, and 404 for retired products-*.xml shards (A4, A5)
  const sitemapData = read('src/lib/sitemap-data.js');
  assert.match(sitemapData, /WHEN COALESCE\(p\."seoClicks", 0\) > 0 THEN 0/);
  assert.match(sitemapData, /products-fpga-\$\{i\}/);
  assert.ok(!sitemapData.includes("path: '/terms'"));
  assert.ok(!sitemapData.includes('/blog?category='));
  const sitemapShardRoute = read('src/app/sitemap/[id]/route.js');
  assert.ok(!sitemapShardRoute.includes('Response.redirect'), 'Retired products-*.xml shards must return 404, not 301');

  // 6. Category pagination sets noindex, follow on page > 1 while keeping hub page 1 indexable (A7)
  const catPage = read('src/app/category/[[...slug]]/page.js');
  assert.match(catPage, /totalProducts === 0 \|\| page > 1\) metadata\.robots = \{ index: false, follow: true \}/);

  // 7. Header exposes top-level SSR links & /fpga/[slug] uses 1h ISR
  const headerJs = read('src/components/Header.js');
  assert.match(headerJs, /href="\/tools\/fpga-part-number-decoder"/);
  assert.match(headerJs, /href="\/manufacturers"/);
  assert.match(headerJs, /href="\/blog"/);
  assert.match(headerJs, /cat-more-dropdown" hidden=\{!moreOpen\}/);
  const fpgaSlugPage = read('src/app/fpga/[slug]/page.js');
  assert.match(fpgaSlugPage, /export const revalidate = 3600;/);
  assert.match(fpgaSlugPage, /export function generateStaticParams\(\)/);

  // 8. Rebalanced qualityScore rewards decoded FPGAs without pricing distortion
  const fpgaSpecs = Object.fromEntries(Array.from({ length: 10 }, (_, i) => [`Param ${i}`, `Value ${i}`]));
  const ldoSpecs = Object.fromEntries(Array.from({ length: 24 }, (_, i) => [`Param ${i}`, `Value ${i}`]));
  const fpgaScore = computeQualityScore({
    partNumber: 'XC7A35T-1CPG236C',
    manufacturer: 'Xilinx',
    packageType: '236-LFBGA',
    isProgrammableLogic: true,
    status: 'obsolete',
    minPrice: null,
    datasheet: null,
    description: 'The XC7A35T-1CPG236C is an FPGA manufactured by Xilinx.',
    specs: JSON.stringify(fpgaSpecs),
  });
  const ldoScore = computeQualityScore({
    partNumber: 'LM1117MPX-3.3/NOPB',
    manufacturer: 'Texas Instruments',
    packageType: 'SOT-223-4',
    isProgrammableLogic: false,
    status: 'active',
    minPrice: 1.25,
    datasheet: null,
    description: 'The LM1117MPX-3.3/NOPB is a Linear Regulator manufactured by Texas Instruments.',
    specs: JSON.stringify(ldoSpecs),
  });
  assert.ok(fpgaScore.score >= 65, `Expected decoded FPGA >= 65, got ${fpgaScore.score}`);
  assert.ok(fpgaScore.score > ldoScore.score, `Expected FPGA (${fpgaScore.score}) > commodity LDO (${ldoScore.score})`);
});

test('Round 6.1 residual audit fixes: /rfq SSR H1 fallback, Stratix V indexable filter & paged noindex, blog facet/page noindex, manufacturer indexable stat alignment', () => {
  const read = (rel) => fs.readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8');

  const rfqPage = read('src/app/rfq/page.js');
  assert.match(rfqPage, /<h1[^>]*>[\s\S]*Request for Quote[\s\S]*<\/h1>/);

  const stratixPage = read('src/app/series/altera-stratix-v/page.js');
  assert.match(stratixPage, /STRATIX_WHERE\s*=\s*\{[^}]*indexable:\s*true/);
  assert.match(stratixPage, /total === 0 \|\| page > 1 \? \{ robots: \{ index: false, follow: true \} \}/);
  assert.ok(!stratixPage.includes("force-dynamic"));

  const blogPage = read('src/app/blog/page.js');
  assert.match(blogPage, /categorySlug \|\| page > 1 \? \{ robots: \{ index: false, follow: true \} \}/);

  const mfrPage = read('src/app/manufacturer/[slug]/page.js');
  assert.match(mfrPage, /'manufacturer-stats-v3'/);
  assert.match(mfrPage, /numberOfItems:\s*listingTotal/);
});

test('Round 7 deep audit fixes: product TOC anchor cleanup, Stratix V <-> matrix pyramid, blog contextual linking, legal noindex & nofollow discipline', () => {
  const read = (rel) => fs.readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8');

  const productPage = read('src/app/product/[manufacturer]/[partNumber]/page.js');
  assert.ok(!productPage.includes("id: 'product-pricing'"), 'Dead #product-pricing TOC link must not exist');
  assert.match(productPage, /id: 'product-description'/);

  const fpgaSlugPage = read('src/app/fpga/[slug]/page.js');
  assert.match(fpgaSlugPage, /fpga-part-number-decoder\?part=.*rel="nofollow"/);
  assert.match(fpgaSlugPage, /\/series\/altera-stratix-v/);
  assert.match(fpgaSlugPage, /'fpga-base-device-variants-v3'/);
  assert.match(fpgaSlugPage, /indexable:\s*true/);

  const stratixPage = read('src/app/series/altera-stratix-v/page.js');
  assert.match(stratixPage, /getAllBaseDevices\(\)/);
  assert.match(stratixPage, /\/fpga\/\$\{dev\.slug\}/);

  const blogPostPage = read('src/app/blog/[slug]/page.js');
  assert.match(blogPostPage, /linkContextualResources\(/);
  assert.ok(!blogPostPage.includes('?category=${post.category.slug}` }]'), 'BreadcrumbList JSON-LD must not link noindex category facet');

  const pqa = read('src/components/ProductQuantityActions.js');
  assert.match(pqa, /href=\{rfqHref\}[\s\S]*rel="nofollow"/);
  const bomTool = read('src/app/bom/BomTool.js');
  assert.match(bomTool, /\/search\?q=.*rel="nofollow"/);
  const searchPage = read('src/app/search/page.js');
  assert.match(searchPage, /\/rfq\?part=.*rel="nofollow"/);

  const catPage = read('src/app/category/[[...slug]]/page.js');
  assert.match(catPage, /products: \{ where: \{ duplicateOfId: null, catalogState: 'active', indexable: true \} \}/);
  assert.match(read('src/app/privacy/page.js'), /robots:\s*\{\s*index:\s*false,\s*follow:\s*true\s*\}/);
  assert.match(read('src/app/terms/page.js'), /robots:\s*\{\s*index:\s*false,\s*follow:\s*true\s*\}/);
});

test('Batch 1 SEO overhaul: three-tier indexTier, allowlist, sitemap rebuild, stats consistency, image labels & unified templates', () => {
  const read = (rel) => fs.readFileSync(new URL(`../${rel}`, import.meta.url), 'utf8');

  // A1: indexTier classification rules
  assert.equal(computeIndexTier({ category: { slug: 'fpgas' }, status: 'active' }), 1);
  assert.equal(computeIndexTier({ category: { slug: 'cplds' }, status: 'obsolete' }), 1);
  assert.equal(computeIndexTier({ category: { slug: 'plds' }, status: 'active' }), 1);
  assert.equal(computeIndexTier({ category: { slug: 'fpga-config-proms' }, status: 'active' }), 1);
  assert.equal(computeIndexTier({ category: { slug: 'fpgas-with-mcu' }, status: 'active' }), 1);
  assert.equal(
    computeIndexTier({
      category: { slug: 'soc' },
      specs: JSON.stringify({ Architecture: 'MCU, FPGA' }),
      status: 'active',
    }),
    1
  );
  assert.equal(hasFpgaArchitecture(JSON.stringify({ Architecture: 'MCU, FPGA' })), true);
  assert.equal(hasFpgaArchitecture(JSON.stringify({ Architecture: 'ARM Cortex-A9' })), false);
  assert.equal(
    computeIndexTier({
      category: { slug: 'soc' },
      specs: JSON.stringify({ Architecture: 'ARM Cortex-A9' }),
      status: 'active',
    }),
    3
  );
  assert.equal(computeIndexTier({ category: { slug: 'memory' }, status: 'obsolete' }), 2);
  assert.equal(computeIndexTier({ category: { slug: 'memory' }, lifecycle: 'nrnd', status: 'active' }), 2);
  assert.equal(computeIndexTier({ category: { slug: 'memory' }, status: 'lastbuy' }), 2);
  assert.equal(computeIndexTier({ category: { slug: 'memory' }, status: 'eol' }), 2);
  assert.equal(computeIndexTier({ category: { slug: 'memory' }, status: 'active' }), 3);

  // A2 & A3: Tier indexability with allowlist
  const fpga = { category: { slug: 'fpgas' }, status: 'active', catalogState: 'active', duplicateOfId: null };
  const obsMem = { category: { slug: 'sram', parent: { slug: 'memory' } }, status: 'obsolete', catalogState: 'active', duplicateOfId: null };
  const actMem = { category: { slug: 'sram', parent: { slug: 'memory' } }, status: 'active', catalogState: 'active', duplicateOfId: null };
  assert.equal(isProductTierIndexable(fpga, new Set()), true);
  assert.equal(isProductTierIndexable(obsMem, new Set()), false);
  assert.equal(isProductTierIndexable(obsMem, new Set(['memory'])), true);
  assert.equal(isProductTierIndexable(actMem, new Set(['memory'])), false);

  // B1 & B2: Unified stat rounding and removal of hardcoded stale counts
  assert.equal(formatCount(491234), '490K+');
  assert.equal(formatCount(23624), '23K+');
  assert.equal(formatCount(275), '275');
  const aboutPage = read('src/app/about/page.js');
  assert.ok(!/717,000|717000|322|320\+/.test(aboutPage), 'About page must not contain hardcoded stale stats');
  const seoJs = read('src/lib/seo.js');
  assert.ok(!/720K|24K\+/.test(seoJs), 'seo.js SITE_DESC must not contain hardcoded stale stats');

  // B8: Generated package illustrations have explicit alt & caption
  const repAlt = generateRepresentativeImageAlt(
    { partNumber: 'XC3S500E-4FTG256I', packageType: '256-FTBGA' },
    { src: '/package-images/generated/fpga-bga-photo.jpg', label: 'BGA FPGA package' }
  );
  assert.equal(repAlt, '256-FTBGA package illustration');
  const productImageJs = read('src/components/ProductImage.js');
  assert.match(productImageJs, /Package illustration, not a photo of the actual part/);

  // C1: Homepage title, H1, meta description
  const homePage = read('src/app/page.js');
  assert.match(homePage, /Independent FPGA Distributor for Obsolete & Legacy Parts/);
  assert.match(homePage, /FPGA distributor and supplier/);
  assert.match(seoJs, /FPGACenter is an independent FPGA and CPLD distributor/);

  // C2 & C3: Product page unified title & meta description
  const spartan = buildProductSeoCopy({
    partNumber: 'XC3S500E-4FTG256I',
    manufacturer: 'Xilinx',
    packageType: '256-FTBGA',
    status: 'obsolete',
    category: { name: 'FPGAs', slug: 'fpgas' },
  });
  assert.equal(spartan.title, 'XC3S500E-4FTG256I - Xilinx Spartan-3E FPGA');
  assert.ok(`${spartan.title} | FPGACenter`.length <= 65);
  assert.match(spartan.description, /^XC3S500E-4FTG256I: Xilinx Spartan-3E FPGA/);
  assert.match(spartan.description, /Lifecycle: Obsolete\./);
  assert.match(spartan.description, /Request a quote with lot and date-code verification\./);

  // C4: /fpga-sourcing title & H1 include Obsolete and FPGA Sourcing/Supplier
  const fpgaSourcing = read('src/app/fpga-sourcing/page.js');
  assert.match(fpgaSourcing, /<h1>Obsolete &amp; Legacy FPGA Sourcing and Supplier<\/h1>/);
});
