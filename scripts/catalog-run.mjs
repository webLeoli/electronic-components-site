import 'dotenv/config';
import { config } from 'dotenv';
import { spawn } from 'node:child_process';
import { readFile } from 'node:fs/promises';

const envIndex = process.argv.indexOf('--env');
let defaultEnv = 'output/catalog-clean/sandbox.env';
try {
  defaultEnv = JSON.parse(await readFile('output/catalog-clean/preview.json', 'utf8')).envFile;
} catch (error) { if (error.code !== 'ENOENT') throw error; }
const envResult = config({ path: envIndex < 0 ? defaultEnv : process.argv[envIndex + 1], override: true, quiet: true });
if (envResult.error) throw envResult.error;
const database = new URL(process.env.DATABASE_URL);
if (!['localhost', '127.0.0.1', '[::1]'].includes(database.hostname) || !database.pathname.startsWith('/fpgacenter_catalog_')) {
  throw new Error('Catalogue preview requires an explicit local catalogue sandbox.');
}
const mode = process.argv[2] || 'dev';
if (!['dev', 'build', 'start'].includes(mode)) throw new Error('Use dev, build or start');
const args = [mode, ...(mode === 'build' ? ['--webpack'] : ['-H', '127.0.0.1', '-p', '3014'])];
const child = spawn(process.execPath, ['node_modules/next/dist/bin/next', ...args], { stdio: 'inherit', env: process.env, windowsHide: true });
child.on('exit', code => process.exit(code ?? 1));
