import 'dotenv/config';
import fs from 'node:fs';
import path from 'node:path';
import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();
const evidencePath = path.resolve('output/gsc/product-evidence.json');
const outputPath = path.resolve('output/seo/core-product-candidates.json');
const evidence = JSON.parse(fs.readFileSync(evidencePath, 'utf8'));
const byPart = new Map(evidence.map(row => [row.partNumber, row]));

function opportunity(product, gsc) {
  const completeness = [product.description, product.datasheet, product.packageType,
    product.specs, product.imageUrl].filter(Boolean).length;
  return (gsc.clicks * 120)
    + (Math.min(gsc.impressions, 100) * 5)
    + (product.isProgrammableLogic ? 80 : 0)
    + (product.stock > 0 ? 20 : 0)
    + (product.qualityScore * 0.5)
    + ((5 - completeness) * 8);
}

try {
  const parts = evidence
    .filter(row => row.clicks > 0 || row.impressions >= 5)
    .map(row => row.partNumber);
  const products = await prisma.product.findMany({
    where: {
      partNumber: { in: parts },
      duplicateOfId: null,
      indexable: true,
    },
    select: {
      id: true, partNumber: true, manufacturer: true, description: true,
      datasheet: true, packageType: true, mountType: true, status: true,
      stock: true, minPrice: true, leadTime: true, specs: true, imageUrl: true,
      qualityScore: true, isProgrammableLogic: true,
      category: { select: { name: true, slug: true } },
    },
  });
  const ranked = products.map(product => {
    const gsc = byPart.get(product.partNumber) || { clicks: 0, impressions: 0 };
    const gaps = [];
    if (!product.datasheet) gaps.push('datasheet');
    if (!product.specs) gaps.push('specs');
    if (!product.description || product.description.length < 180) gaps.push('description');
    if (!product.packageType) gaps.push('package');
    if (!product.imageUrl) gaps.push('image');
    return {
      ...product,
      gsc,
      opportunityScore: Math.round(opportunity(product, gsc) * 10) / 10,
      gaps,
    };
  }).sort((a, b) => b.opportunityScore - a.opportunityScore
    || b.gsc.impressions - a.gsc.impressions);

  const core = ranked.filter(row => row.isProgrammableLogic);
  const proven = ranked.filter(row => row.gsc.clicks > 0);
  const opportunityRows = ranked.filter(row => row.gsc.clicks === 0 && row.gsc.impressions >= 10);
  const selected = [];
  const add = rows => {
    for (const row of rows) {
      if (selected.length >= 20) break;
      if (!selected.some(item => item.id === row.id)) selected.push(row);
    }
  };
  add(core.slice(0, 10));
  add(proven.slice(0, 15));
  add(opportunityRows);
  add(ranked);

  const report = {
    generatedAt: new Date().toISOString(),
    basis: 'GSC clicks/impressions, programmable-logic relevance, stock, quality and content gaps',
    eligibleEvidenceProducts: ranked.length,
    candidate50: ranked.slice(0, 50),
    firstBatch20: selected,
  };
  fs.mkdirSync(path.dirname(outputPath), { recursive: true });
  fs.writeFileSync(outputPath, JSON.stringify(report, null, 2));
  console.log(JSON.stringify({
    output: outputPath,
    eligible: ranked.length,
    candidates: report.candidate50.length,
    firstBatch: selected.map(row => ({
      partNumber: row.partNumber,
      manufacturer: row.manufacturer,
      clicks: row.gsc.clicks,
      impressions: row.gsc.impressions,
      programmableLogic: row.isProgrammableLogic,
      qualityScore: row.qualityScore,
      gaps: row.gaps,
    })),
  }, null, 2));
} finally {
  await prisma.$disconnect();
}
