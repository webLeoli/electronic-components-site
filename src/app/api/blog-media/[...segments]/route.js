import { open, realpath } from 'node:fs/promises';
import path from 'node:path';
import { ALLOWED_IMAGE_TYPES } from '@/lib/image-upload-policy';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

function missing() {
  return new Response(null, { status: 404, headers: { 'Cache-Control': 'no-store' } });
}

// The public blog image URLs are rewritten here, including files added after boot.
async function serveImage(request, { params }) {
  const { segments } = await params;
  const filename = segments.at(-1);
  const dated = segments.length === 3 && /^\d{4}$/.test(segments[0]) && /^(0[1-9]|1[0-2])$/.test(segments[1]);
  if ((!dated && segments.length !== 1) || !/^[\w-][\w.-]*$/i.test(filename)) return missing();

  const ext = path.extname(filename).toLowerCase();
  const type = Object.keys(ALLOWED_IMAGE_TYPES).find(key => ALLOWED_IMAGE_TYPES[key].includes(ext));
  if (!type) return missing();

  try {
    const root = await realpath(path.join(process.cwd(), 'public', 'uploads', 'blog'));
    const file = await realpath(path.join(root, ...segments));
    if (!file.startsWith(root + path.sep)) return missing();
    const handle = await open(file, 'r');
    try {
      const stat = await handle.stat();
      if (!stat.isFile()) return missing();
      const headers = {
        'Content-Type': type,
        'Content-Length': String(stat.size),
        'Last-Modified': stat.mtime.toUTCString(),
        'Cache-Control': 'public, max-age=86400, s-maxage=604800, stale-while-revalidate=86400',
        'X-Content-Type-Options': 'nosniff',
      };
      return new Response(request.method === 'HEAD' ? null : await handle.readFile(), { headers });
    } finally {
      await handle.close();
    }
  } catch (error) {
    if (error.code === 'ENOENT' || error.code === 'ENOTDIR') return missing();
    throw error;
  }
}

export { serveImage as GET, serveImage as HEAD };
