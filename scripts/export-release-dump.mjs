import { config } from 'dotenv';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdir, readFile, stat } from 'node:fs/promises';
import path from 'node:path';

const DEFAULT_PREVIEW_META = 'output/catalog-clean/preview.json';
const DEFAULT_ENV_FILE = 'output/catalog-clean/20261018/sandbox.env';
const DEFAULT_OUT_PATH = 'output/fpgacenter_catalog_release.dump';
const DEFAULT_WINDOWS_PG_DUMP = 'D:/sql-data/bin/pg_dump.exe';

function getArgValue(flag) {
  const idx = process.argv.indexOf(flag);
  if (idx < 0 || idx + 1 >= process.argv.length) return null;
  return process.argv[idx + 1];
}

async function resolveEnvPath() {
  const explicit = getArgValue('--env');
  if (explicit) return explicit;

  try {
    const raw = await readFile(DEFAULT_PREVIEW_META, 'utf8');
    const parsed = JSON.parse(raw);
    if (parsed?.envFile) return parsed.envFile;
  } catch (err) {
    if (err.code !== 'ENOENT') throw err;
  }
  return DEFAULT_ENV_FILE;
}

function resolvePgDumpBinary() {
  if (process.env.PG_DUMP_BIN) return process.env.PG_DUMP_BIN;
  if (existsSync(DEFAULT_WINDOWS_PG_DUMP)) return DEFAULT_WINDOWS_PG_DUMP;
  return 'pg_dump';
}

async function main() {
  const envFile = await resolveEnvPath();
  const envResult = config({ path: envFile, override: true, quiet: true });
  if (envResult.error) throw envResult.error;

  const rawUrl = process.env.DATABASE_URL;
  if (!rawUrl) {
    throw new Error(`DATABASE_URL is missing in ${envFile}`);
  }

  const dbUrl = new URL(rawUrl);
  const hostname = dbUrl.hostname;
  const port = dbUrl.port || '5432';
  const username = decodeURIComponent(dbUrl.username || '');
  const password = decodeURIComponent(dbUrl.password || '');
  const dbName = dbUrl.pathname.replace(/^\/+/, '');

  if (!['localhost', '127.0.0.1', '[::1]'].includes(hostname) || !dbName.startsWith('fpgacenter_catalog_')) {
    throw new Error('Release export requires a verified local fpgacenter_catalog_* sandbox database.');
  }

  const outPath = getArgValue('--out') || DEFAULT_OUT_PATH;
  await mkdir(path.dirname(outPath), { recursive: true });

  const pgDumpBin = resolvePgDumpBinary();
  const args = [
    '-h', hostname,
    '-p', port,
    '-U', username,
    '-d', dbName,
    '--format=custom',
    '--compress=9',
    '--exclude-table-data="CatalogStaging"',
    '--exclude-table-data="RfqSubmission"',
    '--exclude-table-data="ContactSubmission"',
    '--exclude-table-data="AdminUser"',
    '--exclude-table-data="BlogPost"',
    '--exclude-table-data="BlogCategory"',
    '--exclude-table-data="AdminSetting"',
    '-f', outPath,
  ];

  await new Promise((resolve, reject) => {
    const child = spawn(pgDumpBin, args, {
      env: { ...process.env, PGPASSWORD: password },
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    });

    let stderr = '';
    child.stderr.on('data', chunk => {
      stderr += chunk.toString();
    });

    child.on('error', reject);
    child.on('exit', code => {
      if (code === 0) {
        resolve();
      } else {
        reject(new Error(`pg_dump exited with code ${code}: ${stderr.trim()}`));
      }
    });
  });

  const info = await stat(outPath);
  const sizeMB = Number((info.size / (1024 * 1024)).toFixed(2));
  console.log(JSON.stringify({
    ok: true,
    database: dbName,
    output: outPath,
    sizeBytes: info.size,
    sizeMB,
  }));
}

main().catch(err => {
  console.error(err.message || err);
  process.exit(1);
});
