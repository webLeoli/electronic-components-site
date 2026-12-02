import { config } from 'dotenv';
import fs from 'node:fs/promises';
import path from 'node:path';

const DEFAULT_ENV_FILE = 'output/catalog-clean/20261018/sandbox.env';
const REDIRECTS_JSON_PATH = path.resolve('src/data/catalog-redirects.json');

function loadEnv() {
  const idx = process.argv.indexOf('--env');
  const envFile = idx >= 0 && process.argv[idx + 1] ? process.argv[idx + 1] : DEFAULT_ENV_FILE;
  config({ path: envFile, override: true, quiet: true });
}

function decodeHtmlEntities(text) {
  if (!text) return text;
  return String(text)
    .replace(/&amp;/gi, '&')
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"')
    .replace(/&#0*39;|&apos;/gi, "'")
    .replace(/&nbsp;/gi, ' ');
}

function buildCategorySeoTitle(name) {
  const withRfq = `${name} Sourcing & RFQ`;
  if (withRfq.length <= 49) return withRfq;
  const withSourcing = `${name} Sourcing`;
  if (withSourcing.length <= 49) return withSourcing;
  return name.slice(0, 49).replace(/\s+\S*$/, '') || name;
}

function buildCategorySeoDesc(name, count, topOems) {
  const formattedCount = count.toLocaleString('en-US');
  const cleanOems = topOems.filter(Boolean).slice(0, 3);
  const oemClause = cleanOems.length >= 2
    ? ` from ${cleanOems.slice(0, 2).join(', ')} & other OEMs`
    : cleanOems.length === 1
      ? ` from ${cleanOems[0]} & additional OEMs`
      : '';

  const longCandidate = `Source ${formattedCount} ${name} part numbers${oemClause} at FPGACenter. RFQ pricing, lot & date-code verification, IDEA-STD-1010-aligned inspection.`;
  if (longCandidate.length <= 160) return longCandidate;

  const midCandidate = `Source ${formattedCount} ${name} components${oemClause} at FPGACenter. RFQ pricing & lot traceability.`;
  if (midCandidate.length <= 160) return midCandidate;

  const shortCandidate = `Source ${formattedCount} ${name} components at FPGACenter. RFQ pricing, lot & date-code verification, and IDEA-STD-1010-aligned inspection.`;
  if (shortCandidate.length <= 160) return shortCandidate;

  return `Source ${formattedCount} ${name} components at FPGACenter. RFQ pricing & lot verification.`;
}

const CURATED_STOCK_NOTES = {
  'cypress-semiconductor': 'Legacy Cypress parts including PSoC, CY7C SRAM, and CYW wireless modules quoted via RFQ. FPGACenter specializes in sourcing discontinued Cypress components with lot traceability.',
  diodes: 'Quote request sourcing across Diodes Inc. MOSFETs, Schottky diodes, and logic ICs with lot and date-code verification.',
  infineon: 'Infineon and legacy Cypress/IR parts sourced on request. Submit an RFQ for power devices and AURIX MCUs with lot traceability.',
  intel: 'Intel FPGA and CPLD sourcing specialist. Quote Cyclone, MAX, Arria, and Stratix devices — including legacy Altera and EOL packages — with date-code verification.',
  microchip: 'Sourcing across the Microchip product portfolio, including legacy PIC16/PIC18 and Microsemi FPGA/CPLD lines, via RFQ with lead-time confirmation.',
  'micron-technology': 'Micron memory sourcing via RFQ, including hard-to-find DDR3/DDR4, legacy NOR flash, and automotive-grade devices with lot review.',
  murata: 'Murata passive components sourced via RFQ, including allocated MLCCs, inductors, and filters for industrial and automotive builds.',
  'nxp-semiconductors': 'NXP Semiconductors RFQ sourcing across i.MX, LPC, and Kinetis lines, including hard-to-find and automotive-grade parts with traceability checks.',
  onsemi: 'Onsemi RFQ sourcing including legacy Fairchild Semiconductor devices, SiC modules, and automotive image sensors with lot and date-code review.',
  renesas: 'Renesas, legacy IDT, and Intersil components quoted on request with lot, date-code, and IDEA-STD-1010-aligned inspection support.',
  'rochester-electronics': 'End-of-life semiconductor catalog listings supplied under Rochester Electronics distribution, quoted on request with lot verification.',
  'rohm-semiconductor': 'ROHM SiC power devices and analog ICs quoted via RFQ with lot traceability and independent inspection options.',
  samsung: 'Samsung DRAM, LPDDR, NAND, and eMMC memory components sourced on request with date-code and lot verification.',
  'silicon-labs': 'Silicon Labs wireless and MCU sourcing via RFQ, including EFR32 Wireless Gecko and legacy C8051F series.',
  skyworks: 'Skyworks RF power amplifiers and front-end modules quoted on request with lot and date-code verification.',
  stmicroelectronics: 'STM32 microcontrollers and ST power devices sourced via RFQ, including legacy and extended-lead-time part numbers with lot verification.',
  tdk: 'TDK and EPCOS passive components quoted via RFQ, covering MLCCs, inductors, ferrites, and sensors.',
  'texas-instruments': 'Broad Texas Instruments RFQ sourcing covering both current and obsolete TI analog and embedded parts with lot and date-code review.',
  vishay: 'Vishay passive and discrete sourcing via RFQ, including precision resistors, Siliconix MOSFETs, and IR diodes.',
  'winbond-electronics': 'Winbond flash and DRAM sourcing via RFQ, covering W25Q SPI NOR flash and W9825G SDRAM series.',
  yageo: 'YAGEO and KEMET passive components quoted via RFQ, including chip resistors and MLCCs for volume or shortage builds.',
};

async function main() {
  loadEnv();
  const { default: prisma } = await import('../src/lib/db.js');
  const { isDistributorBrand, canonicalManufacturer, manufacturerSlug } = await import('../src/lib/manufacturer-canonical.js');
  const buildProductPath = (partNumber, manufacturer) => {
    const mfrSlug = manufacturerSlug(canonicalManufacturer(manufacturer) || 'unknown');
    return `/product/${mfrSlug}/${encodeURIComponent(partNumber)}`;
  };

  const summary = {
    decodedPartNumbers: 0,
    decodedDescriptions: 0,
    redirectsAdded: [],
    coreRowFixed: false,
    categoriesUpdated: 0,
    removedTestBrand: 0,
    clearedBoilerplateMfrs: 0,
    updatedCuratedMfrs: 0,
    gscEvidenceRowsUpdated: 0,
    gscProtectedRestored: 0,
    partialSyntaxDemoted: 0,
    curatedLifecycleSynced: 0,
    blogFpgasPromoted: 0,
    blogPostsRelatedUpdated: [],
  };

  // 1. Decode literal HTML entities in Product.partNumber & add 301 redirects
  const entityPnRows = await prisma.$queryRawUnsafe(`
    SELECT id, "partNumber", manufacturer, description
    FROM "Product"
    WHERE "duplicateOfId" IS NULL AND "catalogState" = 'active'
      AND "partNumber" ~ '&[a-zA-Z0-9#]+;'
  `);
  const redirectsJson = JSON.parse(await fs.readFile(REDIRECTS_JSON_PATH, 'utf8'));
  let redirectsChanged = false;

  for (const row of entityPnRows) {
    const cleanPn = decodeHtmlEntities(row.partNumber);
    const cleanDesc = decodeHtmlEntities(row.description);
    if (cleanPn === row.partNumber) continue;

    const existing = await prisma.product.findUnique({
      where: { manufacturer_partNumber: { manufacturer: row.manufacturer, partNumber: cleanPn } },
      select: { id: true },
    });
    if (existing && existing.id !== row.id) continue;

    const oldPath = buildProductPath(row.partNumber, row.manufacturer);
    const newPath = buildProductPath(cleanPn, row.manufacturer);
    await prisma.product.update({
      where: { id: row.id },
      data: { partNumber: cleanPn, description: cleanDesc, contentUpdatedAt: new Date() },
    });
    summary.decodedPartNumbers++;

    if (oldPath !== newPath) {
      await prisma.catalogRedirect.upsert({
        where: { oldPath },
        update: { newPath, code: 301, source: 'entity-decode' },
        create: { oldPath, newPath, code: 301, source: 'entity-decode' },
      });
      if (redirectsJson[oldPath] !== newPath) {
        redirectsJson[oldPath] = newPath;
        redirectsChanged = true;
      }
      summary.redirectsAdded.push({ oldPath, newPath });
    }
  }

  if (redirectsChanged) {
    const sorted = Object.fromEntries(Object.entries(redirectsJson).sort(([a], [b]) => a.localeCompare(b)));
    await fs.writeFile(REDIRECTS_JSON_PATH, `${JSON.stringify(sorted, null, 2)}\n`, 'utf8');
  }

  // 2. Decode remaining HTML entities in active Product.description values
  const entityDescRows = await prisma.$queryRawUnsafe(`
    SELECT id, description
    FROM "Product"
    WHERE "duplicateOfId" IS NULL AND "catalogState" = 'active'
      AND description ~ '&(?:amp|lt|gt|quot|apos|nbsp|#\\d+|#x[0-9a-fA-F]+);'
  `);
  for (const row of entityDescRows) {
    const cleanDesc = decodeHtmlEntities(row.description);
    if (cleanDesc !== row.description) {
      await prisma.product.update({
        where: { id: row.id },
        data: { description: cleanDesc },
      });
      summary.decodedDescriptions++;
    }
  }

  // 3. Make curated core product 9ZXL1951ANHGI8 indexable with verified VFQFPN-32 package
  const core9z = await prisma.product.findFirst({
    where: { partNumber: '9ZXL1951ANHGI8', manufacturer: 'Renesas', catalogState: 'active', duplicateOfId: null },
    select: { id: true, indexable: true, indexOverride: true, packageType: true, mountType: true },
  });
  if (core9z && (!core9z.indexable || core9z.indexOverride !== true || !core9z.packageType)) {
    await prisma.product.update({
      where: { id: core9z.id },
      data: {
        indexable: true,
        indexOverride: true,
        packageType: core9z.packageType || 'VFQFPN-32',
        mountType: core9z.mountType || 'SMD',
      },
    });
    summary.coreRowFixed = true;
  }

  // 4. Rewrite Category.seoTitle and Category.seoDesc from real deduplicated counts and non-distributor OEMs
  const categories = await prisma.category.findMany({ select: { id: true, name: true, slug: true, parentId: true, seoTitle: true, seoDesc: true } });
  const childrenByParent = new Map();
  for (const c of categories) {
    if (c.parentId) {
      if (!childrenByParent.has(c.parentId)) childrenByParent.set(c.parentId, []);
      childrenByParent.get(c.parentId).push(c.id);
    }
  }
  const getDescendantIds = (id) => {
    const out = [id];
    for (const childId of childrenByParent.get(id) || []) {
      out.push(...getDescendantIds(childId));
    }
    return out;
  };

  const catMfrCounts = await prisma.$queryRawUnsafe(`
    SELECT "categoryId", manufacturer, COUNT(*)::int AS cnt
    FROM "Product"
    WHERE "duplicateOfId" IS NULL AND "catalogState" = 'active' AND "categoryId" IS NOT NULL
    GROUP BY "categoryId", manufacturer
  `);
  const directCountByCat = new Map();
  const oemsByCat = new Map();
  for (const row of catMfrCounts) {
    directCountByCat.set(row.categoryId, (directCountByCat.get(row.categoryId) || 0) + row.cnt);
    const canon = canonicalManufacturer(row.manufacturer);
    if (!canon || isDistributorBrand(canon)) continue;
    if (!oemsByCat.has(row.categoryId)) oemsByCat.set(row.categoryId, new Map());
    const map = oemsByCat.get(row.categoryId);
    map.set(canon, (map.get(canon) || 0) + row.cnt);
  }

  for (const c of categories) {
    const branchIds = getDescendantIds(c.id);
    let totalCount = 0;
    const mergedOems = new Map();
    for (const cid of branchIds) {
      totalCount += directCountByCat.get(cid) || 0;
      const oemMap = oemsByCat.get(cid);
      if (oemMap) {
        for (const [brand, cnt] of oemMap.entries()) {
          mergedOems.set(brand, (mergedOems.get(brand) || 0) + cnt);
        }
      }
    }
    if (totalCount === 0) continue;
    const topOems = [...mergedOems.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 3)
      .map(([brand]) => brand);
    const nextDesc = buildCategorySeoDesc(c.name, totalCount, topOems);
    const shouldCleanTitle = !c.seoTitle
      || /^buy\b|in[- ]stock|\bstocks\b|\bparts\b|\bSourcing$|rochester|flip electronics|waldom|micross/i.test(c.seoTitle)
      || c.seoTitle.length > 49;
    const nextTitle = shouldCleanTitle ? buildCategorySeoTitle(c.name) : c.seoTitle;
    if (nextDesc !== c.seoDesc || nextTitle !== c.seoTitle) {
      await prisma.category.update({ where: { id: c.id }, data: { seoTitle: nextTitle, seoDesc: nextDesc } });
      summary.categoriesUpdated++;
    }
  }

  // 5. Clean Manufacturer table: remove QA fixture, clear 304 boilerplate descriptions, sanitize curated stockNotes
  const deletedQa = await prisma.manufacturer.deleteMany({ where: { slug: 'qa-test-brand' } });
  summary.removedTestBrand = deletedQa.count;

  const clearedBoilerplate = await prisma.manufacturer.updateMany({
    where: {
      OR: [
        { description: { contains: 'is a semiconductor manufacturer producing', mode: 'insensitive' } },
        { stockNote: { contains: 'FPGACenter carries', mode: 'insensitive' } },
      ],
    },
    data: { description: null, stockNote: null },
  });
  summary.clearedBoilerplateMfrs = clearedBoilerplate.count;

  for (const [slug, note] of Object.entries(CURATED_STOCK_NOTES)) {
    const res = await prisma.manufacturer.updateMany({
      where: { slug },
      data: { stockNote: note },
    });
    summary.updatedCuratedMfrs += res.count;
  }

  // 6. Backfill GSC click/impression evidence & restore indexable=true on proven URLs
  const evidencePath = path.resolve('output/gsc/product-evidence.json');
  try {
    const rawEvidence = JSON.parse(await fs.readFile(evidencePath, 'utf8'));
    if (Array.isArray(rawEvidence) && rawEvidence.length > 0) {
      const { Prisma } = await import('@prisma/client');
      const now = new Date();
      for (let i = 0; i < rawEvidence.length; i += 1000) {
        const chunk = rawEvidence.slice(i, i + 1000).filter(r => r?.partNumber);
        if (chunk.length === 0) continue;
        const values = chunk.map(row => Prisma.sql`(${String(row.partNumber)}, ${Number(row.clicks) || 0}, ${Number(row.impressions) || 0})`);
        summary.gscEvidenceRowsUpdated += await prisma.$executeRaw(Prisma.sql`
          UPDATE "Product" p
             SET "seoClicks" = GREATEST(COALESCE(p."seoClicks", 0), v.clicks),
                 "seoImpressions" = GREATEST(COALESCE(p."seoImpressions", 0), v.impressions),
                 "seoLastSeenAt" = ${now}
            FROM (VALUES ${Prisma.join(values)}) AS v("partNumber", clicks, impressions)
           WHERE p."partNumber" = v."partNumber"
             AND (
               COALESCE(p."seoClicks", 0) < v.clicks
               OR COALESCE(p."seoImpressions", 0) < v.impressions
               OR p."seoLastSeenAt" IS NULL
             )
        `);
      }
      summary.gscProtectedRestored = await prisma.$executeRawUnsafe(`
        UPDATE "Product"
           SET "indexable" = true
         WHERE "catalogState" = 'active'
           AND "duplicateOfId" IS NULL
           AND COALESCE("pnSyntax", 'valid') NOT IN ('invalid', 'partial')
           AND "indexOverride" IS DISTINCT FROM false
           AND ("seoClicks" > 0 OR "seoImpressions" >= 5)
           AND "indexable" = false
      `);
    }
  } catch (err) {
    if (err?.code !== 'ENOENT') throw err;
  }

  // 7. Demote invalid/partial partNumber syntax rows (zero specs shown) from indexable
  summary.partialSyntaxDemoted = await prisma.$executeRawUnsafe(`
    UPDATE "Product"
       SET "indexable" = false
     WHERE "pnSyntax" IN ('invalid', 'partial')
       AND "indexOverride" IS DISTINCT FROM true
       AND "indexable" = true
  `);

  // 8. Align verified OEM lifecycle status on contradictory CORE_PRODUCT_SEO_PARTS
  const lifecycleUpdates = [
    ['MP2359DJ-LF-Z', 'nrnd'],
    ['S-1132B50-M5T1U', 'nrnd'],
    ['SAMRH71F20E-7GB-SR', 'nrnd'],
    ['MC74F253D', 'obsolete'],
    ['NCP13992ALDR2G', 'eol'],
  ];
  for (const [partNumber, nextStatus] of lifecycleUpdates) {
    const res = await prisma.product.updateMany({
      where: { partNumber, catalogState: 'active', duplicateOfId: null, status: 'active' },
      data: { status: nextStatus, contentUpdatedAt: new Date() },
    });
    summary.curatedLifecycleSynced += res.count;
  }

  // 9. Ensure published BlogPost.relatedProducts resolve to indexable OEM parts
  const blogFpgas = ['A3P250-2QNG132', 'XC2V1500-4FFG896C', 'XC2VP7-6FF672I'];
  for (const pn of blogFpgas) {
    const row = await prisma.product.findFirst({
      where: { partNumber: pn, catalogState: 'active', duplicateOfId: null },
      select: { id: true, manufacturer: true, indexable: true },
    });
    if (row && !isDistributorBrand(row.manufacturer) && !row.indexable) {
      await prisma.product.update({
        where: { id: row.id },
        data: { indexable: true, indexOverride: true },
      });
      summary.blogFpgasPromoted++;
    }
  }

  const publishedPosts = await prisma.blogPost.findMany({
    where: { status: 'published' },
    select: { id: true, slug: true, relatedProducts: true },
  });
  for (const post of publishedPosts) {
    const tokens = (post.relatedProducts || '').split(',').map(s => s.trim()).filter(Boolean);
    if (tokens.length === 0) continue;
    const rows = await prisma.product.findMany({
      where: { partNumber: { in: tokens }, catalogState: 'active', duplicateOfId: null, indexable: true },
      select: { partNumber: true, manufacturer: true },
    });
    const validOemSet = new Set(rows.filter(r => !isDistributorBrand(r.manufacturer)).map(r => r.partNumber));
    if (tokens.every(t => validOemSet.has(t))) continue;

    const updatedTokens = [];
    const seen = new Set();
    for (const token of tokens) {
      if (validOemSet.has(token)) {
        if (!seen.has(token)) {
          seen.add(token);
          updatedTokens.push(token);
        }
        continue;
      }
      // Replace non-indexable or reseller-only part with an indexable OEM sibling in the same family
      let replacement = null;
      for (const prefixLen of [5, 4, 3]) {
        if (token.length < prefixLen) continue;
        const prefix = token.slice(0, prefixLen);
        const candidates = await prisma.product.findMany({
          where: {
            partNumber: { startsWith: prefix },
            catalogState: 'active',
            duplicateOfId: null,
            indexable: true,
          },
          select: { partNumber: true, manufacturer: true },
          orderBy: [{ qualityScore: 'desc' }, { partNumber: 'asc' }],
          take: 25,
        });
        const found = candidates.find(c => !isDistributorBrand(c.manufacturer) && !seen.has(c.partNumber));
        if (found) {
          replacement = found.partNumber;
          break;
        }
      }
      if (replacement) {
        seen.add(replacement);
        updatedTokens.push(replacement);
      }
    }
    const nextCsv = updatedTokens.join(',');
    if (nextCsv && nextCsv !== (post.relatedProducts || '')) {
      await prisma.blogPost.update({ where: { id: post.id }, data: { relatedProducts: nextCsv } });
      summary.blogPostsRelatedUpdated.push({ slug: post.slug, from: post.relatedProducts, to: nextCsv });
    }
  }

  // Sanity check that no Manufacturer or Category holds distributor-as-OEM or "in stock" claims
  const residualMfrs = await prisma.manufacturer.findMany({
    where: {
      OR: [
        { description: { contains: 'FPGACenter stocks', mode: 'insensitive' } },
        { description: { contains: '100% original', mode: 'insensitive' } },
        { stockNote: { contains: 'in stock', mode: 'insensitive' } },
        { stockNote: { contains: 'FPGACenter stocks', mode: 'insensitive' } },
        { stockNote: { contains: 'maintains deep stock', mode: 'insensitive' } },
        { stockNote: { contains: 'certified authenticity', mode: 'insensitive' } },
      ],
    },
    select: { slug: true, description: true, stockNote: true },
  });

  console.log(JSON.stringify({ ...summary, residualMfrs }, null, 2));
  await prisma.$disconnect();
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
