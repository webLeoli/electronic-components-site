'use client';

/**
 * Quantity + inline quick-RFQ actions for the product sidebar.
 *
 * Eliminates the extra page-redirect barrier for single-part buyers while
 * preserving the multi-line inquiry cart and full BOM upload workflow.
 */

import { useState, useEffect, useRef } from 'react';
import Link from 'next/link';
import AddToRfqButton from '@/components/AddToRfqButton';
import { getTrackingData, resetBehaviorData } from '@/lib/tracker';
import { trackAcceptedLead } from '@/lib/lead-analytics';

export default function ProductQuantityActions({ partNumber, manufacturer = '', moq = 1 }) {
  const minQty = Math.max(1, Number(moq) || 1);
  const [qty, setQty] = useState(String(minQty));
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [note, setNote] = useState('');
  const [honeypot, setHoneypot] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState('');
  const loadTimeRef = useRef(0);
  const inFlight = useRef(false);

  useEffect(() => {
    loadTimeRef.current = Date.now();
  }, []);

  const parsed = Number.parseInt(qty, 10);
  const effectiveQty = Number.isFinite(parsed) && parsed >= 1 ? parsed : minQty;
  const rfqHref = `/rfq?part=${encodeURIComponent(partNumber)}&qty=${effectiveQty}${manufacturer ? `&manufacturer=${encodeURIComponent(manufacturer)}` : ''}`;

  const handleQuickSubmit = async (e) => {
    e.preventDefault();
    if (inFlight.current || submitting) return;
    setError('');
    setSubmitting(true);
    inFlight.current = true;

    try {
      const trackingPayload = getTrackingData();
      const res = await fetch('/api/rfq', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: name.trim(),
          email: email.trim(),
          message: note.trim(),
          parts: [{ partNumber, manufacturer, qty: effectiveQty, targetPrice: '' }],
          website: honeypot,
          _loadTime: String(loadTimeRef.current),
          _tracking: trackingPayload,
        }),
      });
      const data = await res.json();
      if (res.ok && data.success === true) {
        trackAcceptedLead(data, { lineCount: 1, hasBom: false, entry: 'product_inline' });
        resetBehaviorData();
        setSubmitted(true);
      } else {
        setError(data.error || 'Could not submit request. Please try again.');
      }
    } catch {
      setError('Network error. Please try again or use the full RFQ page.');
    } finally {
      inFlight.current = false;
      setSubmitting(false);
    }
  };

  if (submitted) {
    return (
      <div style={{ padding: 'var(--space-md)', borderRadius: '8px', background: 'rgba(16, 185, 129, 0.08)', border: '1px solid rgba(16, 185, 129, 0.3)', textAlign: 'center' }}>
        <div style={{ fontWeight: 700, marginBottom: '6px', color: 'var(--color-text-primary)' }}>
          Quote Request Received
        </div>
        <p style={{ fontSize: '13px', color: 'var(--color-text-secondary)', lineHeight: 1.6, marginBottom: 'var(--space-md)' }}>
          We received your inquiry for <strong>{partNumber}</strong> (Qty: {effectiveQty}) and will reply within 24 hours.
        </p>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => { setSubmitted(false); setNote(''); }}
        >
          Send Another Inquiry
        </button>
      </div>
    );
  }

  return (
    <form onSubmit={handleQuickSubmit}>
      <div style={{ position: 'absolute', left: '-9999px', opacity: 0, height: 0 }} aria-hidden="true">
        <input type="text" name="website" tabIndex={-1} autoComplete="off" value={honeypot} onChange={(e) => setHoneypot(e.target.value)} />
      </div>

      {error && (
        <div style={{ fontSize: '12px', color: 'var(--color-danger)', marginBottom: 'var(--space-sm)' }}>
          {error}
        </div>
      )}

      <div style={{ marginBottom: 'var(--space-sm)' }}>
        <label
          htmlFor="qty-input"
          style={{ fontSize: '12px', fontWeight: 600, color: 'var(--color-text-secondary)', display: 'block', marginBottom: '4px' }}
        >
          Quantity *
        </label>
        <input
          type="number"
          className="input"
          id="qty-input"
          min={minQty}
          value={qty}
          onChange={(e) => setQty(e.target.value)}
          onBlur={() => { if (!Number.isFinite(parsed) || parsed < 1) setQty(String(minQty)); }}
          required
        />
      </div>

      <div style={{ marginBottom: 'var(--space-sm)' }}>
        <label
          htmlFor="quick-rfq-name"
          style={{ fontSize: '12px', fontWeight: 600, color: 'var(--color-text-secondary)', display: 'block', marginBottom: '4px' }}
        >
          Your Name *
        </label>
        <input
          type="text"
          className="input"
          id="quick-rfq-name"
          placeholder="Name or company"
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
        />
      </div>

      <div style={{ marginBottom: 'var(--space-sm)' }}>
        <label
          htmlFor="quick-rfq-email"
          style={{ fontSize: '12px', fontWeight: 600, color: 'var(--color-text-secondary)', display: 'block', marginBottom: '4px' }}
        >
          Work Email *
        </label>
        <input
          type="email"
          className="input"
          id="quick-rfq-email"
          placeholder="you@company.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
      </div>

      <div style={{ marginBottom: 'var(--space-md)' }}>
        <label
          htmlFor="quick-rfq-note"
          style={{ fontSize: '12px', fontWeight: 600, color: 'var(--color-text-secondary)', display: 'block', marginBottom: '4px' }}
        >
          Date Code / Target Price (Optional)
        </label>
        <input
          type="text"
          className="input"
          id="quick-rfq-note"
          placeholder="e.g. DC 22+, lead-free, urgent"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)' }}>
        <button type="submit" className="btn btn-primary btn-lg" style={{ width: '100%' }} id="rfq-btn" disabled={submitting}>
          {submitting ? 'Submitting...' : 'Verify Stock & Date Code'}
        </button>
        <AddToRfqButton
          partNumber={partNumber}
          manufacturer={manufacturer}
          qty={effectiveQty}
        />
        <Link
          href={rfqHref}
          rel="nofollow"
          style={{ fontSize: '12px', textAlign: 'center', color: 'var(--color-text-muted)', marginTop: '2px' }}
        >
          Multi-line RFQ or Upload BOM →
        </Link>
      </div>
    </form>
  );
}
