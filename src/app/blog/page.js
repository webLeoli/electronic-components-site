import { cache } from 'react';
import prisma from '@/lib/db';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { SITE_NAME, SITE_URL } from '@/lib/seo';
import { getBlogCoverAlt, getBlogCoverImage, getBlogCoverMobileImage, getBlogCoverTheme } from '@/lib/blog-cover';
import { parseListingPage } from '@/lib/pagination';
import './blog.css';

export const revalidate = 3600;

// Deduplicate category lookup across generateMetadata and the page component.
const getCategory = cache(async (slug) => {
  return prisma.blogCategory.findUnique({ where: { slug } });
});

const getBlogCount = cache(async (categoryId) => {
  return prisma.blogPost.count({
    where: categoryId ? { status: 'published', categoryId } : { status: 'published' },
  });
});

export async function generateMetadata({ searchParams }) {
  const sp = await searchParams;
  const page = parseListingPage(sp?.page);
  if (page === null) return { title: 'Page Not Found', robots: { index: false, follow: false } };
  const categorySlug = typeof sp?.category === 'string' ? sp.category : '';

  const category = categorySlug ? await getCategory(categorySlug) : null;
  if (categorySlug && !category) {
    return { title: 'Category Not Found', robots: { index: false, follow: false } };
  }
  const totalPosts = await getBlogCount(category?.id || null);
  const totalPages = Math.ceil(totalPosts / 12);
  if ((totalPosts === 0 && (page > 1 || categorySlug)) || (page > 1 && page > totalPages)) {
    return { title: 'Page Not Found', robots: { index: false, follow: false } };
  }

  // Self-canonical including the active category. Folding /blog?page=2&category=fpga
  // onto /blog?page=2 told Google two different post lists were the same URL.
  const qs = new URLSearchParams();
  if (categorySlug) qs.set('category', categorySlug);
  if (page > 1) qs.set('page', String(page));
  const canonicalUrl = qs.toString() ? `${SITE_URL}/blog?${qs}` : `${SITE_URL}/blog`;

  // Category pages carry their own title/description. With the generic ones,
  // every /blog?category=* URL had identical metadata — duplicate titles for
  // what canonicals declare to be distinct pages.
  const baseTitle = category ? `${category.name} - Articles & Guides` : 'Technical Articles & Guides';
  const title = page > 1 ? `${baseTitle} - Page ${page}` : baseTitle;
  const description = category
    ? `${category.name} articles: expert sourcing guides, cross-references, and technical deep dives for electronic components engineers and buyers.`
    : 'Expert guides, product comparisons, and technical articles about FPGAs, MCUs, and electronic components. Stay updated with industry knowledge.';

  return {
    title,
    description,
    alternates: { canonical: canonicalUrl },
    ...(categorySlug || page > 1 ? { robots: { index: false, follow: true } } : {}),
    openGraph: {
      title: `${title} | ${SITE_NAME}`,
      description,
      url: canonicalUrl,
      siteName: SITE_NAME,
      type: 'website',
      images: [{ url: `${SITE_URL}/og-image.png`, width: 1200, height: 630, alt: `${SITE_NAME} Blog` }],
    },
    twitter: {
      card: 'summary_large_image',
      title: `${title} | ${SITE_NAME}`,
      description,
      images: [`${SITE_URL}/og-image.png`],
    },
  };
}

export default async function BlogPage({ searchParams }) {
  const sp = await searchParams;
  const page = parseListingPage(sp?.page);
  if (page === null) notFound();
  const categorySlug = sp?.category || '';
  const limit = 12;

  const where = { status: 'published' };
  let activeCategory = null;
  if (categorySlug) {
    activeCategory = await getCategory(categorySlug);
    // Unknown category must 404: silently listing ALL posts under
    // /blog?category=bogus duplicates /blog on an infinite URL space.
    if (!activeCategory) notFound();
    where.categoryId = activeCategory.id;
  }

  const [posts, total, categories] = await Promise.all([
    prisma.blogPost.findMany({
      where,
      // Explicit select: the card list never renders `content`, and pulling 12
      // full article bodies per request is the page's biggest cost.
      select: {
        id: true, slug: true, title: true, excerpt: true, author: true,
        coverImage: true, tags: true, readingTime: true, publishedAt: true,
        category: { select: { name: true, slug: true } },
      },
      orderBy: [{ publishedAt: { sort: 'desc', nulls: 'last' } }, { id: 'desc' }],
      skip: (page - 1) * limit,
      take: limit,
    }),
    prisma.blogPost.count({ where }),
    prisma.blogCategory.findMany({
      select: { id: true, name: true, slug: true, _count: { select: { posts: { where: { status: 'published' } } } } },
      orderBy: { name: 'asc' },
    }),
  ]);

  const totalPages = Math.ceil(total / limit);

  // A page past the end must 404, not render an indexable empty state. Same
  // for a category with no published posts yet: its tab isn't rendered below,
  // so the URL is only reachable by guessing, and indexing an empty list page
  // is pure thin content. It comes alive once its first post publishes.
  if (posts.length === 0 && (page > 1 || categorySlug)) notFound();

  const listQs = new URLSearchParams();
  if (categorySlug) listQs.set('category', categorySlug);
  if (page > 1) listQs.set('page', String(page));
  const listUrl = listQs.toString() ? `${SITE_URL}/blog?${listQs}` : `${SITE_URL}/blog`;

  const jsonLd = {
    '@context': 'https://schema.org',
    '@type': 'CollectionPage',
    name: activeCategory ? `${activeCategory.name} Articles & Guides | ${SITE_NAME}` : `Technical Articles | ${SITE_NAME}`,
    url: listUrl,
    description: 'Expert guides, product comparisons, and technical articles about FPGAs, MCUs, and electronic components.',
  };

  const breadcrumbJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: 'Home', item: SITE_URL },
      ...(activeCategory
        ? [
            { '@type': 'ListItem', position: 2, name: 'Technical Articles', item: `${SITE_URL}/blog` },
            { '@type': 'ListItem', position: 3, name: activeCategory.name },
          ]
        : [{ '@type': 'ListItem', position: 2, name: 'Technical Articles' }]),
    ],
  };

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }} />
      <div className="blog-page">
        <div className="container">
          <div className="blog-hero">
            <span className="blog-hero-kicker">FPGACenter Knowledge Base</span>
            <h1>{activeCategory ? `${activeCategory.name} Articles & Guides` : 'Technical Articles & Guides'}</h1>
            <p>Lifecycle, FPGA/CPLD sourcing, quality inspection, and procurement guides for hard-to-find components.</p>
          </div>

          {categories.length > 0 && (
            <div className="blog-category-tabs">
              <Link href="/blog" className={`blog-cat-tab ${!categorySlug ? 'active' : ''}`}>All</Link>
              {categories.filter(c => c._count.posts > 0).map(c => (
                <Link key={c.id} href={`/blog?category=${c.slug}`} className={`blog-cat-tab ${categorySlug === c.slug ? 'active' : ''}`}>
                  {c.name} <span className="blog-cat-count">({c._count.posts})</span>
                </Link>
              ))}
            </div>
          )}

          {posts.length === 0 ? (
            <div className="blog-empty">
              <span className="blog-empty-mark">No posts</span>
              <h2>No articles yet</h2>
              <p>Check back soon for technical guides and product insights.</p>
            </div>
          ) : (
            <div className="blog-grid">
              {posts.map((post, index) => {
                const coverImage = getBlogCoverImage(post);
                const mobileCoverImage = getBlogCoverMobileImage(post);
                const coverAlt = getBlogCoverAlt(post);
                const coverTheme = getBlogCoverTheme(post);

                return (
                  <Link href={`/blog/${post.slug}`} key={post.id} className="blog-card">
                    <div
                      className={`blog-card-cover ${coverImage ? 'has-image' : `blog-cover-generated ${coverTheme.className}`}`}
                    >
                      {coverImage ? (
                        <picture>
                          {mobileCoverImage && <source media="(max-width: 768px)" srcSet={mobileCoverImage} />}
                          <img
                            src={coverImage}
                            alt={coverAlt}
                            width="1200"
                            height="630"
                            loading={index < 2 ? 'eager' : 'lazy'}
                            fetchPriority={index === 0 ? 'high' : 'auto'}
                            decoding="async"
                          />
                        </picture>
                      ) : (
                        <div className="blog-cover-generated-inner">
                          <span>{coverTheme.label}</span>
                          <strong>{coverTheme.title}</strong>
                        </div>
                      )}
                    </div>
                    <div className="blog-card-body">
                      {post.category && (
                        <span className="blog-card-cat">{post.category.name}</span>
                      )}
                      <h2 className="blog-card-title">{post.title}</h2>
                      {post.excerpt && (
                        <p className="blog-card-excerpt">{post.excerpt}</p>
                      )}
                      <div className="blog-card-meta">
                        <span>{post.author}</span>
                        <span aria-hidden="true">/</span>
                        <span>{post.readingTime || 1} min read</span>
                        <span aria-hidden="true">/</span>
                        <span>{post.publishedAt ? new Date(post.publishedAt).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' }) : ''}</span>
                      </div>
                    </div>
                  </Link>
                );
              })}
            </div>
          )}

          {totalPages > 1 && (
            <div className="blog-pagination">
              {page > 1 && (
                <Link
                  href={page - 1 === 1
                    ? (categorySlug ? `/blog?category=${categorySlug}` : '/blog')
                    : `/blog?page=${page - 1}${categorySlug ? `&category=${categorySlug}` : ''}`}
                  className="blog-page-btn"
                >
                  Previous
                </Link>
              )}
              <span className="blog-page-info">Page {page} of {totalPages}</span>
              {page < totalPages && <Link href={`/blog?page=${page + 1}${categorySlug ? `&category=${categorySlug}` : ''}`} className="blog-page-btn">Next</Link>}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
