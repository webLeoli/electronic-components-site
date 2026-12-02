'use client';

import { useEffect, useRef } from 'react';

// Fire-and-forget view-count beacon for blog articles. Lives in a client
// component so the article page itself stays fully static/ISR-cacheable —
// the server render must not touch request headers or write to the DB.
export default function BlogViewPing({ slug }) {
  const sent = useRef(false);

  useEffect(() => {
    if (!slug || sent.current) return;
    sent.current = true;

    // Crawlers that execute JS (Googlebot WRS) identify themselves in the UA.
    if (/bot|crawl|spider|slurp|headless|lighthouse/i.test(navigator.userAgent || '')) return;

    const body = JSON.stringify({ slug });
    try {
      if (navigator.sendBeacon) {
        navigator.sendBeacon('/api/blog/view', new Blob([body], { type: 'application/json' }));
      } else {
        fetch('/api/blog/view', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body,
          keepalive: true,
        }).catch(() => {});
      }
    } catch {}
  }, [slug]);

  return null;
}
