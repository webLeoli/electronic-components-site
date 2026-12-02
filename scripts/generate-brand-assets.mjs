import React from 'react';
import { ImageResponse } from 'next/og.js';
import fs from 'node:fs/promises';
import path from 'node:path';

const h = React.createElement;

function buildOgElement() {
  const stats = [
    { value: '717K+', label: 'Part Numbers' },
    { value: '320+', label: 'Manufacturers' },
    { value: '24h', label: 'Target RFQ Reply' },
  ];

  return h(
    'div',
    {
      style: {
        width: '100%',
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'flex-start',
        justifyContent: 'center',
        background: '#0B1426',
        padding: '60px 80px',
        position: 'relative',
        overflow: 'hidden',
      },
    },
    h('div', {
      style: {
        position: 'absolute',
        right: '-40px',
        top: '50%',
        transform: 'translateY(-50%)',
        width: '500px',
        height: '500px',
        borderRadius: '50%',
        background: 'radial-gradient(circle, rgba(59,130,246,0.15) 0%, rgba(59,130,246,0.03) 60%, transparent 80%)',
        display: 'flex',
      },
    }),
    h(
      'div',
      { style: { display: 'flex', alignItems: 'center', gap: '20px', marginBottom: '28px' } },
      h(
        'div',
        {
          style: {
            width: '64px',
            height: '64px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            background: 'linear-gradient(135deg, #FF6B00, #FF8533)',
            borderRadius: '16px',
          },
        },
        h('span', { style: { color: 'white', fontSize: 44, fontWeight: 900, fontFamily: 'sans-serif', lineHeight: 1 } }, 'F'),
      ),
      h(
        'span',
        { style: { color: '#E8EDF2', fontSize: 48, fontWeight: 900, fontFamily: 'sans-serif', letterSpacing: '-1px', display: 'flex' } },
        'FPGA',
        h('span', { style: { color: '#FF6B00' } }, 'Center'),
      ),
    ),
    h(
      'div',
      {
        style: {
          color: '#FFFFFF',
          fontSize: 52,
          fontWeight: 800,
          fontFamily: 'sans-serif',
          lineHeight: 1.15,
          maxWidth: '680px',
          marginBottom: '24px',
          display: 'flex',
          flexWrap: 'wrap',
        },
      },
      'Hard-to-Find & Obsolete\u00A0',
      h('span', { style: { color: '#3B82F6' } }, 'Electronic Components'),
    ),
    h(
      'div',
      {
        style: {
          color: '#94A3B8',
          fontSize: 24,
          fontFamily: 'sans-serif',
          maxWidth: '760px',
          marginBottom: '44px',
          lineHeight: 1.5,
        },
      },
      'IDEA-STD-1010-aligned inspection · Flexible quantity · Global shipping',
    ),
    h(
      'div',
      { style: { display: 'flex', gap: '48px' } },
      ...stats.map(stat =>
        h(
          'div',
          { key: stat.label, style: { display: 'flex', flexDirection: 'column', gap: '4px' } },
          h('span', { style: { color: '#FF6B00', fontSize: 32, fontWeight: 800, fontFamily: 'sans-serif' } }, stat.value),
          h('span', { style: { color: '#94A3B8', fontSize: 16, fontFamily: 'sans-serif' } }, stat.label),
        ),
      ),
    ),
    h('div', {
      style: {
        position: 'absolute',
        bottom: 0,
        left: 0,
        right: 0,
        height: '4px',
        background: 'linear-gradient(90deg, #FF6B00, #3B82F6, #FF6B00)',
        display: 'flex',
      },
    }),
  );
}

function buildIconElement(sizePx) {
  const radius = Math.round((sizePx * 120) / 512);
  const fontSize = Math.round((sizePx * 360) / 512);
  return h(
    'div',
    {
      style: {
        width: '100%',
        height: '100%',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'linear-gradient(135deg, #FF6B00, #FF8533)',
        borderRadius: `${radius}px`,
      },
    },
    h('div', { style: { color: 'white', fontSize, fontWeight: 900, fontFamily: 'sans-serif' } }, 'F'),
  );
}

async function renderPng(element, width, height, outPath) {
  const res = new ImageResponse(element, { width, height });
  const buf = Buffer.from(await res.arrayBuffer());
  // Verify PNG signature & IHDR dimensions
  if (buf.subarray(0, 8).toString('hex') !== '89504e470d0a1a0a') {
    throw new Error(`Invalid PNG output for ${outPath}`);
  }
  const actualW = buf.readUInt32BE(16);
  const actualH = buf.readUInt32BE(20);
  if (actualW !== width || actualH !== height) {
    throw new Error(`Unexpected dimensions ${actualW}x${actualH} for ${outPath}`);
  }
  await fs.writeFile(outPath, buf);
  return { outPath, bytes: buf.length, width: actualW, height: actualH };
}

const out = await Promise.all([
  renderPng(buildOgElement(), 1200, 630, path.resolve('public/og-image.png')),
  renderPng(buildIconElement(192), 192, 192, path.resolve('public/icon-192.png')),
  renderPng(buildIconElement(512), 512, 512, path.resolve('public/icon-512.png')),
]);
console.log(JSON.stringify(out, null, 2));
