const PUBLISHED_GUIDES = {
  'how-to-choose-right-fpga': {
    slug: 'how-to-choose-right-fpga',
    title: 'How to Choose the Right FPGA for Embedded & Production Designs',
  },
  'fpga-obsolescence-spartan-cyclone-end-of-life': {
    slug: 'fpga-obsolescence-spartan-cyclone-end-of-life',
    title: 'FPGA Obsolescence: Managing Spartan & Cyclone End-of-Life',
  },
  'sourcing-xilinx-spartan-6-guide': {
    slug: 'sourcing-xilinx-spartan-6-guide',
    title: 'Xilinx Spartan-6 Sourcing & Migration Guide',
  },
  'sourcing-altera-cyclone-legacy': {
    slug: 'sourcing-altera-cyclone-legacy',
    title: 'Altera Cyclone Legacy Continuity & Sourcing Guide',
  },
  'altera-max-cpld-replacement-paths': {
    slug: 'altera-max-cpld-replacement-paths',
    title: 'Altera MAX 3000, MAX 7000 & MAX II Replacement Paths',
  },
  'lattice-machxo-ecp-sourcing': {
    slug: 'lattice-machxo-ecp-sourcing',
    title: 'Lattice MachXO & ECP Bridging Logic Sourcing Guide',
  },
  'actel-proasic-sourcing-guide': {
    slug: 'actel-proasic-sourcing-guide',
    title: 'Actel ProASIC3 & IGLOO Flash FPGA Sourcing Guide',
  },
  'mcu-second-source-cross-reference-guide': {
    slug: 'mcu-second-source-cross-reference-guide',
    title: 'MCU Second-Source Cross-Reference & Migration Guide',
  },
  'stm32f103-vs-stm32f407-comparison': {
    slug: 'stm32f103-vs-stm32f407-comparison',
    title: 'STM32F103 vs STM32F407 Architecture & Sourcing Comparison',
  },
  'gd32-vs-stm32-gd32f103-motor-control-alternatives': {
    slug: 'gd32-vs-stm32-gd32f103-motor-control-alternatives',
    title: 'GD32 vs STM32: GD32F103 Motor Control Alternatives',
  },
  'ldo-cross-reference-guide': {
    slug: 'ldo-cross-reference-guide',
    title: 'LDO Linear Regulator Cross-Reference & Selection Guide',
  },
  'dc-dc-regulator-replacement-guide': {
    slug: 'dc-dc-regulator-replacement-guide',
    title: 'DC-DC Switching Regulator Replacement & Layout Guide',
  },
  'supervisor-reset-ic-selection-guide': {
    slug: 'supervisor-reset-ic-selection-guide',
    title: 'Voltage Supervisor & Reset IC Selection Guide',
  },
  'op-amp-equivalent-selection': {
    slug: 'op-amp-equivalent-selection',
    title: 'Operational Amplifier Equivalent Selection Guide',
  },
  'clock-generator-pll-sourcing': {
    slug: 'clock-generator-pll-sourcing',
    title: 'Clock Generator & PLL Timing Sourcing Guide',
  },
  'analog-power-second-sourcing-guide': {
    slug: 'analog-power-second-sourcing-guide',
    title: 'Analog & Power Management Second-Sourcing Guide',
  },
  'understanding-mlcc-capacitors-guide': {
    slug: 'understanding-mlcc-capacitors-guide',
    title: 'Understanding MLCC Capacitors for Long-Life Designs',
  },
  'how-to-source-obsolete-electronic-components': {
    slug: 'how-to-source-obsolete-electronic-components',
    title: 'How to Source Obsolete & Hard-to-Find Electronic Components',
  },
  'eol-nrnd-obsolete-ic-lifecycle-explained': {
    slug: 'eol-nrnd-obsolete-ic-lifecycle-explained',
    title: 'EOL, NRND & Obsolete IC Lifecycle Statuses Explained',
  },
  'idea-std-1010-counterfeit-detection-guide': {
    slug: 'idea-std-1010-counterfeit-detection-guide',
    title: 'IDEA-STD-1010 Inspection & Counterfeit Mitigation Guide',
  },
  'bom-scrubbing-lifecycle-risk-analysis': {
    slug: 'bom-scrubbing-lifecycle-risk-analysis',
    title: 'BOM Scrubbing & Component Lifecycle Risk Analysis',
  },
};

export function getContextualGuides({
  categorySlug = '',
  parentCategorySlug = '',
  categoryName = '',
  manufacturer = '',
  status = '',
  limit = 3,
} = {}) {
  const catText = `${categorySlug} ${parentCategorySlug} ${categoryName}`.toLowerCase();
  const mfrText = String(manufacturer || '').toLowerCase();
  const statusText = String(status || '').toLowerCase();
  const slugs = [];

  if (/\bfpgas?\b|\bcplds?\b|programmable logic|\bplds?\b/.test(catText)) {
    if (/lattice/.test(mfrText)) slugs.push('lattice-machxo-ecp-sourcing');
    if (/altera|intel/.test(mfrText)) {
      if (/\bcplds?\b/.test(catText)) slugs.push('altera-max-cpld-replacement-paths');
      slugs.push('sourcing-altera-cyclone-legacy');
    }
    if (/xilinx|amd/.test(mfrText)) slugs.push('sourcing-xilinx-spartan-6-guide');
    if (/microsemi|actel|microchip/.test(mfrText)) slugs.push('actel-proasic-sourcing-guide');
    slugs.push('how-to-choose-right-fpga', 'fpga-obsolescence-spartan-cyclone-end-of-life');
  } else if (/microcontroller|microprocessor|\bmcu\b|\bmpu\b|\bdsp\b|embedded/.test(catText)) {
    slugs.push('mcu-second-source-cross-reference-guide');
    if (/stmicro|gigadevice/.test(mfrText) || !mfrText) {
      slugs.push('stm32f103-vs-stm32f407-comparison', 'gd32-vs-stm32-gd32f103-motor-control-alternatives');
    }
  } else if (/linear-regulators-ldo|\bldo\b/.test(catText)) {
    slugs.push('ldo-cross-reference-guide', 'analog-power-second-sourcing-guide');
  } else if (/dc-dc|switching-regulator|ac-dc|power-management|voltage-regulators/.test(catText)) {
    slugs.push('dc-dc-regulator-replacement-guide', 'ldo-cross-reference-guide', 'analog-power-second-sourcing-guide');
  } else if (/supervisor|reset/.test(catText)) {
    slugs.push('supervisor-reset-ic-selection-guide', 'analog-power-second-sourcing-guide');
  } else if (/op-amp|amplifier|comparator|analog|data-converter|\badc\b|\bdac\b/.test(catText)) {
    slugs.push('op-amp-equivalent-selection', 'analog-power-second-sourcing-guide');
  } else if (/clock|pll|oscillator|timer|application-specific-processors/.test(catText)) {
    slugs.push('clock-generator-pll-sourcing', 'analog-power-second-sourcing-guide');
  } else if (/capacitor|\bmlcc\b|passive/.test(catText)) {
    slugs.push('understanding-mlcc-capacitors-guide', 'bom-scrubbing-lifecycle-risk-analysis');
  }

  if (['obsolete', 'eol', 'nrnd', 'lastbuy'].includes(statusText)) {
    slugs.push(
      'how-to-source-obsolete-electronic-components',
      'eol-nrnd-obsolete-ic-lifecycle-explained',
      'idea-std-1010-counterfeit-detection-guide',
    );
  } else if (slugs.length === 0) {
    slugs.push(
      'bom-scrubbing-lifecycle-risk-analysis',
      'how-to-source-obsolete-electronic-components',
      'idea-std-1010-counterfeit-detection-guide',
    );
  }

  const seen = new Set();
  const out = [];
  for (const slug of slugs) {
    if (seen.has(slug)) continue;
    const guide = PUBLISHED_GUIDES[slug];
    if (!guide) continue;
    seen.add(slug);
    out.push(guide);
    if (out.length >= limit) break;
  }
  return out;
}
