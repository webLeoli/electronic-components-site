import { cache } from 'react';
import { linkNewerArticles, linkContextualResources } from '@/lib/blog-discovery';
import { escapeHtml } from '@/lib/text';
import prisma from '@/lib/db';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import sanitizeHtml from 'sanitize-html';
import BlogViewPing from '@/components/BlogViewPing';
import { productPath, SITE_NAME, SITE_URL, hasConfirmedStock, getAvailabilityText } from '@/lib/seo';
import { formatListingDescription } from '@/lib/catalog-policy';
import { isDistributorBrand } from '@/lib/manufacturer-canonical';
import { getBlogCoverAlt, getBlogCoverImage, getBlogCoverMobileImage, getBlogCoverTheme } from '@/lib/blog-cover';
import { extractFaqEntries } from '@/lib/blog-content';
import '../blog.css';

export const revalidate = 300;
export const dynamicParams = true;

export async function generateStaticParams() {
  try {
    const posts = await prisma.blogPost.findMany({
      where: { status: 'published' },
      select: { slug: true },
      orderBy: [{ publishedAt: { sort: 'desc', nulls: 'last' } }, { id: 'desc' }],
      take: 50,
    });
    return posts.map(p => ({ slug: p.slug }));
  } catch {
    return [];
  }
}

// Deduplicate post lookup across generateMetadata and page component
const getPost = cache(async (slug) => {
  return prisma.blogPost.findUnique({
    where: { slug },
    include: { category: { select: { name: true, slug: true } } },
  });
});

const BLOG_HTML_SANITIZE_OPTIONS = {
  allowedTags: [
    'h2', 'h3', 'h4', 'p', 'br', 'strong', 'em', 'code', 'pre', 'blockquote',
    'ul', 'ol', 'li', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'figure',
    'figcaption', 'img', 'a', 'hr', 'div', 'span',
  ],
  allowedAttributes: {
    a: ['href', 'name', 'target', 'rel', 'class'],
    // fetchpriority/decoding are kept so an author can mark the hero image as
    // the LCP element; without them the hint is silently stripped at render.
    img: ['src', 'alt', 'title', 'loading', 'width', 'height', 'class', 'fetchpriority', 'decoding'],
    code: ['class'],
    pre: ['class'],
    div: ['class'],
    span: ['class'],
    table: ['class'],
    th: ['class'],
    td: ['class'],
    blockquote: ['class'],
    figure: ['class'],
    h2: ['id', 'class'],
    h3: ['id', 'class'],
    h4: ['id', 'class'],
    ul: ['class'],
    ol: ['class'],
    li: ['class'],
    hr: ['class'],
  },
  allowedSchemes: ['http', 'https', 'mailto'],
  allowedSchemesByTag: {
    img: ['http', 'https'],
  },
  allowedClasses: {
    '*': [/^blog-/, /^theme-/],
    code: [/^lang-/],
  },
  transformTags: {
    a: (tagName, attribs) => {
      const href = attribs?.href || '';
      const isExternal = /^https?:\/\//i.test(href) && !/^https?:\/\/(?:www\.)?fpgacenter\.com(?:[/?#]|$)/i.test(href);
      if (!isExternal) return { tagName, attribs };
      return sanitizeHtml.simpleTransform('a', { rel: 'noopener noreferrer' }, true)(tagName, attribs);
    },
  },
};


function legacyBlogImagePlaceholder(caption, theme) {
  const cleanCaption = String(caption || '')
    .replace(/<[^>]*>/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  const title = cleanCaption || theme.title;

  return `<div class="blog-inline-image-placeholder ${theme.className}"><span>${escapeHtml(theme.label)}</span><strong>${escapeHtml(title)}</strong></div>`;
}

function replaceLegacyBlogImages(html, theme) {
  let nextHtml = html.replace(
    /<figure\b[^>]*>\s*<img\b[^>]*src=["']\/images\/blog\/[^"']+["'][^>]*>\s*(?:<figcaption\b[^>]*>([\s\S]*?)<\/figcaption>)?\s*<\/figure>/gi,
    (_, caption) => legacyBlogImagePlaceholder(caption, theme)
  );

  nextHtml = nextHtml.replace(
    /<img\b[^>]*src=["']\/images\/blog\/[^"']+["'][^>]*>/gi,
    () => legacyBlogImagePlaceholder('', theme)
  );

  return nextHtml;
}

// Markdown to HTML converter (server-side, full featured)
// Safely handles mixed HTML+markdown content by protecting existing HTML blocks
function markdownToHtml(md) {
  if (!md) return '';
  
  // Phase 1: Protect existing HTML blocks from markdown processing
  // Extract <table>...</table>, <div>...</div>, <ul>...</ul>, <ol>...</ol>, <blockquote>...</blockquote>, <pre>...</pre>
  const protectedBlocks = [];
  let html = md.replace(/<(table|div|ul|ol|blockquote|pre|figure|section|aside|nav|header|footer|p)[\s>][\s\S]*?<\/\1>/gi, (match) => {
    const placeholder = `<!--PROTECTED_BLOCK_${protectedBlocks.length}-->`;
    protectedBlocks.push(match);
    return placeholder;
  });

  // Phase 2: Convert markdown patterns in the remaining text
  // Only escape ampersands that are NOT part of HTML entities or tags
  html = html.replace(/&(?!amp;|lt;|gt;|quot;|nbsp;|#\d+;|#x[\da-fA-F]+;)/g, '&amp;');

  // Code blocks before inline treatment
  html = html.replace(/```(\w*)\n([\s\S]*?)```/g, (_, lang, code) => {
    const escaped = code.replace(/</g, '&lt;').replace(/>/g, '&gt;');
    return `<pre class="blog-code-block"><code class="lang-${lang || 'text'}">${escaped.trim()}</code></pre>`;
  });

  // Tables (markdown pipe tables)
  html = html.replace(/^\|(.+)\|\s*\n\|[\s\-:|]+\|\s*\n((?:\|.+\|\s*\n?)*)/gm, (match, header, rows) => {
    const ths = header.split('|').map(h => h.trim()).filter(Boolean).map(h => `<th>${h}</th>`).join('');
    const trs = rows.trim().split('\n').map(row => {
      const tds = row.split('|').map(c => c.trim()).filter(Boolean).map(c => `<td>${c}</td>`).join('');
      return `<tr>${tds}</tr>`;
    }).join('');
    return `<div class="blog-table-wrap"><table class="blog-table"><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></div>`;
  });

  // Headings - only convert lines that start with #
  html = html.replace(/^#### (.+)$/gm, '<h4>$1</h4>');
  html = html.replace(/^### (.+)$/gm, '<h3>$1</h3>');
  html = html.replace(/^## (.+)$/gm, '<h2>$1</h2>');

  // Bold, italic, inline code
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');
  html = html.replace(/`(.+?)`/g, '<code class="blog-inline-code">$1</code>');

  // Images and links (images first to avoid conflict)
  html = html.replace(/!\[([^\]]*)\]\(([^)]+)\)/g, '<figure class="blog-figure"><img src="$2" alt="$1" loading="lazy" /><figcaption>$1</figcaption></figure>');
  html = html.replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" class="blog-link">$1</a>');

  // Lists are converted block-wise: a run of consecutive marker lines becomes ONE
  // list element with no stray newlines inside, so the later \n -> <br/> pass
  // can't inject breaks between items. Ordered lists must be handled with their
  // own wrapper — the previous line-by-line approach left "1." items as orphan
  // <li> outside any list, dropping the numbering entirely.
  html = html.replace(/(?:^\d+\. .+$\n?)+/gm, (block) => {
    const items = block.trim().split('\n')
      .map((line) => `<li>${line.replace(/^\d+\. /, '')}</li>`).join('');
    return `<ol class="blog-list">${items}</ol>\n`;
  });

  html = html.replace(/(?:^- .+$\n?)+/gm, (block) => {
    const items = block.trim().split('\n')
      .map((line) => `<li>${line.replace(/^- /, '')}</li>`).join('');
    return `<ul class="blog-list">${items}</ul>\n`;
  });

  // Blockquotes: consecutive "> " lines merge into a single quote block instead
  // of one fragmented <blockquote> per line.
  html = html.replace(/(?:^> .*$\n?)+/gm, (block) => {
    const inner = block.trim().split('\n')
      .map((line) => line.replace(/^> ?/, '')).join('<br/>');
    return `<blockquote class="blog-quote">${inner}</blockquote>\n`;
  });

  // Horizontal rules
  html = html.replace(/^---$/gm, '<hr class="blog-hr" />');

  // Paragraphs - wrap remaining text in <p> tags
  html = html.replace(/\n\n/g, '</p><p>');
  html = html.replace(/\n/g, '<br/>');
  html = `<p>${html}</p>`;

  // Clean up: remove <p> wrappers around block-level elements
  html = html.replace(/<p>\s*<(h[2-4]|pre|div|ul|ol|blockquote|figure|hr|table|section)/g, '<$1');
  html = html.replace(/<\/(h[2-4]|pre|div|ul|ol|blockquote|figure|hr|table|section)>\s*<\/p>/g, '</$1>');
  html = html.replace(/<p>\s*<\/p>/g, '');
  // Remove <br/> before/after block elements
  html = html.replace(/<br\/>\s*<(h[2-4]|pre|div|ul|ol|blockquote|figure|hr|table|section)/g, '<$1');
  html = html.replace(/<\/(h[2-4]|pre|div|ul|ol|blockquote|figure|hr|table|section)>\s*<br\/>/g, '</$1>');
  // Remove <p> and <br/> around placeholder comments
  html = html.replace(/<p>\s*(<!--PROTECTED_BLOCK_\d+-->)\s*<\/p>/g, '$1');
  html = html.replace(/<br\/>\s*(<!--PROTECTED_BLOCK_\d+-->)/g, '$1');
  html = html.replace(/(<!--PROTECTED_BLOCK_\d+-->)\s*<br\/>/g, '$1');

  // Phase 3: Restore protected HTML blocks
  protectedBlocks.forEach((block, i) => {
    html = html.replace(`<!--PROTECTED_BLOCK_${i}-->`, block);
  });

  return html;
}

// og:image and schema.org image must be absolute URLs; uploaded covers are
// stored as site-relative paths.
function toAbsoluteUrl(url) {
  if (!url) return url;
  return /^https?:\/\//i.test(url) ? url : `${SITE_URL}${url.startsWith('/') ? '' : '/'}${url}`;
}

export async function generateMetadata({ params }) {
  const { slug } = await params;
  const post = await getPost(slug);
  if (!post || post.status !== 'published') {
    return { title: 'Article Not Found', robots: { index: false, follow: false } };
  }
  const rawTitle = (post.seoTitle || post.title).trim();
  const title = rawTitle.length <= 49 ? rawTitle : { absolute: rawTitle };
  const description = post.seoDesc || post.excerpt || `Read ${post.title} on ${SITE_NAME}`;
  const coverImage = toAbsoluteUrl(getBlogCoverImage(post)) || `${SITE_URL}/og-image.png`;
  const coverAlt = getBlogCoverAlt(post);
  return {
    title,
    description,
    openGraph: { title, description, url: `${SITE_URL}/blog/${post.slug}`, siteName: SITE_NAME, type: 'article', images: [{ url: coverImage, width: 1200, height: 630, alt: coverAlt }] },
    twitter: { card: 'summary_large_image', title, description, images: [coverImage] },
    alternates: { canonical: `${SITE_URL}/blog/${post.slug}` },
  };
}

export default async function BlogPostPage({ params }) {
  const { slug } = await params;
  const post = await getPost(slug);

  if (!post || post.status !== 'published') notFound();
  const coverImage = getBlogCoverImage(post);
  const mobileCoverImage = getBlogCoverMobileImage(post);
  const coverAlt = getBlogCoverAlt(post);
  const coverTheme = getBlogCoverTheme(post);

  // Smart content detection and conversion
  // Content may be pure HTML (from WYSIWYG), pure markdown (from seeds), or MIXED (edited seeddata)
  // Strategy: always process markdown patterns, even within HTML content
  const hasHtml = /<(h[2-4]|p|div|ul|ol|table|blockquote)\b/i.test(post.content || '');
  const hasMarkdown = /^#{2,4} /m.test(post.content || '') || /^\|.+\|$/m.test(post.content || '');
  
  let contentHtml;
  if (hasMarkdown) {
    // Has markdown patterns - always convert (whether pure markdown or mixed)
    contentHtml = markdownToHtml(post.content);
  } else if (hasHtml) {
    // Pure HTML from WYSIWYG editor
    contentHtml = post.content;
  } else {
    // Fallback: treat as markdown
    contentHtml = markdownToHtml(post.content);
  }
  
  // Post-processing: convert any remaining inline markdown patterns in HTML content
  // Using universally compatible regex (no lookbehind for Edge Runtime compat)
  contentHtml = contentHtml.replace(/(^|>)(\s*)#{4}\s+(.+?)(?=\s*(?:<|$))/gm, '$1$2<h4>$3</h4>');
  contentHtml = contentHtml.replace(/(^|>)(\s*)#{3}\s+(.+?)(?=\s*(?:<|$))/gm, '$1$2<h3>$3</h3>');
  contentHtml = contentHtml.replace(/(^|>)(\s*)#{2}\s+(.+?)(?=\s*(?:<|$))/gm, '$1$2<h2>$3</h2>');
  // Convert remaining markdown bold/italic if any
  contentHtml = contentHtml.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  contentHtml = contentHtml.replace(/(^|[\s>])\*([^*]+?)\*(?=[\s<.,;!?)]|$)/gm, '$1<em>$2</em>');
  contentHtml = replaceLegacyBlogImages(contentHtml, coverTheme);
  contentHtml = sanitizeHtml(contentHtml, BLOG_HTML_SANITIZE_OPTIONS);

  // Cross-links to articles that are still drafts would be live 404s: the route
  // above calls notFound() for anything not published. Publish order cannot fix
  // this, because a cluster's pillar and its spokes link to each other in both
  // directions — whichever goes first has a broken link until the other lands.
  // So unwrap anchors pointing at unpublished slugs and keep the link text. They
  // become real links automatically the next time this page revalidates after
  // the target is published.
  const linkedSlugs = [...new Set([...contentHtml.matchAll(/href="\/blog\/([^"#?]+)/g)].map(m => m[1]))];
  if (linkedSlugs.length > 0) {
    const liveTargets = await prisma.blogPost.findMany({
      where: { slug: { in: linkedSlugs }, status: 'published' },
      select: { slug: true },
    });
    const liveSlugs = new Set(liveTargets.map(p => p.slug));
    if (linkedSlugs.some(slug => !liveSlugs.has(slug))) {
      contentHtml = contentHtml.replace(
        /<a\b[^>]*href="\/blog\/([^"#?]+)[^"]*"[^>]*>([\s\S]*?)<\/a>/gi,
        (full, slug, text) => (liveSlugs.has(slug) ? full : text),
      );
    }
  }

  // Strip HTML tags from a string to get plain text
  const stripHtml = (html) => html.replace(/<[^>]+>/g, '').trim();
  
  // Generate URL-safe slug from text
  const slugify = (text) => text.toLowerCase().replace(/[^a-z0-9\s-]/g, '').replace(/\s+/g, '-').replace(/-+/g, '-').substring(0, 80);

  // Inject unique id attributes into h2/h3 headings for TOC anchor navigation.
  // Duplicate heading texts (and non-ASCII headings that slugify to nothing)
  // get numbered suffixes so every anchor is unique and non-empty.
  const usedIds = new Set();
  contentHtml = contentHtml.replace(/<h([23])([^>]*)>([\s\S]*?)<\/h[23]>/gi, (full, level, attrs, inner) => {
    const existing = attrs.match(/\bid\s*=\s*["']([^"']*)["']/);
    if (existing) {
      usedIds.add(existing[1]);
      return full;
    }
    const text = stripHtml(inner);
    if (!text) return full;
    const base = slugify(text) || 'section';
    let id = base;
    let n = 2;
    while (usedIds.has(id)) id = `${base}-${n++}`;
    usedIds.add(id);
    return `<h${level} id="${id}"${attrs}>${inner}</h${level}>`;
  });

  // Build the TOC from the final injected ids so sidebar anchors always match.
  const toc = [];
  const tocRegex = /<h([23])[^>]*\bid\s*=\s*["']([^"']+)["'][^>]*>([\s\S]*?)<\/h[23]>/gi;
  let tocMatch;
  while ((tocMatch = tocRegex.exec(contentHtml)) !== null) {
    const text = stripHtml(tocMatch[3]);
    if (text) toc.push({ level: parseInt(tocMatch[1]), text, id: tocMatch[2] });
  }

  // FAQ structured data, lifted from the article's own FAQ section.
  const faqEntries = extractFaqEntries(contentHtml, stripHtml);

  const publicationDate = post.publishedAt || post.createdAt;
  const newerPosts = await prisma.blogPost.findMany({
    where: {
      status: 'published', id: { not: post.id },
      OR: [{ publishedAt: { gte: publicationDate } }, { publishedAt: null, createdAt: { gte: publicationDate } }],
    },
    select: { id: true, slug: true, title: true, tags: true, relatedProducts: true, publishedAt: true, createdAt: true },
  });
  if (newerPosts.length) contentHtml = linkNewerArticles(contentHtml, post, newerPosts, SITE_URL);
  contentHtml = linkContextualResources(contentHtml, post, SITE_URL);

  // Related products — prefer indexable OEM records and deduplicate by partNumber
  const relatedPartNumbers = (post.relatedProducts || '').split(',').map(s => s.trim()).filter(Boolean);
  let relatedProducts = [];
  if (relatedPartNumbers.length > 0) {
    const candidates = await prisma.product.findMany({
      where: { partNumber: { in: relatedPartNumbers }, duplicateOfId: null, catalogState: 'active', indexable: true },
      select: {
        partNumber: true,
        manufacturer: true,
        description: true,
        packageType: true,
        minPrice: true,
        stock: true,
        status: true,
        category: { select: { name: true } },
      },
    });
    const bestByPn = new Map();
    for (const candidate of candidates) {
      const prev = bestByPn.get(candidate.partNumber);
      if (!prev || (isDistributorBrand(prev.manufacturer) && !isDistributorBrand(candidate.manufacturer))) {
        bestByPn.set(candidate.partNumber, candidate);
      }
    }
    relatedProducts = relatedPartNumbers.map(pn => bestByPn.get(pn)).filter(Boolean);
  }

  // Related posts (same category)
  let relatedPosts = [];
  if (post.categoryId) {
    relatedPosts = await prisma.blogPost.findMany({
      where: { categoryId: post.categoryId, status: 'published', id: { not: post.id } },
      select: { title: true, slug: true, readingTime: true, publishedAt: true },
      orderBy: { publishedAt: 'desc' },
      take: 5,
    });
  }

  // Schema.org TechArticle - more precise than generic Article for electronics content.
  // Enables rich results for technical how-to/guide queries.
  const authorName = (post.author || SITE_NAME).trim();
  const isOrgAuthor = !post.author || /\b(team|fpgacenter|staff|editorial)\b/i.test(authorName);
  const plainWordCount = stripHtml(contentHtml).split(/\s+/).filter(Boolean).length;
  const jsonLd = {
    '@context': 'https://schema.org',
    '@type': 'TechArticle',
    headline: post.title,
    description: post.seoDesc || post.excerpt || '',
    url: `${SITE_URL}/blog/${post.slug}`,
    datePublished: post.publishedAt?.toISOString(),
    dateModified: post.updatedAt?.toISOString(),
    author: isOrgAuthor
      ? { '@type': 'Organization', name: authorName, url: SITE_URL }
      : { '@type': 'Person', name: authorName },
    publisher: { '@type': 'Organization', name: SITE_NAME, url: SITE_URL, logo: { '@type': 'ImageObject', url: `${SITE_URL}/icon-512.png` } },
    mainEntityOfPage: { '@type': 'WebPage', '@id': `${SITE_URL}/blog/${post.slug}` },
    image: toAbsoluteUrl(getBlogCoverImage(post)) || `${SITE_URL}/og-image.png`,
    wordCount: plainWordCount,
    inLanguage: 'en',
    ...(post.category ? { articleSection: post.category.name } : {}),
    ...(post.seoKeywords ? { keywords: post.seoKeywords } : {}),
    // Speakable - tells Google Assistant which parts to read aloud
    speakable: {
      '@type': 'SpeakableSpecification',
      cssSelector: ['h1', '.blog-article-meta'],
    },
  };

  const breadcrumbLd = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: 'Home', item: SITE_URL },
      { '@type': 'ListItem', position: 2, name: 'Blog', item: `${SITE_URL}/blog` },
      { '@type': 'ListItem', position: 3, name: post.title },
    ],
  };

  // FAQPage: the form generative engines quote most readily. Emitted only when
  // the article actually carries a FAQ section, so no page ships empty markup.
  const faqLd = faqEntries.length > 0 ? {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: faqEntries.map(entry => ({
      '@type': 'Question',
      name: entry.question,
      acceptedAnswer: { '@type': 'Answer', text: entry.answer },
    })),
  } : null;

  const tags = (post.tags || '').split(',').map(t => t.trim()).filter(Boolean);

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbLd) }} />
      {faqLd && <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(faqLd) }} />}
      <BlogViewPing slug={post.slug} />
      <article className="blog-article-page">
        <div className="container">
          {/* Breadcrumbs */}
          <nav className="blog-breadcrumb">
            <Link href="/">Home</Link>
            <span>/</span>
            <Link href="/blog">Blog</Link>
            {post.category && (
              <>
                <span>/</span>
                <Link href={`/blog?category=${post.category.slug}`}>{post.category.name}</Link>
              </>
            )}
          </nav>

          <header className="blog-article-hero">
            <div className="blog-article-hero-copy">
              {post.category && <span className="blog-article-cat">{post.category.name}</span>}
              <h1>{post.title}</h1>
              {post.excerpt && <p className="blog-article-deck">{post.excerpt}</p>}
              <div className="blog-article-meta" aria-label="Article details">
                <span className="blog-meta-author">By {post.author}</span>
                {post.publishedAt && (
                  <time dateTime={post.publishedAt.toISOString()}>
                    {new Date(post.publishedAt).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' })}
                  </time>
                )}
                <span>{post.readingTime || 1} min read</span>
              </div>
            </div>

            <div className="blog-article-cover">
              {coverImage ? (
                <picture>
                  {mobileCoverImage && <source media="(max-width: 768px)" srcSet={mobileCoverImage} />}
                  <img
                    src={coverImage}
                    alt={coverAlt}
                    width="1200"
                    height="630"
                    loading="eager"
                    fetchPriority="high"
                    decoding="async"
                  />
                </picture>
              ) : (
                <div className={`blog-cover-generated blog-article-generated-cover ${coverTheme.className}`}>
                  <div className="blog-cover-generated-inner">
                    <span>{coverTheme.label}</span>
                    <strong>{coverTheme.title}</strong>
                  </div>
                </div>
              )}
            </div>
          </header>

          <div className="blog-article-layout">
            {/* Main Content */}
            <div className="blog-article-main">
              {toc.length > 2 && (
                <details className="blog-mobile-toc">
                  <summary>
                    <span>In this article</span>
                    <small>{toc.length} sections</small>
                  </summary>
                  <nav>
                    {toc.map((item, i) => (
                      <a key={i} href={`#${item.id}`} className={`level-${item.level}`}>
                        {item.text}
                      </a>
                    ))}
                  </nav>
                </details>
              )}

              {/* Content */}
              <div className="blog-article-content" dangerouslySetInnerHTML={{ __html: contentHtml }} />

              {/* Tags */}
              {tags.length > 0 && (
                <div className="blog-article-tags">
                  {tags.map(tag => (
                    <span key={tag} className="blog-tag">{tag}</span>
                  ))}
                </div>
              )}

              {/* Related Products */}
              {relatedProducts.length > 0 && (
                <section className="blog-related-products">
                  <h2>Related Products</h2>
                  <div className="blog-products-grid">
                    {relatedProducts.map(p => {
                      const safeDesc = formatListingDescription(p);
                      return (
                      <Link href={productPath(p.partNumber, p.manufacturer)} key={p.partNumber} className="blog-product-card">
                        <div className="blog-product-pn">{p.partNumber}</div>
                        <div className="blog-product-mfr">{p.manufacturer}</div>
                        {safeDesc && <div className="blog-product-desc">{safeDesc.substring(0, 80)}</div>}
                        <div className="blog-product-bottom">
                          <span className="blog-product-price">{'Request Quote'}</span>
                          <span className={`blog-product-stock ${hasConfirmedStock(p) ? 'instock' : 'oos'}`}>
                            {getAvailabilityText(p)}
                          </span>
                        </div>
                      </Link>
                      );
                    })}
                  </div>
                </section>
              )}
            </div>

            {/* Sidebar */}
            <aside className="blog-article-sidebar">
              {/* Table of Contents */}
              {toc.length > 2 && (
                <div className="blog-sidebar-card">
                  <h3>Table of Contents</h3>
                  <nav className="blog-toc">
                    {toc.map((item, i) => (
                      <a key={i} href={`#${item.id}`} className={`blog-toc-item level-${item.level}`}>
                        {item.text}
                      </a>
                    ))}
                  </nav>
                </div>
              )}

              {/* Related Articles */}
              {relatedPosts.length > 0 && (
                <div className="blog-sidebar-card">
                  <h3>Related Articles</h3>
                  <div className="blog-related-list">
                    {relatedPosts.map(rp => (
                      <Link href={`/blog/${rp.slug}`} key={rp.slug} className="blog-related-item">
                        <span className="blog-related-title">{rp.title}</span>
                        <span className="blog-related-meta">{rp.readingTime || 1} min read</span>
                      </Link>
                    ))}
                  </div>
                </div>
              )}

              {/* CTA */}
              <div className="blog-sidebar-card blog-cta">
                <h3>Need These Components?</h3>
                <p>Get a quote for any electronic component, with no minimum order.</p>
                <Link href="/rfq" className="blog-cta-btn">Request a Quote</Link>
              </div>
            </aside>
          </div>
        </div>
      </article>
    </>
  );
}
