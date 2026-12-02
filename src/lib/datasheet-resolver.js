import fs from 'node:fs';
import path from 'node:path';

export const FAMILY_PDF_DATASHEETS = {
  'xilinx-7-series': {
    url: 'https://www.amd.com/content/dam/xilinx/support/documents/data_sheets/ds180_7Series_Overview.pdf',
    label: 'AMD/Xilinx 7 Series FPGAs Overview Data Sheet (DS180)',
    kind: 'family-pdf',
  },
  'xilinx-zynq-7000': {
    url: 'https://www.amd.com/content/dam/xilinx/support/documents/data_sheets/ds190-Zynq-7000-Overview.pdf',
    label: 'AMD/Xilinx Zynq-7000 SoC Overview Data Sheet (DS190)',
    kind: 'family-pdf',
  },
  'xilinx-spartan-6': {
    url: 'https://www.amd.com/content/dam/xilinx/support/documents/data_sheets/ds160.pdf',
    label: 'AMD/Xilinx Spartan-6 Family Overview Data Sheet (DS160)',
    kind: 'family-pdf',
  },
  'xilinx-xc9500xl': {
    url: 'https://docs.amd.com/api/khub/documents/Apq5_VuQYO8FdMl_kxwWPA/content',
    label: 'AMD/Xilinx XC9500XL High-Performance CPLD Family Data Sheet',
    kind: 'family-pdf',
  },
  'lattice-machxo2': {
    url: 'https://www.latticesemi.com/view_document?document_id=38834',
    label: 'Lattice MachXO2 Family Data Sheet (PDF)',
    kind: 'family-pdf',
  },
  'lattice-machxo3': {
    url: 'https://www.latticesemi.com/view_document?document_id=50121',
    label: 'Lattice MachXO3 Family Data Sheet (PDF)',
    kind: 'family-pdf',
  },
  'lattice-machxo5': {
    url: 'https://www.latticesemi.com/view_document?document_id=53488',
    label: 'Lattice MachXO5-NX Family Data Sheet (PDF)',
    kind: 'family-pdf',
  },
  'lattice-machxo': {
    url: 'https://www.latticesemi.com/view_document?document_id=20010',
    label: 'Lattice MachXO Family Data Sheet (PDF)',
    kind: 'family-pdf',
  },
  'lattice-ecp5': {
    url: 'https://www.latticesemi.com/view_document?document_id=50461',
    label: 'Lattice ECP5 and ECP5-5G Family Data Sheet (PDF)',
    kind: 'family-pdf',
  },
};

export const FAMILY_DOC_HUBS = {
  'lattice-ecp3': {
    url: 'https://www.latticesemi.com/Products/FPGAandCPLD/LatticeECP3',
    label: 'Lattice ECP2/ECP3 Official Product Documentation',
    kind: 'family-docs',
  },
  'lattice-ispmach4000': {
    url: 'https://www.latticesemi.com/Products/FPGAandCPLD/ispMACH4000ZE',
    label: 'Lattice ispMACH 4000 Official Product Documentation',
    kind: 'family-docs',
  },
  'altera-cyclone-iv': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/cyclone/iv/docs.html',
    label: 'Intel/Altera Cyclone IV Official Documentation',
    kind: 'family-docs',
  },
  'altera-cyclone-v': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/cyclone/v/docs.html',
    label: 'Intel/Altera Cyclone V Official Documentation',
    kind: 'family-docs',
  },
  'altera-cyclone-10': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/cyclone/10/lp.html',
    label: 'Intel/Altera Cyclone 10 Official Documentation',
    kind: 'family-docs',
  },
  'altera-cyclone-legacy': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/cyclone.html',
    label: 'Intel/Altera Cyclone Series Official Documentation',
    kind: 'family-docs',
  },
  'altera-max-10': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/max/10.html',
    label: 'Intel/Altera MAX 10 Official Documentation',
    kind: 'family-docs',
  },
  'altera-max-v': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/max/v.html',
    label: 'Intel/Altera MAX V Official Documentation',
    kind: 'family-docs',
  },
  'altera-max-legacy': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/max/ii.html',
    label: 'Intel/Altera MAX CPLD Official Documentation',
    kind: 'family-docs',
  },
  'altera-arria-10': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/arria/10.html',
    label: 'Intel/Altera Arria 10 Official Documentation',
    kind: 'family-docs',
  },
  'altera-arria-legacy': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/arria/v.html',
    label: 'Intel/Altera Arria Series Official Documentation',
    kind: 'family-docs',
  },
  'altera-stratix-10': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/stratix/10.html',
    label: 'Intel/Altera Stratix 10 Official Documentation',
    kind: 'family-docs',
  },
  'altera-stratix-v': {
    url: 'https://docs.altera.com/r/Stratix-V-Device-Overview',
    label: 'Altera Stratix V Device Overview Documentation',
    kind: 'family-docs',
  },
  'altera-stratix-legacy': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/stratix.html',
    label: 'Intel/Altera Stratix Series Official Documentation',
    kind: 'family-docs',
  },
  'altera-agilex': {
    url: 'https://www.intel.com/content/www/us/en/products/details/fpga/agilex/7.html',
    label: 'Intel/Altera Agilex FPGA Official Documentation',
    kind: 'family-docs',
  },
  'microchip-polarfire': {
    url: 'https://www.microchip.com/en-us/products/fpgas-and-plds/fpgas/polarfire-fpgas',
    label: 'Microchip PolarFire FPGA Official Documentation',
    kind: 'family-docs',
  },
  'microchip-igloo2': {
    url: 'https://www.microchip.com/en-us/products/fpgas-and-plds/fpgas/igloo-2-fpgas',
    label: 'Microchip IGLOO2 FPGA Official Documentation',
    kind: 'family-docs',
  },
  'microchip-smartfusion2': {
    url: 'https://www.microchip.com/en-us/products/fpgas-and-plds/system-on-chip-fpgas/smartfusion-2-fpgas',
    label: 'Microchip SmartFusion2 SoC FPGA Official Documentation',
    kind: 'family-docs',
  },
  'microchip-proasic3': {
    url: 'https://www.microchip.com/en-us/products/fpgas-and-plds/fpgas/proasic-3-fpgas',
    label: 'Microchip/Actel ProASIC3 FPGA Official Documentation',
    kind: 'family-docs',
  },
  'microchip-igloo': {
    url: 'https://www.microchip.com/en-us/products/fpgas-and-plds/fpgas/igloo-fpgas',
    label: 'Microchip/Actel IGLOO FPGA Official Documentation',
    kind: 'family-docs',
  },
};

const FAMILY_PDF_URL_SET = new Set(Object.values(FAMILY_PDF_DATASHEETS).map(entry => entry.url));

const FAMILY_MATCHERS = [
  [/^(?:artix-7|kintex-7|virtex-7|spartan-7|7 series)/i, FAMILY_PDF_DATASHEETS['xilinx-7-series']],
  [/^zynq-?7000/i, FAMILY_PDF_DATASHEETS['xilinx-zynq-7000']],
  [/^spartan-?6/i, FAMILY_PDF_DATASHEETS['xilinx-spartan-6']],
  [/^xc9500/i, FAMILY_PDF_DATASHEETS['xilinx-xc9500xl']],
  [/^machxo5/i, FAMILY_PDF_DATASHEETS['lattice-machxo5']],
  [/^machxo3/i, FAMILY_PDF_DATASHEETS['lattice-machxo3']],
  [/^machxo2/i, FAMILY_PDF_DATASHEETS['lattice-machxo2']],
  [/^machxo\b/i, FAMILY_PDF_DATASHEETS['lattice-machxo']],
  [/^ecp5/i, FAMILY_PDF_DATASHEETS['lattice-ecp5']],
  [/^(?:latticeecp3|latticeecp2|latticeecp\b|ecp3|ecp2)/i, FAMILY_DOC_HUBS['lattice-ecp3']],
  [/^ispmach\s*4000/i, FAMILY_DOC_HUBS['lattice-ispmach4000']],
  [/^cyclone iv\b/i, FAMILY_DOC_HUBS['altera-cyclone-iv']],
  [/^cyclone v\b/i, FAMILY_DOC_HUBS['altera-cyclone-v']],
  [/^cyclone 10\b/i, FAMILY_DOC_HUBS['altera-cyclone-10']],
  [/^cyclone\b/i, FAMILY_DOC_HUBS['altera-cyclone-legacy']],
  [/^max 10\b/i, FAMILY_DOC_HUBS['altera-max-10']],
  [/^max v\b/i, FAMILY_DOC_HUBS['altera-max-v']],
  [/^max\s+(?:ii|3000|7000)\b/i, FAMILY_DOC_HUBS['altera-max-legacy']],
  [/^arria 10\b/i, FAMILY_DOC_HUBS['altera-arria-10']],
  [/^arria\b/i, FAMILY_DOC_HUBS['altera-arria-legacy']],
  [/^stratix 10\b/i, FAMILY_DOC_HUBS['altera-stratix-10']],
  [/^stratix v\b/i, FAMILY_DOC_HUBS['altera-stratix-v']],
  [/^stratix\b/i, FAMILY_DOC_HUBS['altera-stratix-legacy']],
  [/^agilex\b/i, FAMILY_DOC_HUBS['altera-agilex']],
  [/^polarfire\b/i, FAMILY_DOC_HUBS['microchip-polarfire']],
  [/^igloo2\b/i, FAMILY_DOC_HUBS['microchip-igloo2']],
  [/^smartfusion2\b/i, FAMILY_DOC_HUBS['microchip-smartfusion2']],
  [/^proasic/i, FAMILY_DOC_HUBS['microchip-proasic3']],
  [/^igloo\b/i, FAMILY_DOC_HUBS['microchip-igloo']],
];

export function resolveOfficialFamilyDoc(familyName) {
  const cleanFamily = String(familyName || '').trim();
  if (!cleanFamily) return null;
  for (const [pattern, doc] of FAMILY_MATCHERS) {
    if (pattern.test(cleanFamily)) return doc;
  }
  return null;
}

export function isLocalDatasheetPresent(datasheetPath) {
  const clean = String(datasheetPath || '').trim();
  if (!clean.startsWith('/data/datasheets/')) return false;
  const filename = clean.slice('/data/datasheets/'.length);
  if (!/^[\w.-]+\.pdf$/i.test(filename) || filename.includes('..')) return false;
  const fullPath = path.join(process.cwd(), 'data', 'datasheets', filename);
  return fs.existsSync(fullPath);
}

export function resolveServerDatasheet(product, decodedPart = null) {
  const raw = String(product?.datasheet || '').trim();
  let validUrl = null;
  if (/^https?:\/\//i.test(raw)) {
    validUrl = raw;
  } else if (raw.startsWith('/data/datasheets/') && isLocalDatasheetPresent(raw)) {
    validUrl = raw;
  }

  if (validUrl) {
    const isFamily = FAMILY_PDF_URL_SET.has(validUrl);
    return {
      url: validUrl,
      shortLabel: isFamily ? 'Family Datasheet' : 'Datasheet',
      buttonLabel: isFamily
        ? `Download ${decodedPart?.family || 'Family'} Datasheet (PDF)`
        : 'Download Datasheet (PDF)',
      isPdf: true,
      isFamily,
    };
  }

  if (decodedPart?.family) {
    const familyDoc = resolveOfficialFamilyDoc(decodedPart.family);
    if (familyDoc) {
      const isPdf = familyDoc.kind === 'family-pdf';
      return {
        url: familyDoc.url,
        shortLabel: isPdf ? 'Family Datasheet' : 'Official Docs',
        buttonLabel: familyDoc.label,
        isPdf,
        isFamily: true,
      };
    }
  }

  return null;
}
