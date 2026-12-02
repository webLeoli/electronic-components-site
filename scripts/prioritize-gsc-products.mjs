import 'dotenv/config';
import fs from 'node:fs';
import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();
const input = process.argv[2];
const limit = Number(process.argv.find(arg => arg.startsWith('--limit='))?.split('=')[1] || 100);
if (!input) throw new Error('Usage: node scripts/prioritize-gsc-products.mjs urls.json [--limit=100]');

const records = JSON.parse(fs.readFileSync(input, 'utf8'));
const urls = records.map(record => typeof record === 'string' ? record : record.url);
const partByUrl = new Map(urls.map(url => {
  const parts = new URL(url).pathname.split('/').filter(Boolean);
  return [url, decodeURIComponent(parts.slice(2).join('/'))];
}));
const urlByPart = new Map([...partByUrl].map(([url, part]) => [part, url]));
const partNumbers = [...new Set(partByUrl.values())];
const rows = [];
for (let offset = 0; offset < partNumbers.length; offset += 500) {
  rows.push(...await prisma.product.findMany({
    where: { partNumber: { in: partNumbers.slice(offset, offset + 500) } },
    select: {
      id: true, partNumber: true, manufacturer: true, qualityScore: true,
      indexable: true, sitemapEligible: true, isProgrammableLogic: true,
      duplicateOfId: true, stock: true, minPrice: true, datasheet: true,
      imageUrl: true, seoClicks: true, seoImpressions: true, status: true,
      packageType: true, specs: true,
      category: { select: { name: true, slug: true } },
    },
  }));
}

const distributor = /Rochester|Prolabs|Flip Electronics|Velocity/i;
function filledSpecs(raw) {
  try {
    const specs = typeof raw === 'string' ? JSON.parse(raw) : raw || {};
    return Object.values(specs).filter(value => value && !['-', 'N/A', 'TBD', '?'].includes(String(value).trim())).length;
  } catch { return 0; }
}
function score(row) {
  const filled = filledSpecs(row.specs);
  return (row.isProgrammableLogic ? 1000 : 0)
    + Math.min(100, Number(row.qualityScore) || 0)
    + Math.min(60, filled * 3)
    + (row.datasheet ? 40 : 0)
    + (row.imageUrl ? 20 : 0)
    + (row.stock > 0 ? Math.min(30, Math.round(Math.log10(row.stock + 1) * 8)) : 0)
    + (row.seoClicks > 0 ? 100 : 0)
    + (row.seoImpressions >= 5 ? 50 : 0)
    - (distributor.test(row.manufacturer) ? 500 : 0)
    - (row.duplicateOfId ? 1000 : 0);
}

const ranked = rows.map(row => ({
  url: urlByPart.get(row.partNumber),
  ...row,
  specs: undefined,
  filledSpecs: filledSpecs(row.specs),
  priorityScore: score(row),
})).sort((a, b) => b.priorityScore - a.priorityScore || b.qualityScore - a.qualityScore);

console.log(JSON.stringify({
  inputUrls: urls.length,
  matchedProducts: rows.length,
  unmatchedUrls: urls.length - rows.length,
  programmableLogic: ranked.filter(row => row.isProgrammableLogic).length,
  duplicates: ranked.filter(row => row.duplicateOfId).length,
  distributorRows: ranked.filter(row => distributor.test(row.manufacturer)).length,
  selected: ranked.filter(row => !row.duplicateOfId && !distributor.test(row.manufacturer)).slice(0, limit),
}, (_, value) => typeof value === 'bigint' ? value.toString() : value, 2));

await prisma.$disconnect();
