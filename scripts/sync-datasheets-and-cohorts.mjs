import { config } from 'dotenv';
import { getVerifiedPartDecode } from '../src/lib/product-seo-copy.js';
import { resolveOfficialFamilyDoc } from '../src/lib/datasheet-resolver.js';
import { isDistributorBrand } from '../src/lib/manufacturer-canonical.js';

const DEFAULT_ENV_FILE = 'output/catalog-clean/20261018/sandbox.env';
const envEq = process.argv.find(a => a.startsWith('--env='));
const envIdx = process.argv.indexOf('--env');
const envPath = envEq ? envEq.split('=').slice(1).join('=') : (envIdx >= 0 ? process.argv[envIdx + 1] : null);
config({ path: envPath || DEFAULT_ENV_FILE, override: true, quiet: true });

const EXACT_DATASHEETS = {
  // STMicroelectronics (all verified 200 application/pdf)
  STM32F103C8T6: 'https://www.st.com/resource/en/datasheet/stm32f103c8.pdf',
  STM32F407VGT6: 'https://www.st.com/resource/en/datasheet/stm32f407vg.pdf',
  STM32F030F4P6: 'https://www.st.com/resource/en/datasheet/stm32f030f4.pdf',
  STM32H743VIT6: 'https://www.st.com/resource/en/datasheet/stm32h743vi.pdf',
  STM32F479NIH6: 'https://www.st.com/resource/en/datasheet/stm32f479ni.pdf',
  STM32F207VGT6J: 'https://www.st.com/resource/en/datasheet/stm32f207vg.pdf',
  STM32F031C4T6TR: 'https://www.st.com/resource/en/datasheet/stm32f031c4.pdf',
  LD39100PU12RY: 'https://www.st.com/resource/en/datasheet/ld39100.pdf',
  LD56020J110R: 'https://www.st.com/resource/en/datasheet/ld56020.pdf',
  LDK120PU12R: 'https://www.st.com/resource/en/datasheet/ldk120.pdf',
  LED2001PHR: 'https://www.st.com/resource/en/datasheet/led2001.pdf',
  SR2PARU: 'https://www.st.com/resource/en/datasheet/sr2.pdf',
  L78M15CV: 'https://www.st.com/resource/en/datasheet/l78m.pdf',
  // Texas Instruments (all verified 200 application/pdf)
  NE555P: 'https://www.ti.com/lit/ds/symlink/ne555.pdf',
  ADC128S102PWTSEP: 'https://www.ti.com/lit/ds/symlink/adc128s102-sep.pdf',
  'LMV7219M5X/NOPB': 'https://www.ti.com/lit/ds/symlink/lmv7219.pdf',
  TSC2101IRGZR: 'https://www.ti.com/lit/ds/symlink/tsc2101.pdf',
  MSP430FR59941IPN: 'https://www.ti.com/lit/ds/symlink/msp430fr59941.pdf',
  THS4551IRGTR: 'https://www.ti.com/lit/ds/symlink/ths4551.pdf',
  // Microchip / Atmel (all verified 200 application/pdf)
  'PIC16F877A-I/P': 'https://ww1.microchip.com/downloads/en/DeviceDoc/39582b.pdf',
  'PIC18F4550-I/PT': 'https://ww1.microchip.com/downloads/en/DeviceDoc/39632e.pdf',
  'PIC18F87K22T-I/PT': 'https://ww1.microchip.com/downloads/en/DeviceDoc/39960d.pdf',
  'ATMEGA328P-AU': 'https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-7810-Automotive-Microcontrollers-ATmega328P_Datasheet.pdf',
  'ATMEGA2560-16AU': 'https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-2549-8-bit-AVR-Microcontroller-ATmega640-1280-1281-2560-2561_datasheet.pdf',
  'SAMRH71F20E-7GB-SR': 'https://ww1.microchip.com/downloads/aemDocuments/documents/AERO/ProductDocuments/DataSheets/60001593J.pdf',
  // Analog Devices / onsemi / EM Micro / Altera notices (all verified 200 application/pdf)
  'AD7863ARZ-2': 'https://www.analog.com/media/en/technical-documentation/data-sheets/ad7863.pdf',
  NCV4276CDS50R4G: 'https://www.onsemi.com/download/data-sheet/pdf/ncv4276c-d.pdf',
  NCP730BMT300TBG: 'https://www.onsemi.com/pdf/datasheet/ncp730-d.pdf',
  NCP1203D40R2: 'https://www.onsemi.com/pdf/datasheet/ncp1203-d.pdf',
  LE2464C1XATBG: 'https://www.onsemi.com/download/data-sheet/pdf/le2464c-d.pdf',
  NCV5501DT33RKG: 'https://www.onsemi.com/pdf/datasheet/ncp5500-d.pdf',
  'V3021SO8B+': 'https://www.emmicroelectronic.com/sites/default/files/products/datasheets/3021-DS%20%28updated%20datasheet%20November%202022%29.pdf',
  AGFA027R24C2E2VR2: 'https://community.altera.com/t5/s/jgyke29768/attachments/jgyke29768/fpga-device/98800/1/INTL-N-A0024712743-1.pdf',
  '5SGXEA7H1F35C1G': 'https://community.altera.com/t5/s/jgyke29768/attachments/jgyke29768/fpga-device/98800/1/INTL-N-A0024712743-1.pdf',
};

async function main() {
  const { default: prisma } = await import('../src/lib/db.js');

  // 1. Remove broken local /data/datasheets/*.pdf links (404 on disk)
  const clearedBrokenLocal = await prisma.$executeRawUnsafe(
    `UPDATE "Product" SET datasheet = NULL WHERE datasheet LIKE '/data/datasheets/%'`,
  );

  // 2. Apply exact verified OEM datasheet PDFs (non-distributor OEM rows only)
  let exactUpdated = 0;
  for (const [partNumber, url] of Object.entries(EXACT_DATASHEETS)) {
    const candidates = await prisma.product.findMany({
      where: { partNumber, catalogState: 'active', duplicateOfId: null },
      select: { id: true, manufacturer: true, datasheet: true },
    });
    const oemIds = candidates
      .filter(c => !isDistributorBrand(c.manufacturer) && c.datasheet !== url)
      .map(c => c.id);
    if (oemIds.length > 0) {
      const res = await prisma.product.updateMany({
        where: { id: { in: oemIds } },
        data: { datasheet: url },
      });
      exactUpdated += res.count;
    }
  }

  // 3. Backfill verified official OEM family PDF datasheets onto decoded FPGA/CPLD rows
  const plRows = await prisma.product.findMany({
    where: {
      catalogState: 'active',
      duplicateOfId: null,
      isProgrammableLogic: true,
      datasheet: null,
    },
    select: { id: true, partNumber: true, manufacturer: true, catalogFamily: true, pnSyntax: true },
  });

  const idsByUrl = new Map();
  for (const row of plRows) {
    if (isDistributorBrand(row.manufacturer)) continue;
    const decoded = getVerifiedPartDecode(row);
    if (!decoded?.family) continue;
    const doc = resolveOfficialFamilyDoc(decoded.family);
    if (!doc || doc.kind !== 'family-pdf') continue;
    if (!idsByUrl.has(doc.url)) idsByUrl.set(doc.url, []);
    idsByUrl.get(doc.url).push(row.id);
  }

  let familyPdfUpdated = 0;
  const byFamilyUrl = {};
  for (const [url, ids] of idsByUrl.entries()) {
    let countForUrl = 0;
    for (let i = 0; i < ids.length; i += 2000) {
      const res = await prisma.product.updateMany({
        where: { id: { in: ids.slice(i, i + 2000) } },
        data: { datasheet: url },
      });
      countForUrl += res.count;
    }
    byFamilyUrl[url] = countForUrl;
    familyPdfUpdated += countForUrl;
  }

  const totalActiveWithDatasheet = await prisma.product.count({
    where: { catalogState: 'active', duplicateOfId: null, datasheet: { not: null } },
  });

  console.log(JSON.stringify({
    clearedBrokenLocal,
    exactUpdated,
    familyPdfUpdated,
    totalActiveWithDatasheet,
    byFamilyUrl,
  }, null, 2));

  await prisma.$disconnect();
}

main().catch(err => {
  console.error(err);
  process.exit(1);
});
