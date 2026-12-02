/**
 * FPGA/CPLD part-number decoder — pure string parsing, no data fetches.
 *
 * Powers /tools/fpga-part-number-decoder, SSR product ordering-code breakdowns,
 * and base-device matrix grouping. Decoding is deliberately conservative: every
 * rule states only what the vendor ordering guides document for the covered
 * families, and unrecognized strings return null (or a clearly marked partial
 * family hint) rather than guessing.
 *
 * Returned shape:
 *   {
 *     vendor, family, seriesSlug, basePart,
 *     segments: [{ part, label, meaning }],
 *     notes: [string],
 *     normalized,
 *     partial,
 *   }
 * or null when nothing matched.
 */

const XILINX_7_FAMILIES = {
  S: { name: 'Spartan-7', note: 'no serial transceivers in this family' },
  A: { name: 'Artix-7', note: null },
  K: { name: 'Kintex-7', note: null },
  V: { name: 'Virtex-7', note: null },
  Z: { name: 'Zynq-7000 (SoC: ARM + FPGA fabric)', note: null },
};

const XILINX_TEMP = {
  C: 'Commercial temperature grade',
  I: 'Industrial temperature grade',
  E: 'Extended temperature grade',
  Q: 'Defense-grade temperature range',
  M: 'Military temperature range',
  N: 'Industrial temperature range',
};

const XILINX_PREFIX = {
  XC: 'Commercial product line',
  XA: 'Automotive (AEC-Q100 qualified) product line',
  XQ: 'Defense-grade product line',
};

const ALTERA_TEMP = {
  C: 'Commercial temperature grade',
  I: 'Industrial temperature grade',
  A: 'Automotive temperature grade',
  E: 'Extended temperature grade',
  M: 'Military temperature grade',
};

const ALTERA_PKG = {
  E: 'EQFP package family',
  T: 'TQFP package family',
  Q: 'PQFP package family',
  F: 'FineLine BGA package family',
  H: 'Hybrid FineLine BGA package family',
  U: 'UBGA package family',
  M: 'MBGA package family',
  C: 'FBGA package family',
  B: 'BGA package family',
  G: 'PGA/BGA package family',
  L: 'PLCC package family',
  V: 'VQFP package family',
};

const LATTICE_TEMP = {
  C: 'Commercial temperature grade',
  I: 'Industrial temperature grade',
  E: 'Extended/automotive temperature grade',
  A: 'Automotive temperature grade',
};

const MICROCHIP_TEMP = {
  C: 'Commercial temperature grade',
  I: 'Industrial temperature grade',
  E: 'Extended temperature grade',
  M: 'Military temperature grade',
  A: 'Automotive temperature grade',
  T: 'Extended industrial/automotive temperature grade',
};

function seg(part, label, meaning) {
  return { part, label, meaning };
}

function stripPackingSuffix(pn) {
  return pn
    .replace(/(?:\/T&R|T&R|\/TR|-TR|-REEL|#PBF|\/NOPB|-ND)$/i, '')
    .trim();
}

function decodeXilinx7(pn) {
  const m = /^(XC|XA|XQ)7(S|A|K|V|Z)(\d{2,4})(T)?-(\d)(L)?([A-Z]{2,3})(\d{2,4})(C|I|E|Q)?(ES\d?)?$/.exec(pn);
  if (!m) return null;
  const [, prefix, fam, size, t, speed, lowV, pkg, pins, temp, es] = m;
  const family = XILINX_7_FAMILIES[fam];
  const basePart = `${prefix}7${fam}${size}${t || ''}`;
  const segments = [
    seg(prefix, 'Product line', XILINX_PREFIX[prefix]),
    seg('7', 'Series', '7-series (28 nm generation)'),
    seg(fam, 'Family', family.name),
    seg(size + (t || ''), 'Capacity designator', `Approximate logic-cell class "${size}"${t ? '; T = serial transceivers on the die' : ''}`),
    seg(`-${speed}${lowV || ''}`, 'Speed grade', `Speed grade ${speed}${lowV ? 'L (low-voltage bin)' : ''} — on Xilinx FPGAs a HIGHER number is faster`),
    seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} pins/balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`),
  ];
  if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
  if (es) segments.push(seg(es, 'Engineering sample', 'NOT production silicon — do not accept against a production order'));
  const notes = [];
  if (family.note) notes.push(`${family.name}: ${family.note}.`);
  if (!temp) notes.push('No temperature grade suffix found — a complete orderable part number ends in C, I, E or Q.');
  return { vendor: 'Xilinx (AMD)', family: family.name, seriesSlug: 'xilinx-7-series', basePart, segments, notes };
}

function decodeXilinxSpartan6(pn) {
  const m = /^(XC|XA|XQ)6S(LX)(\d{1,3})(T)?-(\d)(L)?([A-Z]{2,3})(\d{2,4})(C|I|Q)?(ES\d?)?$/.exec(pn);
  if (!m) return null;
  const [, prefix, lx, size, t, speed, lowV, pkg, pins, temp, es] = m;
  const basePart = `${prefix}6S${lx}${size}${t || ''}`;
  const segments = [
    seg(prefix, 'Product line', XILINX_PREFIX[prefix]),
    seg('6S', 'Series', 'Spartan-6 (45 nm generation)'),
    seg(lx + size + (t || ''), 'Device', `Spartan-6 LX${size}${t ? 'T — with serial transceivers' : ' — no transceivers'}`),
    seg(`-${speed}${lowV || ''}`, 'Speed grade', `Speed grade ${speed}${lowV ? 'L (low-power bin)' : ''} — higher is faster`),
    seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} pins/balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`),
  ];
  if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
  if (es) segments.push(seg(es, 'Engineering sample', 'NOT production silicon'));
  const notes = ['Spartan-6 is a legacy family with tightening supply — not the same architecture as Spartan-7.'];
  return { vendor: 'Xilinx (AMD)', family: 'Spartan-6', seriesSlug: 'xilinx-spartan-6', basePart, segments, notes };
}

function decodeXilinxSpartan3(pn) {
  const m = /^(XC|XA|XQ)3S(D)?(\d{2,4})(AN|E|A)?-(\d)(L)?([A-Z]{2,3})(\d{2,4})(C|I|Q)?(ES\d?)?$/.exec(pn);
  if (!m) return null;
  const [, prefix, dsp, size, sub, speed, lowV, pkg, pins, temp, es] = m;
  const famName = dsp ? 'Spartan-3A DSP' : sub ? `Spartan-3${sub}` : 'Spartan-3';
  const basePart = `${prefix}3S${dsp || ''}${size}${sub || ''}`;
  const segments = [
    seg(prefix, 'Product line', XILINX_PREFIX[prefix]),
    seg(basePart, 'Device', `${famName} FPGA, density class ${size}`),
    seg(`-${speed}${lowV || ''}`, 'Speed grade', `Speed grade ${speed}${lowV ? 'L (low-power bin)' : ''} — on Spartan-3 a HIGHER number is faster`),
    seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} pins/balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`),
  ];
  if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
  if (es) segments.push(seg(es, 'Engineering sample', 'NOT production silicon'));
  const notes = ['Spartan-3 family is discontinued — supply is last-time-buy stock and aftermarket only.'];
  return { vendor: 'Xilinx (AMD)', family: famName, seriesSlug: 'xilinx-spartan-3', basePart, segments, notes };
}

function decodeXilinxSpartan2(pn) {
  const m = /^(XC|XQ)2S(\d{2,3})(E)?-(\d)([A-Z]{2,3})(\d{2,3})(C|I)?$/.exec(pn);
  if (!m) return null;
  const [, prefix, size, sub, speed, pkg, pins, temp] = m;
  const famName = sub ? 'Spartan-IIE' : 'Spartan-II';
  const basePart = `${prefix}2S${size}${sub || ''}`;
  const segments = [
    seg(prefix, 'Product line', XILINX_PREFIX[prefix]),
    seg(basePart, 'Device', `${famName} FPGA, system-gate class ${size}K`),
    seg(`-${speed}`, 'Speed grade', `Speed grade ${speed} — higher is faster`),
    seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} pins/balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`),
  ];
  if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
  return {
    vendor: 'Xilinx (AMD)',
    family: famName,
    seriesSlug: 'xilinx-spartan-3',
    basePart,
    segments,
    notes: [`${famName} is discontinued — aftermarket supply only.`],
  };
}

function decodeXilinxVirtexLegacy(pn) {
  // Virtex-5 & Virtex-6: XC5VLX85-1FFG676CES, XC6VLX240T-1FFG1156I
  let m = /^(XC|XQ)(5|6)V(LX|SX|FX|TX|HX|CX)(\d{2,3})(T)?-(\d)(L)?([A-Z]{2,3})(\d{3,4})(C|I|M)?(ES\d?)?$/.exec(pn);
  if (m) {
    const [, prefix, gen, sub, size, t, speed, lowV, pkg, pins, temp, es] = m;
    const famName = `Virtex-${gen} ${sub}${t || ''}`;
    const basePart = `${prefix}${gen}V${sub}${size}${t || ''}`;
    const segments = [
      seg(prefix, 'Product line', XILINX_PREFIX[prefix]),
      seg(basePart, 'Device', `${famName} FPGA, logic class ${size}`),
      seg(`-${speed}${lowV || ''}`, 'Speed grade', `Speed grade ${speed}${lowV ? 'L (low-voltage)' : ''} — higher is faster`),
      seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`),
    ];
    if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
    if (es) segments.push(seg(es, 'Engineering sample', 'NOT production silicon'));
    return {
      vendor: 'Xilinx (AMD)',
      family: `Virtex-${gen}`,
      seriesSlug: 'xilinx-virtex-legacy',
      basePart,
      segments,
      notes: [`Virtex-${gen} is a legacy/discontinued family — verify lot provenance and date code before ordering.`],
    };
  }

  // Virtex-4: XC4VLX60-10FFG668I
  m = /^(XC|XQ)4V(LX|SX|FX)(\d{2,3})-(\d{2})([A-Z]{2,3})(\d{3,4})(C|I|M)?(ES\d?)?$/.exec(pn);
  if (m) {
    const [, prefix, sub, size, speed, pkg, pins, temp, es] = m;
    const basePart = `${prefix}4V${sub}${size}`;
    const segments = [
      seg(prefix, 'Product line', XILINX_PREFIX[prefix]),
      seg(basePart, 'Device', `Virtex-4 ${sub} FPGA, logic class ${size}`),
      seg(`-${speed}`, 'Speed grade', `Speed grade ${speed} — on Virtex-4 a HIGHER number is faster`),
      seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`),
    ];
    if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
    if (es) segments.push(seg(es, 'Engineering sample', 'NOT production silicon'));
    return {
      vendor: 'Xilinx (AMD)',
      family: 'Virtex-4',
      seriesSlug: 'xilinx-virtex-legacy',
      basePart,
      segments,
      notes: ['Virtex-4 is discontinued — supply is aftermarket only.'],
    };
  }

  // Virtex-II / Virtex-II Pro / Virtex / Virtex-E: XC2V3000-6FFG1152C, XC2VP40-5FG676I, XCV300E-6FG456I
  m = /^(XC|XQ)(2VP|2V|V)(\d{2,4})(E|X)?-(\d)([A-Z]{2,3})(\d{2,4})(C|I|M|N)?(ES\d?)?$/.exec(pn);
  if (m) {
    const [, prefix, gen, size, sub, speed, pkg, pins, temp, es] = m;
    const famMap = { '2VP': 'Virtex-II Pro', '2V': 'Virtex-II', V: sub === 'E' ? 'Virtex-E' : 'Virtex' };
    const famName = famMap[gen];
    const basePart = `${prefix}${gen}${size}${sub || ''}`;
    const segments = [
      seg(prefix, 'Product line', XILINX_PREFIX[prefix]),
      seg(basePart, 'Device', `${famName} FPGA, density designator ${size}`),
      seg(`-${speed}`, 'Speed grade', `Speed grade ${speed} — higher is faster`),
      seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} pins/balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`),
    ];
    if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
    if (es) segments.push(seg(es, 'Engineering sample', 'NOT production silicon'));
    return {
      vendor: 'Xilinx (AMD)',
      family: famName,
      seriesSlug: 'xilinx-virtex-legacy',
      basePart,
      segments,
      notes: [`${famName} is discontinued — verify lot history and ESD/MSL storage condition.`],
    };
  }

  return null;
}

function decodeXilinxXC4000(pn) {
  const m = /^(XC|XQ)40(\d{2,3})(E|EX|XL|XLA|XV)?-(\d{1,2})([A-Z]{2,3})(\d{2,3})(C|I|M)?$/.exec(pn);
  if (!m) return null;
  const [, prefix, size, variant, speed, pkg, pins, temp] = m;
  const famName = `XC4000${variant || ''}`;
  const basePart = `${prefix}40${size}${variant || ''}`;
  const segments = [
    seg(basePart, 'Device', `${famName} legacy FPGA, density class ${size}`),
    seg(`-${speed}`, 'Speed grade', `Speed grade ${speed} — on XC4000 a LOWER number is faster (opposite of modern Xilinx FPGAs)`),
    seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} pins/balls`),
  ];
  if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
  return {
    vendor: 'Xilinx (AMD)',
    family: famName,
    seriesSlug: 'xilinx-spartan-3',
    basePart,
    segments,
    notes: ['XC4000 series is discontinued — supply is aftermarket/sustaining inventory only.'],
  };
}

function decodeXilinxUltraScale(pn) {
  // Supports XCKU/XCVU/XCAU and Zynq UltraScale+ (XCZU3CG-L1UBVA530I, XCZU48DR-L1FSVE1156I)
  const m = /^(XC|XA|XQ)(KU|VU|ZU|AU)(\d{1,3})(P|CG|EG|EV|DR)?-?(L)?(\d)([A-Z]{2,4})(\d{3,4})(C|I|E|Q)?(ES\d?)?$/.exec(pn);
  if (!m) return null;
  const [, prefix, fam, size, variant, lowV, speed, pkg, pins, temp, es] = m;
  const famNames = {
    KU: 'Kintex UltraScale',
    VU: 'Virtex UltraScale',
    ZU: 'Zynq UltraScale+',
    AU: 'Artix UltraScale+',
  };
  const isPlus = variant === 'P' || fam === 'ZU' || fam === 'AU';
  const famLabel = famNames[fam] + (variant === 'P' && !famNames[fam].endsWith('+') ? '+' : '');
  const basePart = `${prefix}${fam}${size}${variant || ''}`;
  const variantMeaning = {
    CG: 'Dual-core Cortex-A53 MPSoC',
    EG: 'Quad-core Cortex-A53 + GPU MPSoC',
    EV: 'Quad-core Cortex-A53 + GPU + Video Codec MPSoC',
    DR: 'RFSoC (integrated RF-ADC/RF-DAC)',
    P: 'UltraScale+ (16 nm FinFET)',
  }[variant];
  const segments = [
    seg(prefix, 'Product line', XILINX_PREFIX[prefix]),
    seg(`${fam}${size}${variant || ''}`, 'Device', `${famLabel}${variantMeaning ? ` — ${variantMeaning}` : `, size class ${size}`}`),
    seg(`-${lowV || ''}${speed}`, 'Speed grade', `Speed grade ${speed}${lowV ? 'L (low-voltage bin)' : ''} — higher is faster`),
    seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} balls — verify footprint and bank options in the UltraScale${isPlus ? '+' : ''} ordering guide`),
  ];
  if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
  if (es) segments.push(seg(es, 'Engineering sample', 'NOT production silicon'));
  return { vendor: 'Xilinx (AMD)', family: famLabel, seriesSlug: 'xilinx-7-series', basePart, segments, notes: [] };
}

function decodeXilinxXC9500(pn) {
  const m = /^XC95(\d{2,3})(XL|XV)?-(\d{1,2})([A-Z]{2,3})(\d{2,3})(C|I)?$/.exec(pn);
  if (!m) return null;
  const [, macro, variant, delay, pkg, pins, temp] = m;
  const basePart = `XC95${macro}${variant || ''}`;
  const segments = [
    seg(basePart, 'Device', `XC9500${variant || ''} CPLD, ${parseInt(macro, 10)} macrocells${variant === 'XL' ? ' (3.3 V)' : variant === 'XV' ? ' (2.5 V)' : ' (5 V)'}`),
    seg(`-${delay}`, 'Speed', `${delay} ns propagation delay — on XC9500 CPLDs a LOWER number is faster (opposite of Xilinx FPGAs)`),
    seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} pins${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`),
  ];
  if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
  const notes = ['The entire XC9500/XL/XV product line is discontinued — supply is aftermarket only.'];
  return { vendor: 'Xilinx (AMD)', family: 'XC9500 CPLD', seriesSlug: null, basePart, segments, notes };
}

function decodeXilinxCoolRunner(pn) {
  // CoolRunner-II (XC2C) & CoolRunner XPLA3 (XCR3)
  const m = /^(XC2C|XCR3)(\d{2,3})(A|XL)?-(\d{1,2})([A-Z]{2,3})(\d{2,3})(C|I|Q)?$/.exec(pn);
  if (!m) return null;
  const [, prefix, macro, variant, delay, pkg, pins, temp] = m;
  const famName = prefix === 'XC2C' ? 'CoolRunner-II CPLD' : 'CoolRunner XPLA3 CPLD';
  const basePart = `${prefix}${macro}${variant || ''}`;
  const segments = [
    seg(basePart, 'Device', `${famName}, ${parseInt(macro, 10)} macrocells`),
    seg(`-${delay}`, 'Speed', `${delay} ns pin-to-pin delay — LOWER is faster`),
    seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} pins/balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`),
  ];
  if (temp) segments.push(seg(temp, 'Temperature grade', XILINX_TEMP[temp]));
  return {
    vendor: 'Xilinx (AMD)',
    family: famName,
    seriesSlug: null,
    basePart,
    segments,
    notes: [`${famName} is NRND/discontinued — confirm exact package suffix and supply provenance.`],
  };
}

const ROMAN = { 1: 'I', 2: 'II', 3: 'III', 4: 'IV' };

function decodeAlteraEP(pn) {
  // Covers Cyclone I-IV, Stratix I-IV (incl. SL/SE/SGX with optional transceiver
  // code letter like NF45/KF43/EF29 and 4-digit pin counts like F1152), Arria I-II GX.
  const m = /^EP([1-4])(CE|CGX|C|SL|SE|SGX|S|AGX)(\d{1,3})([A-Z])?([EFHTQUMCB])(\d{1,4})(C|I|A)(\d)([NG])?(ES)?$/.exec(pn);
  if (!m) return null;
  const [, gen, fam, size, xcvrCode, pkgL, pkgN, temp, speed, leadfree, es] = m;
  const roman = ROMAN[parseInt(gen, 10)];
  const famNames = {
    C: `Cyclone ${roman}`,
    CE: `Cyclone ${roman} E`,
    CGX: `Cyclone ${roman} GX (with transceivers)`,
    S: `Stratix ${roman}`,
    SL: `Stratix ${roman} L`,
    SE: `Stratix ${roman} E`,
    SGX: `Stratix ${roman} GX`,
    AGX: `Arria ${roman} GX`,
  };
  const famName = famNames[fam] || `EP${gen}${fam}`;
  const basePart = `EP${gen}${fam}${size}`;
  const pkgNum = parseInt(pkgN, 10);
  const pkgMeaning = pkgNum >= 48
    ? `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${pkgNum} pins/balls`
    : `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${pkgNum}×${pkgNum} mm body — digits are the BODY SIZE, not the pin count; ball count comes from the ordering guide`;
  const segments = [
    seg(`EP${gen}${fam}`, 'Family', famName),
    seg(size, 'Capacity', `Device density designator ${size} (approx. ${parseInt(size, 10)}K logic elements)`),
  ];
  if (xcvrCode) {
    segments.push(seg(xcvrCode, 'Transceiver / I/O variant', `Package/transceiver count code "${xcvrCode}" — verify channel count in the ${famName} ordering guide`));
  }
  segments.push(
    seg(pkgL + pkgN, 'Package', pkgMeaning),
    seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
    seg(speed, 'Speed grade', `Speed grade ${speed} — on Altera a LOWER number is faster (inverted vs Xilinx)`),
  );
  if (leadfree) {
    segments.push(seg(leadfree, 'Lead-free', 'RoHS-compliant lead-free package'));
  }
  if (es) segments.push(seg('ES', 'Engineering sample', 'NOT production silicon'));
  const notes = [];
  if (parseInt(gen, 10) <= 3 || fam.startsWith('S') || fam === 'AGX') {
    notes.push(`${famName} is legacy/discontinued — supply is last-time-buy stock and aftermarket only.`);
  }
  const seriesSlug = fam.startsWith('C') ? 'altera-cyclone' : null;
  return { vendor: 'Altera (Intel)', family: famName, seriesSlug, basePart, segments, notes };
}

function decodeAltera5Series(pn) {
  // Stratix V: 5SGXMA5N2F40C1N, 5SGXEA7K2F40C2LG, 5SGSMD3H2F35C2LN
  let m = /^5S(GX|GS|GT|SE)(MA|MB|EA|EB|MD|ED|E|A|B)?(\d{1,2})([A-Z]\d)([FH])(\d{2})(C|I)(\d)(L)?(W)?([NG])?(ES)?$/.exec(pn);
  if (m) {
    const [, sub, variant, density, xcvr, pkgL, bodyMm, temp, speed, lowPow, wOpt, leadfree, es] = m;
    const subNames = { GX: 'Stratix V GX', GS: 'Stratix V GS', GT: 'Stratix V GT', SE: 'Stratix V E' };
    const famName = subNames[sub] || 'Stratix V';
    const basePart = `5S${sub}${variant || ''}${density}`;
    const segments = [
      seg(basePart, 'Device', `${famName} FPGA, density code ${density}`),
      seg(xcvr, 'Transceiver / I/O grade', `Transceiver count & speed-grade code "${xcvr}"`),
      seg(pkgL + bodyMm, 'Package', `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${bodyMm}×${bodyMm} mm body`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(speed + (lowPow || ''), 'Speed grade', `Core speed grade ${speed}${lowPow ? 'L (low-power)' : ''} — lower is faster`),
    ];
    if (wOpt) segments.push(seg(wOpt, 'Option', 'Special option code W — verify against Intel ordering guide'));
    if (leadfree) {
      segments.push(seg(leadfree, 'RoHS / Solder', leadfree === 'G' ? 'Fully lead-free (RoHS 6/6, bumps and solder balls)' : 'RoHS-compliant package (verify first-level bump status in Intel PDN2007/PDN2009)'));
    }
    if (es) segments.push(seg('ES', 'Engineering sample', 'NOT production silicon'));
    return {
      vendor: 'Altera (Intel)',
      family: famName,
      seriesSlug: null,
      basePart,
      segments,
      notes: ['Stratix V is obsolete/discontinued — confirm exact PDN status and leaded vs lead-free solder reflow requirements.'],
    };
  }

  // Cyclone V: 5CEFA9U19I7N, 5CGXFC5C6F27C6N, 5CSEBA6U23I7N
  m = /^5C(E|GX|GT|SE|SX)([A-Z]{1,3})(\d)([A-Z]\d)?([FUMB])(\d{2})(C|I|A)(\d)(L)?([NG])?(ES)?$/.exec(pn);
  if (m) {
    const [, sub, variant, density, xcvr, pkgL, bodyMm, temp, speed, lowPow, leadfree, es] = m;
    const subNames = { E: 'Cyclone V E', GX: 'Cyclone V GX', GT: 'Cyclone V GT', SE: 'Cyclone V SE (SoC)', SX: 'Cyclone V SX (SoC)' };
    const famName = subNames[sub] || 'Cyclone V';
    const basePart = `5C${sub}${variant}${density}`;
    const segments = [
      seg(basePart, 'Device', `${famName} FPGA, density code ${density}`),
    ];
    if (xcvr) segments.push(seg(xcvr, 'Transceiver code', `Transceiver/I/O option "${xcvr}"`));
    segments.push(
      seg(pkgL + bodyMm, 'Package', `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${bodyMm}×${bodyMm} mm body`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(speed + (lowPow || ''), 'Speed grade', `Speed grade ${speed}${lowPow ? 'L (low-power)' : ''} — lower is faster`),
    );
    if (leadfree) segments.push(seg(leadfree, 'Lead-free', 'RoHS-compliant lead-free package'));
    if (es) segments.push(seg('ES', 'Engineering sample', 'NOT production silicon'));
    return { vendor: 'Altera (Intel)', family: famName, seriesSlug: 'altera-cyclone', basePart, segments, notes: [] };
  }

  // MAX V CPLD: 5M80ZE64I5N, 5M570ZT100I5N
  m = /^5M(\d{2,4})(Z)?([ETFMU])(\d{2,3})(C|I|A)(\d)(N)?$/.exec(pn);
  if (m) {
    const [, les, zOpt, pkgL, pins, temp, speed, leadfree] = m;
    const basePart = `5M${les}${zOpt || ''}`;
    const segments = [
      seg(basePart, 'Device', `MAX V CPLD, ${parseInt(les, 10)} logic elements`),
      seg(pkgL + pins, 'Package', `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${parseInt(pins, 10)} pins/balls`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(speed, 'Speed grade', `Speed grade ${speed} — lower is faster`),
    ];
    if (leadfree) segments.push(seg('N', 'Lead-free', 'RoHS-compliant lead-free package'));
    return { vendor: 'Altera (Intel)', family: 'MAX V', seriesSlug: 'altera-max-cpld', basePart, segments, notes: [] };
  }

  return null;
}

function decodeAltera10Series(pn) {
  // Arria 10: 10AX090S2F45E1SG, 10AS066K2F40I1HG
  let m = /^10A(X|S)(\d{3})([A-Z]\d)([A-Z])(\d{2})(E|I)(\d)([HSL])([G])?(ES\d?)?$/.exec(pn);
  if (m) {
    const [, sub, density, xcvr, pkgL, bodyMm, temp, speed, power, leadfree, es] = m;
    const famName = sub === 'S' ? 'Arria 10 SX (SoC)' : 'Arria 10 GX';
    const basePart = `10A${sub}${density}`;
    const powerMap = { H: 'High-performance / standard power', S: 'Standard power', L: 'Low-power bin' };
    const segments = [
      seg(basePart, 'Device', `${famName} FPGA, approx. ${parseInt(density, 10) * 10}K logic elements`),
      seg(xcvr, 'Transceiver grade', `Transceiver count & speed grade "${xcvr}"`),
      seg(pkgL + bodyMm, 'Package', `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${bodyMm}×${bodyMm} mm body`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(speed + power, 'Core speed & power', `Speed grade ${speed} (lower is faster); ${powerMap[power]}`),
    ];
    if (leadfree) segments.push(seg('G', 'Lead-free', 'RoHS-compliant lead-free package'));
    if (es) segments.push(seg(es, 'Engineering sample', 'NOT production silicon'));
    return { vendor: 'Altera (Intel)', family: famName, seriesSlug: null, basePart, segments, notes: [] };
  }

  // Cyclone 10 LP / GX: 10CL025YE144I7G, 10CX220YF780I5G
  m = /^10C(L|X)(\d{3})([YZ])([A-Z])(\d{2,3})(C|I|A)(\d)([G])?(ES\d?)?$/.exec(pn);
  if (m) {
    const [, sub, density, _pinCompat, pkgL, pins, temp, speed, leadfree, es] = m;
    const famName = sub === 'L' ? 'Cyclone 10 LP' : 'Cyclone 10 GX';
    const basePart = `10C${sub}${density}`;
    const segments = [
      seg(basePart, 'Device', `${famName} FPGA, approx. ${parseInt(density, 10)}K logic elements`),
      seg(_pinCompat + pkgL + pins, 'Package', `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${parseInt(pins, 10)} pins/balls`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(speed, 'Speed grade', `Speed grade ${speed} — lower is faster`),
    ];
    if (leadfree) segments.push(seg('G', 'Lead-free', 'RoHS-compliant lead-free package'));
    if (es) segments.push(seg(es, 'Engineering sample', 'NOT production silicon'));
    return { vendor: 'Altera (Intel)', family: famName, seriesSlug: 'altera-cyclone', basePart, segments, notes: [] };
  }

  return null;
}

function decodeAlteraStratix10Agilex(pn) {
  // Stratix 10: 1SX280LH3F55I3VG, 1SG210HN2F43E2VG
  let m = /^1S(G|X|M|D)(\d{3})([A-Z]{2}\d)([FH])(\d{2})(E|I)(\d)([VLX])([G])?(AS|ES\d?)?$/.exec(pn);
  if (m) {
    const [, sub, density, xcvr, pkgL, bodyMm, temp, speed, power, leadfree, suffix] = m;
    const subNames = { G: 'Stratix 10 GX', X: 'Stratix 10 SX (SoC)', M: 'Stratix 10 MX', D: 'Stratix 10 DX' };
    const famName = subNames[sub] || 'Stratix 10';
    const basePart = `1S${sub}${density}`;
    const segments = [
      seg(basePart, 'Device', `${famName} FPGA, density code ${density}`),
      seg(xcvr, 'Transceiver tile', `Transceiver tile & grade "${xcvr}"`),
      seg(pkgL + bodyMm, 'Package', `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${bodyMm}×${bodyMm} mm body`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(speed + power, 'Speed & power', `Core speed grade ${speed} (lower is faster), power code "${power}"`),
    ];
    if (leadfree) segments.push(seg('G', 'Lead-free', 'RoHS-compliant lead-free package'));
    if (suffix && suffix.startsWith('ES')) segments.push(seg(suffix, 'Engineering sample', 'NOT production silicon'));
    return { vendor: 'Altera (Intel)', family: famName, seriesSlug: null, basePart, segments, notes: [] };
  }

  // Agilex 7: AGFA014R24B2I3E, AGFB027R25A2E4X
  m = /^AGF([A-D])(\d{3})R(\d{2}[A-Z]\d)(E|I)(\d)([VEX])([A-Z]{0,2})$/.exec(pn);
  if (m) {
    const [, sub, density, pkgCode, temp, speed, power] = m;
    const famName = `Agilex F-Series (AGF${sub})`;
    const basePart = `AGF${sub}${density}`;
    const segments = [
      seg(basePart, 'Device', `${famName} FPGA, density code ${density}`),
      seg(`R${pkgCode}`, 'Package', `Agilex package & transceiver code R${pkgCode}`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(speed + power, 'Speed & power', `Fabric speed grade ${speed} (lower is faster), power option "${power}"`),
    ];
    return { vendor: 'Altera (Intel)', family: famName, seriesSlug: null, basePart, segments, notes: [] };
  }

  return null;
}

function decodeAlteraMax10(pn) {
  const m = /^10M(\d{2})(S|D)([A-Z])([A-Z])(\d{2,3})(C|I|A)(\d{1,2})(G)?(ES)?$/.exec(pn);
  if (!m) return null;
  const [, size, supply, feat, pkgL, pkgN, temp, speed, leadfree, es] = m;
  const basePart = `10M${size}${supply}${feat}`;
  const segments = [
    seg(`10M${size}`, 'Device', `MAX 10, approximately ${parseInt(size, 10)}K logic elements`),
    seg(supply, 'Supply option', supply === 'S' ? 'Single-supply' : 'Dual-supply'),
    seg(feat, 'Feature option', 'Feature code (analog/flash options) — verify the exact meaning in the Intel MAX 10 ordering guide'),
    seg(pkgL + pkgN, 'Package', `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${parseInt(pkgN, 10)} pins/balls`),
    seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
    seg(speed, 'Speed grade', `Speed grade ${speed} — lower is faster`),
  ];
  if (leadfree) segments.push(seg('G', 'Lead-free', 'RoHS-compliant lead-free package'));
  if (es) segments.push(seg('ES', 'Engineering sample', 'NOT production silicon'));
  return { vendor: 'Altera (Intel)', family: 'MAX 10', seriesSlug: 'altera-max-cpld', basePart, segments, notes: [] };
}

function decodeAlteraMax(pn) {
  // MAX II: EPM240T100C5N
  let m = /^EPM(\d{2,4})([AGZ]?)([A-Z])(\d{2,3})(C|I|A)(\d{1,2})(N)?$/.exec(pn);
  if (m) {
    const [, size, variant, pkgL, pkgN, temp, speed, leadfree] = m;
    const isMax2 = ['240', '570', '1270', '2210'].includes(size);
    const famName = isMax2 ? 'MAX II' : /^(3|7)/.test(size) ? `MAX ${size.startsWith('3') ? '3000' : '7000'}` : 'MAX-series CPLD';
    const basePart = `EPM${size}${variant}`;
    const segments = [
      seg(basePart, 'Device', `${famName} CPLD, capacity designator ${size}${variant ? ` (variant ${variant})` : ''}`),
      seg(pkgL + pkgN, 'Package', `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${parseInt(pkgN, 10)} pins — on MAX-series the digits ARE the pin count`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(speed, 'Speed grade', `Speed grade ${speed} — lower is faster`),
    ];
    if (leadfree) segments.push(seg('N', 'Lead-free', 'RoHS-compliant lead-free package'));
    const notes = [];
    if (!isMax2) notes.push('MAX 3000/7000 families are discontinued — aftermarket supply only.');
    return { vendor: 'Altera (Intel)', family: famName, seriesSlug: 'altera-max-cpld', basePart, segments, notes };
  }

  // Legacy MAX 3000 / MAX 7000: EPM7064LI84-15, EPM7064STC100-6, EPM3064ATC100-10
  m = /^EPM(3|7)(\d{2,3})(AE|A|B|E|S)?([LTQFB])(C|I|M)(\d{2,3})-(\d{1,2}|AA)(N)?$/.exec(pn);
  if (m) {
    const [, famDigit, macro, variant, pkgL, temp, pins, speed, leadfree] = m;
    const famName = famDigit === '3' ? `MAX 3000${variant || ''}` : `MAX 7000${variant || ''}`;
    const basePart = `EPM${famDigit}${macro}${variant || ''}`;
    const segments = [
      seg(basePart, 'Device', `${famName} CPLD, ${parseInt(macro, 10)} macrocells`),
      seg(pkgL + pins, 'Package', `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${parseInt(pins, 10)} pins`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(`-${speed}`, 'Speed grade', speed === 'AA' ? 'Legacy speed code AA' : `${speed} ns propagation delay — LOWER is faster`),
    ];
    if (leadfree) segments.push(seg('N', 'Lead-free', 'RoHS-compliant lead-free package'));
    return {
      vendor: 'Altera (Intel)',
      family: famName,
      seriesSlug: 'altera-max-cpld',
      basePart,
      segments,
      notes: [`${famName} is discontinued — supply is aftermarket/sustaining stock only.`],
    };
  }

  return null;
}

function decodeAlteraApexFlex(pn) {
  // APEX 20K (EP20K60ETC144-2, EP20K1000CF33C9N) & FLEX 10K (EPF10K30EQC208-3)
  let m = /^(EP20K|EPF10K)(\d{2,4})([A-Z]{0,2})([BCFGQTL])(C|I|M)(\d{2,3})-(\d)([XN])?$/.exec(pn);
  if (m) {
    const [, prefix, gates, variant, pkgL, temp, pins, speed, suffix] = m;
    const famName = prefix === 'EP20K' ? `APEX 20K${variant || ''}` : `FLEX 10K${variant || ''}`;
    const basePart = `${prefix}${gates}${variant || ''}`;
    const segments = [
      seg(basePart, 'Device', `${famName} legacy FPGA, gate class ${gates}K`),
      seg(pkgL + pins, 'Package', `${ALTERA_PKG[pkgL] || pkgL + ' package'}, ${parseInt(pins, 10)} pins/balls`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(`-${speed}`, 'Speed grade', `Speed grade ${speed} — lower is faster`),
    ];
    if (suffix === 'N') segments.push(seg('N', 'Lead-free', 'RoHS-compliant lead-free package'));
    return {
      vendor: 'Altera (Intel)',
      family: famName,
      seriesSlug: 'altera-cyclone',
      basePart,
      segments,
      notes: [`${famName} is discontinued — supply is aftermarket only.`],
    };
  }

  m = /^EP20K(\d{2,4})(C|E)F(\d{2,3})(C|I)(\d)([NX])?$/.exec(pn);
  if (m) {
    const [, gates, variant, bodyOrPins, temp, speed, suffix] = m;
    const famName = `APEX 20K${variant}`;
    const basePart = `EP20K${gates}${variant}`;
    const segments = [
      seg(basePart, 'Device', `${famName} legacy FPGA, gate class ${gates}K`),
      seg(`F${bodyOrPins}`, 'Package', `FineLine BGA code F${bodyOrPins}`),
      seg(temp, 'Temperature grade', ALTERA_TEMP[temp]),
      seg(speed, 'Speed grade', `Speed grade ${speed} — lower is faster`),
    ];
    if (suffix === 'N') segments.push(seg('N', 'Lead-free', 'RoHS-compliant lead-free package'));
    return {
      vendor: 'Altera (Intel)',
      family: famName,
      seriesSlug: 'altera-cyclone',
      basePart,
      segments,
      notes: [`${famName} is discontinued — supply is aftermarket only.`],
    };
  }

  return null;
}

function decodeLatticeMachXO(pn) {
  // MachXO / MachXO2 / MachXO3 (e.g. LCMXO640C-4M132C, LCMXO2-4000HC-4FTG256I,
  // LCMXO2-640HC-4MG132C2U, LCMXO3LF-4300C-5BG400I, LCMXO3D-9400HC-5SG72I)
  const cleaned = pn.replace(/(?:2U|1U|TR\d?)$/, '');
  const m = /^LCMXO([23])?(LF|L|D)?(-?)(\d{3,5})([A-Z]{1,2})-?(\d)([A-Z]{1,3})(\d{2,3})(C|I|E)(ES)?$/.exec(cleaned);
  if (!m) return null;
  const [, gen, sub, sep, luts, variant, speed, pkgL, pkgN, temp, es] = m;
  const famName = gen ? `MachXO${gen}${sub || ''}` : 'MachXO';
  const basePart = `LCMXO${gen || ''}${sub || ''}${sep}${luts}`;
  const segments = [
    seg(`LCMXO${gen || ''}${sub || ''}`, 'Family', famName),
    seg(luts, 'Capacity', `${parseInt(luts, 10)} LUTs`),
    seg(variant, 'Supply / variant', 'Supply/performance variant (e.g. HC/C = 2.5/3.3 V, ZE/E = 1.2 V) — verify in the Lattice ordering guide'),
    seg(`-${speed}`, 'Speed grade', `Speed grade ${speed}`),
    seg(pkgL + pkgN, 'Package', `${pkgL} package family, ${parseInt(pkgN, 10)} pins/balls${pkgL.endsWith('G') ? ' (G = lead-free)' : ''}`),
    seg(temp, 'Temperature grade', LATTICE_TEMP[temp] || temp),
  ];
  if (es) segments.push(seg('ES', 'Engineering sample', 'NOT production silicon'));
  return { vendor: 'Lattice Semiconductor', family: famName, seriesSlug: 'lattice-machxo-ecp', basePart, segments, notes: [] };
}

function decodeLatticeEcpXpSc(pn) {
  // LFEC33E-4FN672I, LFE2-35E-5F672C, LFE2M50E-7FN672C, LFE3-150EA-6LFN672C,
  // LFE5U-85F-8BG554C, LFXP15E-4FN388C, LFXP2-40E-6F484I, LFSC3GA25E-5FFA1020C
  const m = /^(LFEC|LFE2M|LFE2|LFE3|LFE5UM5G|LFE5UM|LFE5U|LFXP2|LFXP|LFSC3GA)(-?)(\d{1,3})([A-Z]{1,2})-(\d)(L)?([A-Z]{1,3})(\d{2,4})(C|I|E)$/.exec(pn);
  if (!m) return null;
  const [, famCode, sep, density, variant, speed, lowPow, pkgL, pins, temp] = m;
  const famMap = {
    LFEC: 'LatticeEC',
    LFE2: 'LatticeECP2',
    LFE2M: 'LatticeECP2M',
    LFE3: 'LatticeECP3',
    LFE5U: 'ECP5',
    LFE5UM: 'ECP5-UM (with SERDES)',
    LFE5UM5G: 'ECP5-5G (5G SERDES)',
    LFXP: 'LatticeXP',
    LFXP2: 'LatticeXP2',
    LFSC3GA: 'LatticeSC',
  };
  const famName = famMap[famCode] || famCode;
  const basePart = `${famCode}${sep}${density}${variant}`;
  const segments = [
    seg(famCode, 'Family', famName),
    seg(density + variant, 'Capacity & variant', `Density designator ${density}K LUT class, variant "${variant}"`),
    seg(`-${speed}${lowPow || ''}`, 'Speed grade', `Speed grade ${speed}${lowPow ? 'L (low-power)' : ''}`),
    seg(pkgL + pins, 'Package', `${pkgL} package family, ${parseInt(pins, 10)} pins/balls`),
    seg(temp, 'Temperature grade', LATTICE_TEMP[temp] || temp),
  ];
  return { vendor: 'Lattice Semiconductor', family: famName, seriesSlug: 'lattice-machxo-ecp', basePart, segments, notes: [] };
}

function decodeLatticeCpld(pn) {
  // ispMACH 4000: LC4032ZC-75TN48I, LC4064ZE-5MN144I, LC4256V-10FTN256AI
  let m = /^LC4(\d{3})([A-Z]{1,2})-(\d{1,2})([A-Z]{1,3})(\d{2,3})([AB])?(C|I|E)$/.exec(pn);
  if (m) {
    const [, macro, variant, speed, pkgL, pins, _rev, temp] = m;
    const basePart = `LC4${macro}${variant}`;
    const segments = [
      seg(basePart, 'Device', `ispMACH 4000${variant} CPLD, ${parseInt(macro, 10)} macrocells`),
      seg(`-${speed}`, 'Speed grade', `Speed/delay code ${speed}`),
      seg(pkgL + pins, 'Package', `${pkgL} package family, ${parseInt(pins, 10)} pins/balls`),
      seg(temp, 'Temperature grade', LATTICE_TEMP[temp] || temp),
    ];
    return { vendor: 'Lattice Semiconductor', family: `ispMACH 4000${variant}`, seriesSlug: 'lattice-machxo-ecp', basePart, segments, notes: [] };
  }

  // MACH 4: M4A3-128/64-12VI, M4A5-64/32-12JNI
  m = /^(M4A[35])-(\d{2,3})\/(\d{2,3})-(\d{1,2})([A-Z]{1,3})(C|I)$/.exec(pn);
  if (m) {
    const [, fam, macro, ios, delay, pkg, temp] = m;
    const basePart = `${fam}-${macro}/${ios}`;
    const segments = [
      seg(basePart, 'Device', `${fam} CPLD (${fam === 'M4A3' ? '3.3 V' : '5 V'}), ${macro} macrocells, ${ios} I/Os`),
      seg(`-${delay}`, 'Speed', `${delay} ns propagation delay — LOWER is faster`),
      seg(pkg, 'Package', `Package code "${pkg}"`),
      seg(temp, 'Temperature grade', LATTICE_TEMP[temp] || temp),
    ];
    return { vendor: 'Lattice Semiconductor', family: `${fam} CPLD`, seriesSlug: 'lattice-machxo-ecp', basePart, segments, notes: [] };
  }

  return null;
}

function decodeMicrosemiModern(pn) {
  // SmartFusion2 (M2S), IGLOO2 (M2GL), PolarFire (MPF/MPFS):
  // M2GL025TS-1FGG484M, M2S150T-1FCVG484, MPF300XT-1FCG1152I, MPFS160TS-FCVG484I
  const m = /^(M2S|M2GL|MPFS|MPF)(\d{3})(TS|XT|TL|T|S)?-(1|STD)?([A-Z]{2,4})(\d{2,4})(C|I|E|M|T)?$/.exec(pn);
  if (!m) return null;
  const [, famCode, density, opt, speed, pkgL, pins, temp] = m;
  const famMap = {
    M2S: 'SmartFusion2 (SoC FPGA)',
    M2GL: 'IGLOO2',
    MPF: 'PolarFire',
    MPFS: 'PolarFire SoC (RISC-V + FPGA)',
  };
  const famName = famMap[famCode];
  const basePart = `${famCode}${density}${opt || ''}`;
  const segments = [
    seg(basePart, 'Device', `${famName}, approx. ${parseInt(density, 10)}K logic elements${opt ? ` (option ${opt})` : ''}`),
    seg(speed ? `-${speed}` : 'STD', 'Speed grade', speed === '1' ? 'Speed grade -1 (faster than STD)' : 'Standard speed grade'),
    seg(pkgL + pins, 'Package', `${pkgL} package family, ${parseInt(pins, 10)} pins/balls${pkgL.endsWith('G') ? ' (G = lead-free)' : ''}`),
  ];
  if (temp) segments.push(seg(temp, 'Temperature grade', MICROCHIP_TEMP[temp] || temp));
  return { vendor: 'Microchip (Microsemi)', family: famName, seriesSlug: 'microchip-actel-proasic', basePart, segments, notes: [] };
}

function decodeMicrosemiProasic(pn) {
  // ProASIC3 / ProASIC3E / IGLOO (incl. V2/V5 voltage codes like AGL060V2-VQG100, AGLN125V5-VQG100I)
  let m = /^(A3PE|A3PN|A3P|AGLN|AGL)(\d{3,4})(V[25])?-?(Z?[12F]?)([A-Z]{2,3}G?)(\d{2,3})(C|I|A|M|T)?$/.exec(pn);
  if (m) {
    const [, fam, size, volt, grade, pkg, pkgN, temp] = m;
    const famNames = {
      A3P: 'ProASIC3',
      A3PE: 'ProASIC3E',
      A3PN: 'ProASIC3 nano',
      AGL: 'IGLOO',
      AGLN: 'IGLOO nano',
    };
    const basePart = `${fam}${size}${volt || ''}`;
    const segments = [
      seg(fam, 'Family', `${famNames[fam]} (flash-based, instant-on)`),
      seg(size + (volt || ''), 'Device', `System-gate class ${size}K${volt === 'V2' ? ' (1.2 V core)' : volt === 'V5' ? ' (1.5 V core)' : ''}`),
    ];
    if (grade) segments.push(seg(grade, 'Speed/option', `Speed or option code "${grade}" — verify in the Microchip ordering guide`));
    segments.push(seg(pkg + pkgN, 'Package', `${pkg} package family, ${parseInt(pkgN, 10)} pins/balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`));
    if (temp) segments.push(seg(temp, 'Temperature grade', MICROCHIP_TEMP[temp] || temp));
    return { vendor: 'Microchip (Actel/Microsemi)', family: famNames[fam], seriesSlug: 'microchip-actel-proasic', basePart, segments, notes: [] };
  }

  // ProASIC Plus: APA1000-FG1152I, APA150-BG456I
  m = /^APA(\d{3,4})-([A-Z]{2,3})(\d{2,4})(I|C|M)?$/.exec(pn);
  if (m) {
    const [, gates, pkg, pins, temp] = m;
    const basePart = `APA${gates}`;
    const segments = [
      seg(basePart, 'Device', `ProASIC Plus FPGA, ${gates}K system-gate class`),
      seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} pins/balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`),
    ];
    if (temp) segments.push(seg(temp, 'Temperature grade', MICROCHIP_TEMP[temp] || temp));
    return {
      vendor: 'Microchip (Actel)',
      family: 'ProASIC Plus',
      seriesSlug: 'microchip-actel-proasic',
      basePart,
      segments,
      notes: ['ProASIC Plus is discontinued — supply is aftermarket only.'],
    };
  }

  // Actel SX-A & MX antifuse FPGAs: A54SX16A-FGG256M, A42MX16-TQ176A, A42MX09-1VQ100I
  m = /^(A54SX|A42MX)(\d{2})(A|P|S)?-(1|2|F)?([A-Z]{2,3})(\d{2,3})(C|I|A|M)?$/.exec(pn);
  if (m) {
    const [, famCode, size, sub, speed, pkg, pins, temp] = m;
    const famName = famCode === 'A54SX' ? `SX${sub ? '-' + sub : ''} Antifuse FPGA` : 'MX Antifuse FPGA';
    const basePart = `${famCode}${size}${sub || ''}`;
    const segments = [
      seg(basePart, 'Device', `Actel ${famName}, density class ${size}`),
    ];
    if (speed) segments.push(seg(`-${speed}`, 'Speed grade', `Speed grade "${speed}"`));
    segments.push(seg(pkg + pins, 'Package', `${pkg} package family, ${parseInt(pins, 10)} pins/balls${pkg.endsWith('G') ? ' (G = lead-free)' : ''}`));
    if (temp) segments.push(seg(temp, 'Temperature grade', MICROCHIP_TEMP[temp] || temp));
    return {
      vendor: 'Microchip (Actel)',
      family: famName,
      seriesSlug: 'microchip-actel-proasic',
      basePart,
      segments,
      notes: ['Antifuse devices are one-time programmable (OTP) — verify blank/unprogrammed lot provenance before purchase.'],
    };
  }

  return null;
}

const DECODERS = [
  decodeXilinx7,
  decodeXilinxSpartan6,
  decodeXilinxSpartan3,
  decodeXilinxSpartan2,
  decodeXilinxVirtexLegacy,
  decodeXilinxXC4000,
  decodeXilinxUltraScale,
  decodeXilinxXC9500,
  decodeXilinxCoolRunner,
  decodeAlteraEP,
  decodeAltera5Series,
  decodeAltera10Series,
  decodeAlteraStratix10Agilex,
  decodeAlteraMax10,
  decodeAlteraMax,
  decodeAlteraApexFlex,
  decodeLatticeMachXO,
  decodeLatticeEcpXpSc,
  decodeLatticeCpld,
  decodeMicrosemiModern,
  decodeMicrosemiProasic,
];

// Families we can name but not fully segment-decode: better an honest partial
// answer than silence or a guess.
const FAMILY_HINTS = [
  { re: /^5C/, vendor: 'Altera (Intel)', family: 'Cyclone V', seriesSlug: 'altera-cyclone', note: 'Cyclone V uses a multi-segment ordering scheme; verify unrecognized segments against the Intel ordering guide.' },
  { re: /^5M/, vendor: 'Altera (Intel)', family: 'MAX V', seriesSlug: 'altera-max-cpld', note: 'MAX V numbering follows the EPM-style scheme.' },
  { re: /^5S/, vendor: 'Altera (Intel)', family: 'Stratix V', seriesSlug: null, note: 'Stratix V is discontinued; verify ordering segments against Intel PDN2007/PDN2009.' },
  { re: /^ICE40/, vendor: 'Lattice Semiconductor', family: 'iCE40', seriesSlug: 'lattice-machxo-ecp', note: 'iCE40 numbering: family + variant + LUT class + package (e.g. ICE40HX4K-TQ144).' },
  { re: /^LFE5/, vendor: 'Lattice Semiconductor', family: 'ECP5', seriesSlug: 'lattice-machxo-ecp', note: 'ECP5 numbering: LFE5U/LFE5UM + LUT count + speed + package (e.g. LFE5U-85F-8BG554C).' },
  { re: /^XC2C/, vendor: 'Xilinx (AMD)', family: 'CoolRunner-II CPLD', seriesSlug: null, note: 'CoolRunner-II: XC2C + macrocell count + speed + package + temp (e.g. XC2C64A-7VQG44C). Family is NRND.' },
  { re: /^(XC3S|XC4V|XC5V|XC6V|XC2V|XCV)/, vendor: 'Xilinx (AMD)', family: 'Legacy Xilinx FPGA (Spartan-3/Virtex)', seriesSlug: 'xilinx-spartan-3', note: 'Legacy families follow the classic XC scheme: device - speed grade - package + temp. Most are discontinued.' },
  { re: /^M2S/, vendor: 'Microchip (Microsemi)', family: 'SmartFusion2', seriesSlug: 'microchip-actel-proasic', note: 'SmartFusion2 SoC FPGA — verify segments against the Microchip ordering guide.' },
  { re: /^APA/, vendor: 'Microchip (Actel)', family: 'ProASIC Plus', seriesSlug: 'microchip-actel-proasic', note: 'ProASIC Plus is discontinued; supply is aftermarket only.' },
];

export function decodePartNumber(input) {
  const raw = String(input || '').trim().toUpperCase().replace(/\s+/g, '');
  if (raw.length < 4) return null;
  const pn = stripPackingSuffix(raw);

  for (const decode of DECODERS) {
    const result = decode(pn);
    if (result) return { ...result, normalized: raw, partial: false };
  }

  for (const hint of FAMILY_HINTS) {
    if (hint.re.test(pn)) {
      return {
        vendor: hint.vendor,
        family: hint.family,
        seriesSlug: hint.seriesSlug,
        basePart: null,
        segments: [],
        notes: [hint.note],
        normalized: raw,
        partial: true,
      };
    }
  }

  return null;
}

/**
 * Convert a base device code into a URL-safe lowercase slug (e.g.
 * "XC7A35T" -> "xc7a35t", "M4A3-128/64" -> "m4a3-128-64").
 */
export function basePartSlug(basePart) {
  return String(basePart || '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

/**
 * Extract canonical base device code (e.g. "XC7A35T", "EP4CE22", "M2S090T")
 * only when the full ordering code decoded cleanly.
 */
export function extractFpgaBasePart(input) {
  const decoded = decodePartNumber(input);
  if (!decoded || decoded.partial || !decoded.basePart) return null;
  return decoded.basePart;
}

export const EXAMPLE_PARTS = [
  'XC7A35T-1CPG236C',
  'XC6SLX9-2TQG144C',
  'EP4CE22F17C6N',
  'EPM240T100C5N',
  '10M08SAE144C8G',
  'LCMXO2-1200HC-4TG100C',
  'XC95144XL-10TQG100C',
];
