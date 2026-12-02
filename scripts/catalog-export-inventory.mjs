import 'dotenv/config';
import { catalogDb } from './catalog-db.mjs';
import { createWriteStream } from 'node:fs';
import { mkdir, writeFile, rename } from 'node:fs/promises';
import { once } from 'node:events';
import { resolve } from 'node:path';
import { canonicalManufacturer, manufacturerSlug } from '../src/lib/manufacturer-canonical.js';

const args = process.argv.slice(2);
const out = resolve(args.includes('--out') ? args[args.indexOf('--out') + 1] : args[0] && !args[0].startsWith('--') ? args[0] : 'output/catalog-clean');
await mkdir(out, { recursive: true });
const prisma = catalogDb();
try {
  const manufacturers = await prisma.manufacturer.findMany();
  const categories = await prisma.category.findMany();
  await writeFile(`${out}/manufacturers.json`, JSON.stringify(manufacturers, null, 2));
  await writeFile(`${out}/categories.json`, JSON.stringify(categories, null, 2));
  const stream = createWriteStream(`${out}/inventory.jsonl.tmp`);
  const urls = new Set();
  let count = 0;
  // One sequential scan avoids hundreds of random heap walks on a large,
  // previously updated catalogue. The plan is URL-keyed, not order-dependent.
  await prisma.$transaction(async tx => {
    await tx.$executeRawUnsafe('DECLARE inventory_cursor NO SCROLL CURSOR FOR SELECT id, "partNumber", manufacturer, "categoryId", status, "duplicateOfId", indexable FROM "Product"');
    while (true) {
      const rows = await tx.$queryRawUnsafe('FETCH FORWARD 5000 FROM inventory_cursor');
      if (!rows.length) break;
      for (const row of rows) {
        const slug = manufacturerSlug(canonicalManufacturer(row.manufacturer));
        const url = `https://fpgacenter.com/product/${slug}/${encodeURIComponent(row.partNumber)}`;
        urls.add(url);
        if (!stream.write(`${JSON.stringify({ ...row, url })}\n`)) await once(stream, 'drain');
      }
      count += rows.length;
    }
  }, { timeout: 600000 });
  const [catalogTable] = await prisma.$queryRawUnsafe(`SELECT to_regclass('"CatalogProductUrl"')::text AS name`);
  if (catalogTable.name) {
    const aliases = await prisma.$queryRawUnsafe(`SELECT u.url, p.id, p."partNumber", p.manufacturer, p."categoryId", p.status, p."duplicateOfId", p.indexable
      FROM "CatalogProductUrl" u JOIN "Product" p ON p.id = u."productId"`);
    for (const row of aliases) {
      if (urls.has(row.url)) continue;
      urls.add(row.url);
      if (!stream.write(`${JSON.stringify(row)}\n`)) await once(stream, 'drain');
    }
  }
  stream.end(); await once(stream, 'finish');
  await rename(`${out}/inventory.jsonl.tmp`, `${out}/inventory.jsonl`);
  console.log(JSON.stringify({ count, out }));
} finally { await prisma.$disconnect(); }
