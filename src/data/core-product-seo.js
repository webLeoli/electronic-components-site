import { extractHighlightSpecs } from '../lib/spec-normalizer.js';

// Explicit first SEO cohort: catalogue-wide templates must not silently alter
// hundreds of thousands of product URLs.
export const CORE_PRODUCT_SEO_PARTS = new Set([
  '9ZXL1951ANHGI8', 'SPC564L54L3BCFQR', 'LS1240A', 'STM32F207VGT6J',
  'LD39100PU12RY', 'LD56020J110R', 'LFMXO5-55T-9BBG400C', 'LED2001PHR',
  'SAK-TC237LP-32F200N AC', 'SAL-TC298TP-128F300N BC', 'SR2PARU',
  'EP2S60F1020C3N', 'ADC128S102PWTSEP', '10M02SCU169C8G',
  'NCP13992ALDR2G', 'NCV4276CDS50R4G', 'MC74F253D', '10CL025YE144I7G',
  'LCMXO2-1200HC-4SG32C', '5SGXEA7H1F35C1G', 'XC7Z020-1CLG400CES',
  'L78M15CV', 'EP3C80F780C6N', 'ISL9238BIRTZ', 'NCP730BMT300TBG',
  'LMX2615W-MPR', 'PI3325-00-LGIZ', 'STM32F031C4T6TR', 'LE2464C1XATBG',
  'NCP1203D40R2', 'NCV5501DT33RKG', 'XC9236A2CC4R-G',
  'LCMXO256C-3TN100C', 'LMV7219M5X/NOPB', 'TPS7A2009PDQNR',
  'NCP1054ST44T3G', 'STM32F479NIH6', 'SAMRH71F20E-7GB-SR',
  'TSC2101IRGZR', 'S-1132B50-M5T1U', 'HIN236CBZ', 'S9S12P64J0MLHR',
  'V3021SO8B+', 'XCV600-5FG676I', 'XC95144XL-10CSG144C', 'AD7243BRZ',
  'AGFA027R24C2E2VR2', 'AM26LS31MFKB', 'XC6206P282MR-G', 'XC6215B322MR-G',
  // GSC "Discovered - currently not indexed" priority expansion, 2026-09-02.
  // Selected from the exported examples by topic fit, data completeness and
  // inventory; distributor-attributed and duplicate rows were excluded.
  '5SGXEA3K3F40C2G', '10AX022C3U19E2SG', 'ISPLSI 1016-60LT44I',
  'LC5512MV-75FN484I', '5SGXMA3H3F35C2LG', '5SGXEA5K1F40C1G',
  'LC4064B-75TN100I', '5SGXMA5H1F35C2G', '5SGXEA7N2F40C2LN',
  'M4A3-64/32-10VC48', '5SGXMA5H3F35C2LN', 'M4A3-32/32-7VI48',
  'M5LV-128/74-5VC', '1SG085HN1F43E2LG', 'XCS20XL-5TQ144C',
  'XCS30-3TQ144C', 'M4A3-384/192-12SAI', 'XC5VLX85-2FFG1153C',
  'XC5VFX70T-1FFG665I', 'M2GL150TS-1FCS536I', '5AGZME5H2F35C3NCV',
  'XC4052XL-1BG432I', '5962-0054302QXC', 'MPF300T-FCVG484E',
  '5SGSMD4E1H29I2WN', '5SGXEB5R2F40C2L', '5SGXMA3K2F40I2N',
  'XC2S100-6FG456C', 'LCMXO2-1200HC-4TG144IR1', 'A40MX04-1PLG44',
  'A3PN060-ZVQ100I', 'MP2359DJ-LF-Z', 'MKL03Z16VFK4R',
  'AD5232BRUZ10-REEL7', 'MIC2545A-2YTS', 'PIC17C752-16I/L',
  'PIC18F66J11T-I/PT', 'PIC18F87K22T-I/PT', 'AD7863ARZ-2',
  'MKL43Z128VLH4', 'ATSAM3U2CA-CU', 'MB91F467PAPMC-GS-N2K5E2',
  'BR24H64F-5ACE2', 'LDK120PU12R', 'MSP430FR59941IPN',
  'SN74AHCT574PW', 'SN74HC273PWT', 'THS4551IRGTR', 'CD74HCT109M96',
  'SN74LV74ANSR',
]);

const VERIFIED_SOURCES = {
  'LFMXO5-55T-9BBG400C': { url: 'https://www.latticesemi.com/view_document?document_id=53488', label: 'Lattice MachXO5-NX Family Data Sheet', checkedAt: '2026-12-01' },
  'EP2S60F1020C3N': { url: 'https://www.intel.com/content/www/us/en/products/details/fpga/stratix.html', label: 'Intel/Altera Stratix Series Documentation', checkedAt: '2026-12-01' },
  'LD39100PU12RY': { url: 'https://www.st.com/resource/en/datasheet/ld39100.pdf', label: 'ST LD39100 official datasheet (PDF)', checkedAt: '2026-12-01' },
  'LD56020J110R': { url: 'https://www.st.com/resource/en/datasheet/ld56020.pdf', label: 'ST LD56020 official datasheet (PDF)', checkedAt: '2026-12-01' },
  'STM32F479NIH6': { url: 'https://www.st.com/resource/en/datasheet/stm32f479ni.pdf', label: 'ST STM32F479NI official datasheet (PDF)', checkedAt: '2026-12-01' },
  'STM32F207VGT6J': { url: 'https://www.st.com/resource/en/datasheet/stm32f207vg.pdf', label: 'ST STM32F207VG official datasheet (PDF); exact J suffix requires confirmation', checkedAt: '2026-12-01' },
  'LED2001PHR': { url: 'https://www.st.com/resource/en/datasheet/led2001.pdf', label: 'ST LED2001 official datasheet (PDF)', checkedAt: '2026-12-01' },
  'SR2PARU': { url: 'https://www.st.com/resource/en/datasheet/sr2.pdf', label: 'ST SR2 official datasheet (PDF)', checkedAt: '2026-12-01' },
  'STM32F031C4T6TR': { url: 'https://www.st.com/resource/en/datasheet/stm32f031c4.pdf', label: 'ST STM32F031C4 official datasheet (PDF)', checkedAt: '2026-12-01' },
  'ADC128S102PWTSEP': { url: 'https://www.ti.com/lit/ds/symlink/adc128s102-sep.pdf', label: 'TI ADC128S102-SEP data sheet Rev. A', checkedAt: '2026-08-31' },
  'LMX2615W-MPR': { url: 'https://www.ti.com/quality-reliability-packaging-download/en-us/report?opn=LMX2615W-MPR', label: 'TI exact-OPN quality and lifecycle record', checkedAt: '2026-08-31' },
  'LMV7219M5X/NOPB': { url: 'https://www.ti.com/lit/ds/symlink/lmv7219.pdf', label: 'TI LMV7219 data sheet Rev. I', checkedAt: '2026-08-31' },
  '10M02SCU169C8G': { url: 'https://www.altera.com/products/fpga/max/10/10m02-u169/10M02SCU169C8G', label: 'Altera exact OPN product record', checkedAt: '2026-08-31' },
  '10CL025YE144I7G': { url: 'https://www.intel.com/content/www/us/en/products/docs/programmable/temperature.html', label: 'Altera Cyclone 10 LP extended-temperature device table', checkedAt: '2026-08-31' },
  'LCMXO2-1200HC-4SG32C': { url: 'https://www.latticesemi.com/view_document?document_id=38834', label: 'Lattice MachXO2 Family Data Sheet', checkedAt: '2026-12-01' },
  'LCMXO256C-3TN100C': { url: 'https://www.latticesemi.com/view_document?document_id=20010', label: 'Lattice MachXO Family Data Sheet', checkedAt: '2026-08-31' },
  'XC7Z020-1CLG400CES': { url: 'https://www.amd.com/content/dam/xilinx/support/documents/data_sheets/ds190-Zynq-7000-Overview.pdf', label: 'AMD Zynq-7000 SoC overview DS190; CES silicon requires errata review', checkedAt: '2026-08-31' },
  'EP3C80F780C6N': { url: 'https://www.intel.com/content/www/us/en/products/details/fpga/cyclone.html', label: 'Intel/Altera Cyclone Series Documentation', checkedAt: '2026-12-01' },
  'SAK-TC237LP-32F200N AC': { url: 'https://www.infineon.com/part/SAK-TC237LP-32F200N-AC', label: 'Infineon exact-part product page (active and preferred)', checkedAt: '2026-08-31' },
  'SAL-TC298TP-128F300N BC': { url: 'https://www.infineon.com/part/SAL-TC298TP-128F300N-BC', label: 'Infineon exact-part product page (active and preferred)', checkedAt: '2026-08-31' },
  'NCP13992ALDR2G': { url: 'https://www.onsemi.com/pcn/public/final-document/5HVOldLzh16UUcy2G1wbZg', label: 'onsemi final notice: NCP13992ALDR2G to NCP1399ACDR2G', checkedAt: '2026-08-31', notice: 'Official onsemi documentation identifies NCP1399ACDR2G as the successor. Confirm redesign impact and availability before ordering.' },
  'NCV4276CDS50R4G': { url: 'https://www.onsemi.com/download/data-sheet/pdf/ncv4276c-d.pdf', label: 'onsemi NCV4276C data sheet', checkedAt: '2026-08-31' },
  'NCP730BMT300TBG': { url: 'https://www.onsemi.com/pdf/datasheet/ncp730-d.pdf', label: 'onsemi NCP730 data sheet (exact 3.0 V OPN listed)', checkedAt: '2026-08-31' },
  'NCP1054ST44T3G': { url: 'https://www.onsemi.com/pcn/public/final-document/wPTQ7bl1ItJGzvW0knf-hw', label: 'onsemi discontinuance notice: replacement NCP1075STAT3G', checkedAt: '2026-08-31', notice: 'This exact ordering code is covered by an official discontinuance notice. onsemi names NCP1075STAT3G as replacement; validate circuit compatibility before substitution.' },
  'NCP1203D40R2': { url: 'https://www.onsemi.com/pdf/datasheet/ncp1203-d.pdf', label: 'onsemi NCP1203 family data sheet (40 kHz option)', checkedAt: '2026-08-31' },
  'LE2464C1XATBG': { url: 'https://www.onsemi.com/download/data-sheet/pdf/le2464c-d.pdf', label: 'onsemi LE2464C data sheet (exact ordering code listed)', checkedAt: '2026-08-31' },
  'NCV5501DT33RKG': { url: 'https://www.onsemi.com/pdf/datasheet/ncp5500-d.pdf', label: 'onsemi NCP/NCV5500 and NCV5501 data sheet (exact OPN listed)', checkedAt: '2026-08-31' },
  'XC9236A2CC4R-G': { url: 'https://product.torexsemi.com/en/series/xc9236', label: 'Torex XC9236 official series table (exact 2.25 V OPN listed)', checkedAt: '2026-08-31' },
  'XC6206P282MR-G': { url: 'https://product.torexsemi.com/en/series/xc6206', label: 'Torex XC6206 official series table (exact 2.8 V OPN listed)', checkedAt: '2026-08-31' },
  'XC6215B322MR-G': { url: 'https://product.torexsemi.com/en/series/xc6215', label: 'Torex XC6215 official series table (exact 3.2 V OPN listed)', checkedAt: '2026-08-31' },
  'TPS7A2009PDQNR': { url: 'https://www.ti.com/product/TPS7A20/part-details/TPS7A2009PDQNR', label: 'TI exact-part page (active, production)', checkedAt: '2026-08-31' },
  'TSC2101IRGZR': { url: 'https://www.ti.com/lit/ds/symlink/tsc2101.pdf', label: 'TI TSC2101 data sheet (exact OPN listed)', checkedAt: '2026-08-31', notice: 'The catalogue marks this part obsolete. Treat the data sheet as a technical reference only and verify lifecycle plus replacement options before procurement.' },
  'AM26LS31MFKB': { url: 'https://www.ti.com/product/AM26LS31M/part-details/AM26LS31MFKB', label: 'TI exact-part page (active military-grade OPN)', checkedAt: '2026-08-31' },
  'SAMRH71F20E-7GB-SR': { url: 'https://ww1.microchip.com/downloads/aemDocuments/documents/AERO/ProductDocuments/DataSheets/60001593J.pdf', label: 'Microchip SAMRH71 data sheet (exact RHA-grade OPN listed)', checkedAt: '2026-08-31', notice: 'Microchip marks this ordering combination not recommended for new designs. Confirm the approved space-grade flow and long-term supply before design-in.' },
  'S9S12P64J0MLHR': { url: 'https://www.nxp.com/products/S12P?tab=Package_Quality_Tab', label: 'NXP S12P official product table (exact OPN active)', checkedAt: '2026-08-31' },
  'AD7243BRZ': { url: 'https://www.analog.com/en/products/ad7243.html', label: 'Analog Devices AD7243 product page (AD7243BRZ in production)', checkedAt: '2026-08-31' },
  '9ZXL1951ANHGI8': { url: 'https://www.renesas.com/en/products/9zxl1951d', label: 'Renesas 9ZXL1951D successor page', checkedAt: '2026-08-31', productType: '19-output PCIe zero-delay/fanout clock buffer', notice: 'Renesas identifies 9ZXL1951D as a pin-compatible upgrade to 9ZXL1951A. Verify configuration, jitter requirements and SiTime transition support before replacing the A revision.' },
  'ISL9238BIRTZ': { url: 'https://www.renesas.com/en/products/isl9238b/part-details/isl9238birtz', label: 'Renesas exact-part page (active, tray)', checkedAt: '2026-08-31' },
  'PI3325-00-LGIZ': { url: 'https://www.vicorpower.com/products?productKey=PI3325-00-LGIZ&productType=cfg', label: 'Vicor exact-part configuration and availability page', checkedAt: '2026-08-31' },
  'L78M15CV': { url: 'https://www.st.com/resource/en/datasheet/l78m.pdf', label: 'ST L78M data sheet (exact 15 V OPN listed)', checkedAt: '2026-08-31', notice: 'The catalogue marks L78M15CV obsolete. Use the data sheet for technical reference and confirm the current ST orderable variant or a qualified alternative.' },
  'V3021SO8B+': { url: 'https://www.emmicroelectronic.com/sites/default/files/products/datasheets/3021-DS%20%28updated%20datasheet%20November%202022%29.pdf', label: 'EM Microelectronic EM3021 data sheet v3.0 (exact OPN listed)', checkedAt: '2026-08-31' },
  'HIN236CBZ': { url: 'https://www.renesas.com/en/document/dst/hin232-hin236-hin237-hin238-hin239-hin240-hin241-datasheet', label: 'Renesas HIN23x data sheet and lifecycle record', checkedAt: '2026-08-31', notice: 'Renesas states HIN236CBZ is no longer available or supported and recommends ICL3243E. Validate pinout and electrical compatibility before redesign.' },
  'XCV600-5FG676I': { url: 'https://docs.amd.com/api/khub/documents/HvSEjfs~EJScZH0n4EfDjA/content', label: 'AMD/Xilinx XCN10016 discontinuation notice (exact OPN)', checkedAt: '2026-08-31', notice: 'AMD/Xilinx lists this Virtex ordering code as discontinued with no direct replacement. Treat any supply as legacy inventory and require authenticity plus traceability controls.' },
  'XC95144XL-10CSG144C': { url: 'https://docs.amd.com/api/khub/documents/Apq5_VuQYO8FdMl_kxwWPA/content', label: 'AMD/Xilinx XC95144XL data sheet (exact OPN listed)', checkedAt: '2026-08-31' },
  'AGFA027R24C2E2VR2': { url: 'https://community.altera.com/t5/s/jgyke29768/attachments/jgyke29768/fpga-device/98800/1/INTL-N-A0024712743-1.pdf', label: 'Altera-hosted exact-OPN device-marking record', checkedAt: '2026-08-31' },
  '5SGXEA7H1F35C1G': { url: 'https://community.altera.com/t5/s/jgyke29768/attachments/jgyke29768/fpga-device/98800/1/INTL-N-A0024712743-1.pdf', label: 'Intel/Altera-hosted exact-OPN device-marking record', checkedAt: '2026-12-01' },
  'S-1132B50-M5T1U': { url: 'https://www.ablic.com/en/semicon/datasheets/power-management-ic/voltage-regulator-ldo/s-1132/', label: 'ABLIC S-1132 official series page (active NRND)', checkedAt: '2026-08-31', notice: 'ABLIC classifies the S-1132 series as active but not recommended for new designs. Confirm the current environmental-code suffix and successor path.' },
  'MSP430FR59941IPN': { url: 'https://www.ti.com/lit/ds/symlink/msp430fr59941.pdf', label: 'TI MSP430FR5994/FR59941 data sheet Rev. D', checkedAt: '2026-09-06' },
  'PIC18F87K22T-I/PT': { url: 'https://ww1.microchip.com/downloads/en/DeviceDoc/39960d.pdf', label: 'Microchip PIC18F87K22 Family Data Sheet 39960D', checkedAt: '2026-09-02' },
  'THS4551IRGTR': { url: 'https://www.ti.com/lit/ds/symlink/ths4551.pdf', label: 'TI THS4551 data sheet Rev. D', checkedAt: '2026-09-02' },
  'AD7863ARZ-2': { url: 'https://www.analog.com/media/en/technical-documentation/data-sheets/ad7863.pdf', label: 'Analog Devices AD7863 data sheet Rev. B', checkedAt: '2026-09-02' },
  'MP2359DJ-LF-Z': { url: 'https://www.monolithicpower.com/en/products/power-management/switching-converters-controllers/step-down-buck/converters/mp2359.html', label: 'MPS MP2359 official product page and data sheet', checkedAt: '2026-09-06', manufacturerStatus: 'Not recommended for new designs (NRFND)', notice: 'MPS states that MP2359 remains in production for existing customers but is not recommended for new designs. MPS lists MP2331HGTL-Z as an alternative; its ratings, topology and package differ, so it is a redesign candidate rather than a drop-in replacement.' },
  'LDK120PU12R': { url: 'https://www.st.com/resource/en/datasheet/ldk120.pdf', label: 'ST LDK120 official datasheet (PDF)', checkedAt: '2026-12-01' },
  'MC74F253D': { url: 'https://www.ti.com/pdfs/logic/logiccrossref.pdf', label: 'TI logic cross-reference: MC74F253D obsolete', checkedAt: '2026-08-31', notice: 'The exact Motorola MC74F253D is listed obsolete. Do not treat a same-function 74F253 as pin-, timing- or qualification-compatible without review.' },
  'LS1240A': { url: 'https://www.digikey.com/en/products/detail/stmicroelectronics/LS1240A/1663535', label: 'DigiKey exact-part lifecycle record and archived ST data sheet', checkedAt: '2026-08-31', notice: 'This exact ST ordering code is obsolete and no longer manufactured. Treat offers as legacy stock and require traceability.' },
};

const EDITORIAL_DETAILS = {
  'MSP430FR59941IPN': {
    overview: [
      'MSP430FR59941IPN is an 80-pin LQFP ordering code for the MSP430FR59941 microcontroller. TI’s device table specifies a 16 MHz MSP430 CPU, 256 KB plus 0.5 KB of FRAM, 8 KB SRAM, a low-energy accelerator (LEA), AES, DMA, a 12-bit SAR ADC, 68 I/Os and four eUSCI_A plus four eUSCI_B serial modules.',
      'The large FRAM space is useful when an application writes configuration, counters or logs frequently, but FRAM capacity alone does not make this interchangeable with a Flash-based MSP430. Firmware must be checked for memory mapping, linker placement, clock setup, peripheral instances and any LEA-dependent signal-processing code.',
      'TI’s device comparison identifies a practical difference between MSP430FR59941 and MSP430FR5994: FR59941 uses an I2C bootstrap loader, while FR5994 uses a UART bootstrap loader. For the IPN ordering code, confirm the 80-pin PN package, bootstrap interface and every muxed pin against the board and production-programming fixture.',
    ],
    applications: ['Low-power data logging with frequent nonvolatile writes', 'Portable instrumentation and sensor processing', 'Metering and condition-monitoring controllers'],
    engineeringNotes: ['256 KB plus 0.5 KB of FRAM is nonvolatile working storage; verify linker sections and write behavior during migration.', 'MSP430FR59941 uses an I2C BSL, whereas MSP430FR5994 uses UART BSL; check the programming fixture and field-update path.', 'Audit every peripheral pin assignment because the 80-pin member exposes a different I/O set from smaller package options.'],
  },
  'PIC18F87K22T-I/PT': {
    overview: [
      'PIC18F87K22T-I/PT is the tape-and-reel, industrial-temperature, 80-pin TQFP ordering code in Microchip’s PIC18F87K22 family. The device provides 128 KB of Flash program memory and 4 KB of data RAM; the 80-pin PIC18F8xK22 members expose nine bidirectional I/O ports.',
      'Within the same family, memory size, package pin count, I/O-port count, CCP resources and ADC channel count vary. Microchip lists 16 ADC channels for the 80-pin group, while 64-pin members use a different channel and port arrangement, so firmware compatibility does not establish board compatibility.',
      'A replacement review should compare configuration bits, oscillator source, programming/debug connections, analog pin allocation and every peripheral instance used by the firmware. The complete suffix matters: T denotes reel packaging, I is the industrial grade and PT identifies the physical package.',
    ],
    applications: ['Legacy 8-bit control platforms requiring high pin count', 'Industrial panels and multi-channel control boards', 'Maintenance of established PIC18F87K22 firmware bases'],
    engineeringNotes: ['Do not substitute a 64-pin PIC18F6xK22 solely because the CPU and memory look similar.', 'Check ADC channel mapping and digital/analog pin configuration at reset.', 'Rebuild against the exact device header and confirm configuration words before production programming.'],
  },
  'THS4551IRGTR': {
    overview: [
      'THS4551IRGTR is the reel-packed RGT-package version of TI’s single-channel, fully differential amplifier. TI specifies 150 MHz closed-loop bandwidth, 220 V/µs typical slew rate, 3.3 nV/√Hz typical flat-band voltage noise and a 2.7 V to 5.4 V total supply range.',
      'Its main role is converting or conditioning a signal for a differential ADC input, but bandwidth alone is not a valid selection criterion. The ADC full-scale range, required output common-mode voltage, acquisition kickback, antialias filter, feedback network and settling time must be designed together.',
      'The IRGTR suffix identifies the 16-pin RGT VQFN reel option. TI also offers different packages, and their thermal behavior and evaluation layouts are not interchangeable with the production footprint.',
    ],
    applications: ['Single-ended to differential ADC drive', 'Precision data-acquisition front ends', 'Motor encoder and position-sensing signal chains'],
    engineeringNotes: ['Set output common mode to the ADC requirement; do not infer it from signal amplitude.', 'Check settling at the actual gain, load and filter values, not only the headline bandwidth.', 'Use a symmetrical feedback and output network to preserve differential balance and distortion performance.'],
  },
  'AD7863ARZ-2': {
    overview: [
      'AD7863ARZ-2 is the 0 V to 2.5 V input-range version of Analog Devices’ dual 14-bit simultaneous-sampling SAR ADC in the wide SOIC package. Two track-and-hold paths sample together, and the device completes both conversions in 5.2 µs for throughput up to 175 kSPS.',
      'The four analog inputs are arranged as two selectable pairs. A0 low selects VA1 and VA2; A0 high selects VB1 and VB2. The two inputs in the selected pair are sampled simultaneously, preserving their relative phase instead of scanning them through one track-and-hold.',
      'The “-2” suffix is electrically significant: AD7863-10 and AD7863-3 use different bipolar input ranges. A substitution must also account for the 14-bit parallel bus, CONVST/BUSY timing, reference drive, input source impedance and acquisition settling.',
    ],
    applications: ['Two-axis motor current or position acquisition', 'Simultaneous voltage and current measurement', 'Legacy parallel-bus industrial data acquisition'],
    engineeringNotes: ['AD7863ARZ-2 accepts the unipolar 0 V to 2.5 V range; do not replace it with another range suffix without redesigning the front end.', 'Budget the complete 5.2 µs conversion and parallel-read timing in the controller interface.', 'Preserve the reference decoupling and source-settling conditions used for 14-bit accuracy.'],
  },
  'MP2359DJ-LF-Z': {
    overview: [
      'MP2359DJ-LF-Z is a TSOT23-6 asynchronous step-down converter rated by MPS for a 4.5 V to 24 V operating input range, 1.2 A peak output current and fixed 1.4 MHz switching. Its adjustable feedback range supports outputs from 0.81 V to 15 V.',
      'Because this is an asynchronous topology, the design requires an external catch diode as well as a correctly rated inductor and input/output capacitors. The 1.2 A figure is a peak rating; allowable continuous load depends on input/output ratio, ripple current, diode loss, thermal layout and ambient conditions.',
      'MPS currently marks MP2359 not recommended for new designs and points to MP2331HGTL-Z as an alternative. That newer device is a 2 A synchronous converter in a different package, so adopting it requires schematic, compensation, footprint and thermal review.',
    ],
    applications: ['Legacy 12 V or 24 V point-of-load rails', 'Pre-regulation ahead of an LDO', 'Distributed power and compact bias supplies'],
    engineeringNotes: ['Select the catch diode for worst-case reverse voltage, peak current and thermal loss.', 'Calculate inductor saturation current from peak ripple, not from nominal load alone.', 'Treat MP2331HGTL-Z as a redesign option, not a pin-compatible replacement.'],
  },
  'LDK120PU12R': {
    overview: [
      'LDK120PU12R is the fixed 1.2 V member of ST’s LDK120 200 mA low-noise LDO family. The family operates from 1.9 V to 5.5 V; ST specifies 100 mV typical dropout at 100 mA and support for a 1 µF ceramic output capacitor.',
      'The low dropout number is specified at a particular load, so the input rail still needs margin for worst-case load, temperature, tolerance and transient conditions. For a 1.2 V rail, also verify that startup sequencing and downstream absolute-maximum limits are satisfied.',
      'The PU package code must be matched to the board footprint; other LDK120 package variants are not mechanically interchangeable. Shutdown, quiescent current, current limit and thermal protection should be checked under the actual enable and fault behavior of the system.',
    ],
    applications: ['Low-noise 1.2 V sensor and analog rails', 'Battery-powered embedded electronics', 'Post-regulation of a switching supply'],
    engineeringNotes: ['Maintain enough VIN headroom at maximum load and temperature; typical dropout is not a design limit.', 'Place the required ceramic capacitor close to the output and ground pins.', 'Verify the exact PU footprint and thermal path before replacing another LDK120 package option.'],
  },
};

const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
function usefulSpecs(product, limit = 3) {
  return extractHighlightSpecs(product.specs, limit).map(([key, value]) => `${key}: ${value}`);
}

function selectionGuidance(category) {
  if (/FPGA|CPLD|System On Chip/i.test(category)) return [
    'Confirm logic resources, embedded memory and clocking resources against the implemented design.',
    'Match the full speed, temperature and package suffix; devices in the same family are not automatically pin-compatible.',
    'Check I/O-bank voltages, supported standards and the required vendor toolchain before substitution.',
  ];
  if (/Microcontroller/i.test(category)) return [
    'Verify core, Flash/RAM size, peripheral instances and clock limits against the existing firmware.',
    'Match package, pinout, temperature grade and boot/programming requirements before substitution.',
    'Review the current datasheet, errata and product-change notices before a new design-in.',
  ];
  if (/Regulator|DC-DC|AC-DC/i.test(category)) return [
    'Confirm input range, fixed or adjustable output, load current and transient requirements.',
    'Check dropout or switching topology, compensation, thermal resistance and protection behavior.',
    'A package match alone does not establish electrical or pin compatibility.',
  ];
  if (/Clock|PLL|Synthesizer/i.test(category)) return [
    'Confirm input reference, output count/type, frequency range and phase-noise or jitter budget.',
    'Check register configuration, power rails and output termination before replacing a clock device.',
    'Use the exact ordering code when validating package and temperature grade.',
  ];
  if (/ADC|DAC/i.test(category)) return [
    'Confirm resolution, sample/update rate, reference architecture and digital interface.',
    'Review input/output range, linearity, noise and settling requirements in the target circuit.',
    'Match package, pinout and grade; similar converter names do not imply drop-in compatibility.',
  ];
  if (/EEPROM|Memory/i.test(category)) return [
    'Confirm density, organization, interface voltage, timing and endurance requirements.',
    'Match package, pinout and temperature grade before treating another memory as a replacement.',
    'Check write-protection and addressing behavior against the board and firmware.',
  ];
  return [
    'Match the complete ordering code, package, pinout and operating grade.',
    'Validate electrical limits and functional behavior against the latest manufacturer documentation.',
    'Confirm lifecycle, date-code and traceability requirements before approving a source.',
  ];
}

function productRole(category) {
  if (/FPGA|CPLD|System On Chip/i.test(category)) return 'programmable-logic designs where device density, I/O banking, clocking, configuration flow, package escape, and toolchain support must be evaluated together';
  if (/Microcontroller/i.test(category)) return 'embedded-control designs where firmware compatibility, memory capacity, peripheral allocation, clocking, and board-level pinout are all part of the device choice';
  if (/Regulator|DC-DC|AC-DC/i.test(category)) return 'power-rail designs where operating range, load demand, transient response, thermal margin, protection behavior, and layout determine suitability';
  if (/Clock|PLL|Synthesizer/i.test(category)) return 'clock-tree designs where the reference source, output format, frequency plan, jitter budget, termination, and configuration must be checked as one system';
  if (/ADC|DAC/i.test(category)) return 'mixed-signal designs where resolution, throughput, reference circuitry, noise, interface timing, and board layout affect achievable performance';
  if (/EEPROM|Memory/i.test(category)) return 'memory designs where organization, interface timing, voltage, endurance, retention, package, and firmware behavior must match the target system';
  if (/Amplifier|Comparator/i.test(category)) return 'analog signal-chain designs where input range, noise, bandwidth, offset, output drive, stability, and supply conditions determine the real circuit performance';
  if (/Interface|Driver|Transceiver/i.test(category)) return 'interface designs where signal standard, channel direction, loading, timing, protection, and system-level interoperability must be verified';
  return 'electronic designs where the exact electrical limits, function, package, pinout, operating grade, and lifecycle must match the approved bill of materials';
}

function buildEditorialOverview(product, { category, maker, verified, facts, guidance, obsolete }) {
  const pn = clean(product.partNumber);
  const packageName = clean(product.packageType);
  const identity = [
    `${pn} is a ${category} listed for ${maker}.`,
    packageName ? `The catalogue package is ${packageName}.` : '',
    facts.length ? `Available product data highlights ${facts.join('; ')}.` : '',
  ].filter(Boolean).join(' ');

  const evaluation = `${pn} is relevant to ${productRole(category)}. ${guidance[0]} ${guidance[1]}`;
  const sourcing = obsolete
    ? `${pn} is recorded as a legacy or obsolete item in the catalogue. Before procurement, verify the exact top marking, package, date code, traceability, storage history, and test requirements; functional similarity alone is not evidence of a safe substitute.`
    : `Before approving ${pn} for production, confirm the complete ordering suffix, lifecycle status, package and temperature grade against current manufacturer documentation. RFQ availability should also be reconfirmed for quantity, date code, lead time, provenance, and inspection requirements.`;
  const sourceNote = verified
    ? `The technical reference linked below was checked on ${verified.checkedAt}; use it together with the latest datasheet, errata, PCN/PDN, and package documentation for the exact ordering code.`
    : `Use the latest manufacturer datasheet, errata, PCN/PDN, and package documentation for the exact ordering code before design-in or substitution.`;

  return [identity, evaluation, `${sourcing} ${sourceNote}`];
}

export function getCoreProductSeo(product) {
  if (!CORE_PRODUCT_SEO_PARTS.has(product?.partNumber)) return null;
  const pn = product.partNumber;
  const maker = clean(product.manufacturer);
  const verified = VERIFIED_SOURCES[pn] || null;
  const category = clean(verified?.productType || product.category?.name) || 'Electronic Component';
  const packageName = clean(product.packageType);
  const obsolete = ['obsolete', 'eol'].includes(product.status);
  const facts = usefulSpecs(product);
  const editorial = EDITORIAL_DETAILS[pn] || null;
  const detailedTitle = `${pn} ${category} — Datasheet & Specs`;
  const title = detailedTitle.length <= 50 ? detailedTitle : `${pn} Datasheet & Specs`;
  const closing = obsolete ? 'Check lifecycle and sourcing options.' : 'Check specifications and request a quote.';
  const descriptionParts = [`${pn} ${category} by ${maker}.`];
  for (const detail of [packageName && `${packageName} package.`, ...facts.map(fact => `${fact}.`)]) {
    if (detail && clean([...descriptionParts, detail, closing].join(' ')).length <= 158) descriptionParts.push(detail);
  }
  descriptionParts.push(closing);
  const description = clean(descriptionParts.join(' '));
  const guidance = selectionGuidance(category);
  const overview = editorial?.overview || buildEditorialOverview(product, { category, maker, verified, facts, guidance, obsolete });
  const faqs = editorial ? [
    { q: `What distinguishes ${pn} for design selection?`, a: editorial.overview[0] },
    { q: `What must be checked when integrating ${pn}?`, a: editorial.engineeringNotes.join(' ') },
    { q: `Can ${pn} be replaced by a similar ordering code?`, a: `${guidance[0]} ${guidance[1]} Review the exact ordering suffix and the manufacturer reference linked on this page.` },
  ] : [];
  return {
    title,
    description,
    productType: category,
    keywords: [pn, `${pn} datasheet`, `${pn} specifications`, `${pn} pinout`, `${pn} package`, `${pn} lifecycle status`, `${pn} replacement`, `${pn} price`, `${pn} stock`, `${maker} ${pn}`, `${pn} ${category}`],
    facts,
    guidance,
    overview,
    applications: editorial?.applications || [],
    engineeringNotes: editorial?.engineeringNotes || [],
    faqs,
    source: verified,
    manufacturerStatus: verified?.manufacturerStatus || null,
    notice: verified?.notice || null,
    batch: 'core-products-2026-08-31',
  };
}
