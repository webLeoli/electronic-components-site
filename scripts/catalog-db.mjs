import 'dotenv/config';
import { config } from 'dotenv';
import { PrismaClient } from '@prisma/client';
import { resolve } from 'node:path';

export function catalogDb(args = process.argv.slice(2)) {
  const index = args.indexOf('--env');
  if (index >= 0) config({ path: resolve(args[index + 1]), override: true, quiet: true });
  const url = new URL(process.env.DATABASE_URL);
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if (args.includes('--apply') && !local) {
    throw new Error('Remote application requires a separate reviewed deployment. Use a local database.');
  }
  return new PrismaClient();
}
