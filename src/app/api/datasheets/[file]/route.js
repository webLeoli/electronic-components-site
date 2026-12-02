import fs from 'node:fs/promises';
import path from 'node:path';

export async function GET(_request, { params }) {
  const { file } = await params;
  if (!file || file.includes('..') || !/^[\w.-]+\.pdf$/i.test(file)) {
    return new Response('Datasheet not found', { status: 404 });
  }

  const filePath = path.join(process.cwd(), 'data', 'datasheets', file);
  try {
    const buf = await fs.readFile(filePath);
    return new Response(buf, {
      status: 200,
      headers: {
        'Content-Type': 'application/pdf',
        'Cache-Control': 'public, max-age=86400',
      },
    });
  } catch {
    return new Response('Datasheet not found', { status: 404 });
  }
}
