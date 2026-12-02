import prisma from '@/lib/db';

export const dynamic = 'force-dynamic';
export default async function CatalogReviewPage() {
  const groups = await prisma.$queryRaw`
    SELECT reason, COUNT(*)::int AS count FROM "CatalogReview", LATERAL unnest(string_to_array(payload->>'review_reasons', ';')) reason
    WHERE decision IS NULL GROUP BY reason ORDER BY count DESC
  `;
  return <div><h1>Catalogue review queue</h1>
    <p>Review proposals before applying them. Pending records retain their current catalogue fields.</p>
    <a className="admin-btn" href="/api/admin/catalog-review">Export review CSV</a>
    <table className="table"><thead><tr><th>Reason</th><th>Pending records</th></tr></thead><tbody>
      {groups.map(g => <tr key={g.reason}><td>{g.reason}</td><td>{g.count}</td></tr>)}
    </tbody></table>
  </div>;
}
