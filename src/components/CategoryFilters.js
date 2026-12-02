'use client';

import { useId, useState } from 'react';

export default function CategoryFilters({ children }) {
  const [open, setOpen] = useState(false);
  const contentId = useId();

  return <aside className="category-sidebar">
    <button type="button" className="category-filter-toggle" aria-expanded={open}
      aria-controls={contentId} onClick={() => setOpen(value => !value)}>
      <span>Categories &amp; filters</span>
      <span aria-hidden="true">{open ? '−' : '+'}</span>
    </button>
    <div id={contentId} className="category-filter-content" data-open={open}>
      {children}
    </div>
  </aside>;
}
