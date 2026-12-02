'use client';
import Link from 'next/link';
import { useState, useRef, useEffect } from 'react';
import { useRouter, usePathname } from 'next/navigation';
import RfqCartIndicator from './RfqCartIndicator';

// Main visible categories. Keep FPGA/CPLD first because it is the site's growth wedge.
const MAIN_CATEGORIES = [
  { name: 'FPGA/CPLD', href: '/fpga-sourcing', icon: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3"/><path d="M15 1v3"/><path d="M9 20v3"/><path d="M15 20v3"/><path d="M1 9h3"/><path d="M1 15h3"/><path d="M20 9h3"/><path d="M20 15h3"/></svg> },
  { name: 'Robotics', href: '/robotics-sourcing', icon: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 8V4"/><path d="M8 4h8"/><rect x="5" y="8" width="14" height="10" rx="2"/><path d="M9 13h.01"/><path d="M15 13h.01"/><path d="M8 18v2"/><path d="M16 18v2"/></svg> },
  { name: 'Embedded', slug: 'embedded', icon: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/></svg> },
  { name: 'Power', slug: 'power-management', icon: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg> },
  { name: 'Memory', slug: 'memory', icon: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><rect x="2" y="7" width="20" height="10" rx="2" ry="2"/><line x1="12" y1="7" x2="12" y2="17"/><line x1="7" y1="7" x2="7" y2="17"/><line x1="17" y1="7" x2="17" y2="17"/></svg> },
  { name: 'Analog', slug: 'analog', icon: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg> },
  { name: 'Logic', slug: 'logic', icon: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 4v16"/><path d="M8 8h8"/><path d="M8 12h8"/><path d="M8 16h8"/></svg> },
  { name: 'Interface', slug: 'interface', icon: <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M4 11a9 9 0 0 1 9 9"/><path d="M4 4a16 16 0 0 1 16 16"/><circle cx="5" cy="19" r="1"/></svg> },
];

// Additional categories in "More" dropdown
const MORE_CATEGORIES = [
  { name: 'Clock & Timing', slug: 'clock-timing' },
  { name: 'Audio, Video & Telecom', slug: 'audio-video-telecom' },
  { name: 'FPGAs', slug: 'fpgas' },
  { name: 'Microcontrollers', slug: 'microcontrollers' },
  { name: 'Voltage Regulators', slug: 'voltage-regulators' },
  { name: 'Data Converters', slug: 'data-converters' },
];

export default function Header() {
  const [query, setQuery] = useState('');
  const [moreOpen, setMoreOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const moreRef = useRef(null);
  const headerRef = useRef(null);
  const menuButtonRef = useRef(null);
  const router = useRouter();
  const pathname = usePathname();

  // Close dropdown on outside click
  useEffect(() => {
    const handleClick = (e) => {
      if (moreRef.current && !moreRef.current.contains(e.target)) {
        setMoreOpen(false);
      }
      if (headerRef.current && !headerRef.current.contains(e.target)) setMobileOpen(false);
    };
    const handleKey = (e) => {
      if (e.key === 'Escape') {
        setMoreOpen(false);
        setMobileOpen(false);
        if (menuButtonRef.current?.getAttribute('aria-expanded') === 'true') menuButtonRef.current.focus();
      }
    };
    document.addEventListener('pointerdown', handleClick);
    document.addEventListener('keydown', handleKey);
    return () => {
      document.removeEventListener('pointerdown', handleClick);
      document.removeEventListener('keydown', handleKey);
    };
  }, []);

  // Hide header on admin routes
  if (pathname?.startsWith('/admin')) return null;

  const handleSearch = (e) => {
    e.preventDefault();
    if (query.trim()) {
      setMobileOpen(false);
      router.push(`/search?q=${encodeURIComponent(query.trim())}`);
    }
  };

  return (
    <>
      <div className="top-trust-strip">
        <div className="top-trust-inner">
          <span>Hard-to-find, EOL, and shortage parts</span>
          <span>24h target RFQ response</span>
          <span>Inspection, traceability, and alternate sourcing</span>
        </div>
      </div>
      <header className="header" id="site-header" ref={headerRef}
        onClick={event => { if (event.target.closest('a')) setMobileOpen(false); }}>
        <div className="header-inner">
          <Link href="/" className="logo" id="logo-link">
            <div className="logo-icon">F</div>
            FPGA<span>Center</span>
          </Link>

          <form className="search-bar" onSubmit={handleSearch} action="/search" method="GET" role="search" id="header-search">
            <svg className="search-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <circle cx="11" cy="11" r="8" />
              <path d="M21 21l-4.35-4.35" />
            </svg>
            <input
              type="search"
              className="input"
              name="q"
              placeholder="Search XC6SLX, EP4CE, LCMXO, A3P..."
              aria-label="Search part numbers"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              id="search-input"
            />
            <button type="submit" className="search-btn" id="search-btn">Search</button>
          </form>

          <div className="header-actions">
            <Link href="/bom" className="header-action header-bom-link">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="17 8 12 3 7 8" />
                <line x1="12" y1="3" x2="12" y2="15" />
              </svg>
              <span>BOM</span>
            </Link>
            <RfqCartIndicator />
            <Link href="/rfq" className="btn btn-primary header-rfq-btn">
              Request Quote
            </Link>
            <button type="button" className="mobile-menu-toggle" ref={menuButtonRef}
              aria-label={mobileOpen ? 'Close navigation' : 'Open navigation'}
              aria-expanded={mobileOpen} aria-controls="mobile-navigation"
              onClick={() => setMobileOpen(open => !open)}>
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                {mobileOpen ? <path d="m6 6 12 12M6 18 18 6" /> : <path d="M4 6h16M4 12h16M4 18h16" />}
              </svg>
            </button>
          </div>
        </div>
        <nav id="mobile-navigation" className="mobile-navigation" aria-label="Mobile navigation" hidden={!mobileOpen}>
          <div className="mobile-navigation-grid">
            {[...MAIN_CATEGORIES, ...MORE_CATEGORIES].map(cat => (
              <Link key={cat.href || cat.slug} href={cat.href || `/category/${cat.slug}`}
                prefetch={false} onClick={() => setMobileOpen(false)}>{cat.name}</Link>
            ))}
          </div>
          <div className="mobile-navigation-tools">
            <Link href="/tools/fpga-part-number-decoder" onClick={() => setMobileOpen(false)}>Part Decoder</Link>
            <Link href="/blog" onClick={() => setMobileOpen(false)}>Technical Guides</Link>
            <Link href="/manufacturers" onClick={() => setMobileOpen(false)}>Brands</Link>
            <Link href="/category" onClick={() => setMobileOpen(false)}>All categories</Link>
            <Link href="/bom" onClick={() => setMobileOpen(false)}>Upload BOM</Link>
            <Link href="/rfq" className="btn btn-primary" onClick={() => setMobileOpen(false)}>Request quote</Link>
          </div>
        </nav>
      </header>

      <nav className="category-bar" id="category-nav" aria-label="Product categories">
        <div className="category-bar-inner">
          {MAIN_CATEGORIES.map((cat) => (
            <Link
              key={cat.href || cat.slug}
              href={cat.href || `/category/${cat.slug}`}
              prefetch={false}
              className="cat-link"
            >
              <span style={{ display: 'flex', alignItems: 'center' }}>{cat.icon}</span>
              {cat.name}
            </Link>
          ))}
          <Link href="/tools/fpga-part-number-decoder" className="cat-link">Decoder</Link>
          <Link href="/manufacturers" className="cat-link">Brands</Link>
          <Link href="/blog" className="cat-link">Guides</Link>

          {/* More dropdown */}
          <div className="cat-more-wrapper" ref={moreRef}>
            <button
              className="cat-link cat-more-btn"
              onClick={() => setMoreOpen(!moreOpen)}
              aria-expanded={moreOpen}
            >
              More
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5"
                style={{ transform: moreOpen ? 'rotate(180deg)' : 'none', transition: 'transform 0.2s' }}>
                <polyline points="6 9 12 15 18 9" />
              </svg>
            </button>
            <div className="cat-more-dropdown" hidden={!moreOpen} style={!moreOpen ? { display: 'none' } : undefined}>
              {MORE_CATEGORIES.map((cat) => (
                <Link
                  key={cat.slug}
                  href={`/category/${cat.slug}`}
                  prefetch={false}
                  className="cat-more-item"
                  onClick={() => setMoreOpen(false)}
                >
                  {cat.name}
                </Link>
              ))}
              <Link
                href="/category"
                className="cat-more-item cat-more-all"
                onClick={() => setMoreOpen(false)}
              >
                All Categories
              </Link>
            </div>
          </div>
        </div>
      </nav>
    </>
  );
}
