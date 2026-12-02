import prisma from '@/lib/db';
import { requireAuth } from '@/lib/admin-auth';

const cell = value => {
  let s = String(value ?? '');
  if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`;
  return `"${s.replaceAll('"', '""')}"`;
};
export async function GET(request) {
  const error = await requireAuth(request);
  if (error) return error;
  const rows = await prisma.catalogReview.findMany({ orderBy: { url: 'asc' } });
  const headers = ['url', 'manufacturer_orig', 'part_number_orig', 'mfr_proposed', 'product_type', 'review_reasons', 'reason', 'notes', 'decision', 'decided_value'];
  const body = '\uFEFF' + headers.map(cell).join(',') + '\r\n' + rows.map(r => headers.map(k => cell(k === 'decision' ? r.decision : k === 'decided_value' ? r.decidedValue && JSON.stringify(r.decidedValue) : r.payload[k])).join(',')).join('\r\n');
  return new Response(body, { headers: { 'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': 'attachment; filename="catalog-review.csv"', 'Cache-Control': 'no-store' } });
}
