// One-off: trim published posts' seoDesc to <=160 chars so Google stops
// truncating them mid-sentence. Excerpts (on-page deck copy) are left as-is.
// Each rewrite keeps the original's key terms and front-loads the hook.
import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();
const dryRun = process.argv.includes('--dry-run');

const FIXES = {
  'ldo-cross-reference-guide':
    'Cross-reference tables miss what breaks LDO substitutions: output capacitor stability, DC bias derating, quiescent current, dropout headroom and thermals.',
  'op-amp-equivalent-selection':
    'Op-amp substitutions fail on minimum stable gain, common-mode range, bias current and capacitive load — not headline specs. Worked examples and a checklist.',
  'supervisor-reset-ic-selection-guide':
    'Reset timeout, threshold tolerance, output type and watchdog behaviour decide whether a supervisor swap is safe. With worked maths and a verification plan.',
  'understanding-mlcc-capacitors-guide':
    'MLCC selection explained: C0G vs X7R vs Y5V, why DC bias can halve capacitance, ageing, case-size trade-offs, cracking risk and part-number decoding.',
  'sourcing-xilinx-spartan-6-guide':
    'Spartan-6 sourcing: decoding XC6SLX part numbers, what speed and temperature suffixes cost in availability, BGA counterfeit risk and the ISE toolchain.',
  'analog-power-second-sourcing-guide':
    'How to second-source LDOs, DC-DC regulators, supervisors and op-amps: three tiers of equivalence, worked thermal examples and a qualification workflow.',
  'clock-generator-pll-sourcing':
    'Replacing a clock generator or PLL: LVDS vs LVPECL vs HCSL termination, period vs RMS phase jitter, the ADC SNR formula and configuration hazards.',
  'mcu-second-source-cross-reference-guide':
    'Pin-compatible is not drop-in. What must match when second-sourcing an MCU: peripheral errata, flash timing, ADC accuracy, startup and toolchain.',
  'how-to-choose-right-fpga':
    'Choosing an FPGA on logic cells alone is how projects fail. I/O count, clocking, hard blocks, toolchain licensing, packaging and lifecycle all constrain it.',
  'altera-max-cpld-replacement-paths':
    'MAX 7000 and MAX 3000 are almost entirely obsolete: decoding EPM part numbers, the 5V tolerance problem, Quartus version cliffs and realistic replacements.',
  'lattice-machxo-ecp-sourcing':
    'Lattice MachXO, MachXO2/3, ECP and ispMACH sourcing: decoding LCMXO and LFE part numbers, instant-on vs SRAM configuration and realistic migration paths.',
  'sourcing-altera-cyclone-legacy':
    'Cyclone through Cyclone IV sourcing in 2026: decoding EP1C/EP2C/EP3C/EP4CE part numbers, Quartus version cliffs and when migration beats a last-time-buy.',
  'dc-dc-regulator-replacement-guide':
    'A switcher swap moves the whole power stage: topology, frequency, inductor, light-load mode, compensation and EMI — with worked ripple and saturation maths.',
  'actel-proasic-sourcing-guide':
    'Actel ProASIC3, IGLOO and ProASIC Plus sourcing: why flash FPGAs suit long-life designs, decoding A3P and AGL part numbers and the Libero version problem.',
};

let failed = false;
for (const [slug, desc] of Object.entries(FIXES)) {
  if (desc.length < 70 || desc.length > 160) {
    console.error(`LENGTH FAIL ${slug}: ${desc.length} chars`);
    failed = true;
  }
}
if (failed) process.exit(1);

for (const [slug, desc] of Object.entries(FIXES)) {
  if (dryRun) {
    console.log(`DRY ${slug} -> (${desc.length}) ${desc}`);
    continue;
  }
  const res = await prisma.blogPost.updateMany({
    where: { slug, status: 'published' },
    data: { seoDesc: desc },
  });
  console.log(`${res.count === 1 ? 'OK ' : 'MISS'} ${slug} (${desc.length} chars)`);
}

await prisma.$disconnect();
