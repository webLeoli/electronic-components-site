import Link from 'next/link';
import prisma from '@/lib/db';
import styles from './LatestBlogPosts.module.css';

const formatDate = new Intl.DateTimeFormat('en-US', {
  month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
});

export default async function LatestBlogPosts() {
  let posts;
  try {
    posts = await prisma.blogPost.findMany({
      where: { status: 'published' },
      orderBy: [{ publishedAt: { sort: 'desc', nulls: 'last' } }, { id: 'desc' }],
      take: 4,
      select: { slug: true, title: true, publishedAt: true },
    });
  } catch (error) {
    console.error('[latest-blog-posts] Articles unavailable:', error.message);
    return null;
  }
  if (!posts.length) return null;

  return (
    <section id="latest-blog-posts" className="section" aria-labelledby="latest-blog-heading">
      <div className="container">
        <div className="section-header">
          <h2 className="section-title" id="latest-blog-heading">Latest articles</h2>
          <Link href="/blog" className="view-all">All articles</Link>
        </div>
        <ul className={styles.grid}>
          {posts.map(post => (
            <li key={post.slug}>
              {post.publishedAt && <time dateTime={post.publishedAt.toISOString()}>{formatDate.format(post.publishedAt)}</time>}
              <Link href={`/blog/${encodeURIComponent(post.slug)}`}>{post.title}</Link>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
