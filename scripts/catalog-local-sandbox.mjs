import 'dotenv/config';
import { PrismaClient } from '@prisma/client';
import { mkdir, writeFile } from 'node:fs/promises';
import { config } from 'dotenv';

const args = process.argv.slice(2);
const option = (name, fallback) => args.includes(name) ? args[args.indexOf(name) + 1] : fallback;
const date = option('--date', '20261014');
if (!/^20\d{6}$/.test(date)) throw new Error('Use a YYYYMMDD sandbox date');
const sourceEnv = option('--source-env', null);
if (sourceEnv) config({ path: sourceEnv, override: true, quiet: true });
const out = option('--out', 'output/catalog-clean');

const source = new URL(process.env.DATABASE_URL);
if (!['localhost', '127.0.0.1', '[::1]'].includes(source.hostname)) {
  throw new Error('This helper only clones a local PostgreSQL server.');
}
const sourceName = source.pathname.slice(1);
const backupName = `fpgacenter_pre_catalog_${date}`;
const testName = `fpgacenter_catalog_${date}`;
const adminUrl = new URL(source); adminUrl.pathname = '/postgres';
const admin = new PrismaClient({ datasources: { db: { url: adminUrl.toString() } } });
const ident = (name) => `"${name.replaceAll('"', '""')}"`;
try {
  for (const [name, template] of [[backupName, sourceName], [testName, backupName]]) {
    const existing = await admin.$queryRawUnsafe('SELECT datname FROM pg_database WHERE datname = $1', name);
    if (existing.length) throw new Error(`Database ${name} already exists; refusing to overwrite it.`);
    await admin.$executeRawUnsafe(`CREATE DATABASE ${ident(name)} TEMPLATE ${ident(template)} STRATEGY FILE_COPY`);
    console.log(`Created ${name}`);
  }
  const testUrl = new URL(source); testUrl.pathname = `/${testName}`;
  await mkdir(out, { recursive: true });
  // This ignored file stays local and is not printed or added to Git.
  await writeFile(`${out}/sandbox.env`, `DATABASE_URL=${testUrl.toString()}\n`, { mode: 0o600 });
  await writeFile(`${out}/backup.json`, JSON.stringify({ source: sourceName, backup: backupName, sandbox: testName, createdAt: new Date().toISOString() }, null, 2));
  const test = new PrismaClient({ datasources: { db: { url: testUrl.toString() } } });
  const backupUrl = new URL(source); backupUrl.pathname = `/${backupName}`;
  const backup = new PrismaClient({ datasources: { db: { url: backupUrl.toString() } } });
  try {
    const [restored, preserved] = await Promise.all([test.product.count(), backup.product.count()]);
    if (restored !== preserved) throw new Error('Backup restore count mismatch');
    console.log(JSON.stringify({ backupVerified: true, restoredProducts: restored }));
  } finally { await test.$disconnect(); await backup.$disconnect(); }
} finally { await admin.$disconnect(); }
