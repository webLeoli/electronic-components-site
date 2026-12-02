# Stratix V part-page template (parameter-driven)

Implementation: `sv_facts.py` (verified fact tables + ordering-code decoder) -> `gen_parts.py` (slot filling) -> `check_desc.py` (validation). This document is generated from the same code by `build_template_md.py`, so the snippet banks below are exactly what the generator uses.

## 1. Principles

1. **Facts come only from the decoded ordering code and Altera tables.** Every number on the page is looked up from `sv_facts.py` (SV51001 family plan, SV53001 datasheet, PDN lists). If a field is not in the tables (e.g. package code F46, suffix W/CV/AA, M-grade temperature range), the slot is **omitted**, never guessed.
2. **No stock counts, no prices, no guarantees.** The page carries an RFQ call-to-action only.
3. **Lifecycle text is evidence-based per PN:** the exact PDN that lists the code (with dates and the replacement code), or for G-suffix codes the PDN that named it as a replacement, plus the owner's "Stratix V = obsolete" policy.
4. **Variation comes from data first, wording second.** Sentences that depend on attributes (device rank and package options, temperature-grade guidance, speed-grade guidance, RoHS guidance, core VCC) differ between PNs because the facts differ. Wording banks (picked by a stable hash of the PN) only vary the phrasing of shared facts.
5. **Applications are not repeated on every part page.** Altera's own target-market wording lives on the series page, so part pages do not repeat generic use-case text.

## 2. Input fields (from the decoder)

| Slot | Source | Example (5SGXEA7K2F40C2) |
|---|---|---|
| `{pn}` | catalogue | 5SGXEA7K2F40C2 |
| `{vname} / {vdesc}` | chars 3-4 (GX/GT/GS/E) | GX / 14.1-Gbps transceivers |
| `hard IP (M/E)` | char 5 (not on E variant) | E = extended, 2 or 4 PCIe hard IP |
| `{base}` | member code -> device | 5SGXA7 |
| `{le}, {alms}, regs` | SV51001 Table 3 | 622K, 234,720, 939K |
| `{m20k_blocks}, {m20k_mbit}` | SV51001 | 2,560 / 50 Mbit |
| `{mult18}, {mult27}` | SV51001 | 512 / 256 |
| `{xcvr}` | letter E/H/K/N/R | K = 36 |
| `{pma} -> rate` | SV53001 Table 1/2 | 2 -> 12.5 Gbps |
| `package` | F/H + 29/35/40/43/45 | F40 = FBGA 1517 pins, 40 x 40 mm |
| `{gpio}, {lvds}` | SV51001 package rows (device x package x transceiver count) | 696 / 174 |
| `{tname}, range` | C / I (M: range omitted) | commercial, 0 to 85 °C junction |
| `{core}` | last digit | 2 |
| `{vcc}` | SV53001 Table 6 by grade | 0.90 V |
| `L, RoHS` | suffix: L, N/G/P, YY, ES | none |
| `PDN evidence` | PDN1825 / PDN2007 / PDN2009 OPN lists | PDN2009 -> replacement 5SGXEA7K2F40C2G |
| `migration peers` | SV51001 Table 6 | 5SGXA3...5SGSD8 (spec table) |

## 3. Page skeleton

```
<title>   {PN} Stratix V {variant} FPGA, {LE}K LE, {pkg}{pins} {FBGA|Hybrid FBGA} | RFQ     (3 formulas, <= 65 chars)
<meta>    {PN}: obsolete Altera Stratix V {variant} FPGA, {LE}K LEs, {xcvr} transceivers, {pkg}, {temp} grade. ...  (3 formulas, 120-160 chars)
<h1>      {PN} - Altera Stratix V {variant} FPGA
Lifecycle badge: OBSOLETE  (+ PDN number, or 'G replacement for X')
Description (120-200 words), sentence order:
  1 INTRO       variant, device, LE/ALM, transceivers            [bank INTRO]
  2 DEVICE      rank in variant + package/transceiver options   [derived from tables]
  3/4 PKG + RES (order swapped by hash)                          [banks PKG, RES]
  5 GRADE       temp grade, core grade, PMA grade+rate, L, VCC   [bank GRADE]
  6 TEMP ADV    grade-specific substitution guidance (+ range)   [ADV_TEMP by C/I/M]
  7 VCC ALT     only C2L/I2L: 0.90 V legacy-board note           [ADV_VCC_ALT]
  8 SPEED ADV   by core grade 1-4                                [ADV_SPEED]
  9 ROHS ADV    by suffix G / N / none                           [ADV_ROHS]
 10 LIFECYCLE   PDN-specific                                     [lifecycle()]
 11 MIGRATION   same-footprint devices (optional)                [bank MIG]
 12 CTA         RFQ + 'can arrange' inspection                   [bank CTA]
Length guard: if > 200 words drop in order: MIGRATION, ROHS ADV, SPEED ADV, VCC ALT, RES, DEVICE
Spec table: always rendered (all decoded fields, migration peers, sources)
Sibling block: links to other codes of the same device (different grade/suffix) + PDN replacement
```

## 4. Snippet banks (exact text used by the generator)

**INTRO**

1. {pn} is an Altera Stratix V {vname} FPGA on TSMC's 28-nm process, built around the {base} device with {le}K logic elements ({alms} ALMs){xc_intro}.
2. The {pn} belongs to Altera's 28-nm Stratix V {vname} variant ({vdesc}). As the {base} device it provides {le}K logic elements, {alms} adaptive logic modules{xc_intro}.
3. Altera's {pn} is a Stratix V {vname} device: {le}K logic elements, {alms} ALMs{xc_intro}, fabricated on a 28-nm TSMC process.
4. Built on 28-nm TSMC silicon, {pn} is a {base} member of the Stratix V {vname} line, offering {le}K logic elements ({alms} ALMs){xc_intro}.
5. Ordering code {pn} identifies a Stratix V {vname} FPGA from Altera based on the {base} device: {le}K logic elements, {alms} ALMs{xc_intro}.
6. {pn} (Altera Stratix V {vname}, {base}) is a 28-nm FPGA with {le}K logic elements, {alms} ALMs{xc_intro}.

**RES (memory / DSP)**

1. Embedded resources include {m20k_mbit} Mbit of M20K block RAM ({m20k_blocks} blocks) and {mult18} 18x18 ({mult27} 27x27) variable-precision multipliers.
2. The fabric carries {m20k_blocks} M20K memory blocks ({m20k_mbit} Mbit) plus {mult18} variable-precision 18x18 multipliers, configurable as {mult27} 27x27.
3. For memory and arithmetic it has {m20k_mbit} Mbit of M20K RAM and {mult18} 18x18 multipliers ({mult27} in 27x27 mode).
4. On-chip memory totals {m20k_mbit} Mbit across {m20k_blocks} M20K blocks; the DSP fabric offers {mult18} 18x18 or {mult27} 27x27 multipliers.
5. Its DSP and RAM budget: {mult18} 18x18 multipliers ({mult27} at 27x27) and {m20k_blocks} M20K blocks totalling {m20k_mbit} Mbit.

**PKG**

1. It comes in a {pins_txt}{pkgname}{body_txt}{io_txt}.
2. The package is a {pins_txt}{pkgname}{body_txt}{io_txt}.
3. Packaging: {pins_txt}{pkgname}{body_txt}{io_txt}.
4. Physically it is a {pins_txt}{pkgname}{body_txt}{io_txt}.

**GRADE**

1. It is {a_tname}-grade part with core speed grade {core}{pma_txt}{lp_txt}{vcc_txt}.
2. Ordering-code fields: {tname} temperature, fabric speed grade {core}{pma_txt}{lp_txt}{vcc_txt}.
3. Grade: {tname}; core speed grade {core}{pma_txt}{lp_txt}{vcc_txt}.
4. The {grade} suffix means {tname} temperature and core speed grade {core}{pma_txt}{lp_txt}{vcc_txt}.

**ADV_TEMP[C]**

1. C-grade parts are rated 0 to 85 °C junction; an I-grade code can usually cover a C-grade BOM line, but not the reverse.
2. Its commercial rating is 0 to 85 °C junction, so it should not be used against an industrial-grade BOM line.

**ADV_TEMP[I]**

1. As an I-grade part it is rated -40 to 100 °C junction; C-grade codes are not a like-for-like substitute.
2. Industrial rating: -40 to 100 °C junction, wider than the 0 to 85 °C of the C-grade siblings.

**ADV_TEMP[M]**

1. Military (M) codes were special-order parts; confirm the temperature range with the factory documentation.

**ADV_VCC_ALT (C2L / I2L only)**

1. Altera notes {grade} parts can also run at 0.90 V on boards designed for the non-L grade.

**ADV_SPEED[grade 1]**

1. Grade 1 is the fastest core grade, so any slower substitute needs a repeat Quartus timing sign-off.
2. As a grade-1 (fastest) part it has the fewest alternates; slower grades need timing re-verification.

**ADV_SPEED[grade 2]**

1. Changing from grade 2 alters both timing and, for some codes, the core-supply level, so check both.
2. Grade 2 sits between the fastest (1) and slower (3, 4) fabrics; any grade change needs timing re-closure.

**ADV_SPEED[grade 3]**

1. A faster grade can often replace grade 3 after a timing re-run and a core-supply check.
2. If grade 3 is short, a faster grade may be evaluated, provided timing and VCC are re-checked.

**ADV_SPEED[grade 4]**

1. Grade 4 is the slowest core grade, so faster grades are the usual alternates after timing and VCC checks.
2. Faster grades (3, 2) are typical alternates for a grade-4 code, subject to a timing re-run.

**ADV_ROHS**

1. [G] Per Intel, G codes use the same silicon as the N codes and are generally form, fit and function equivalent.
2. [N] N (RoHS5) means leaded first-level bumps; Intel calls its G replacement generally form, fit and function equivalent.
3. [no RoHS letter] With no RoHS letter, it has leaded balls and tin-lead bumps, which matters for the assembly process.

**MIG (migration, optional)**

1. Per Altera's migration table, {npeers} other Stratix V device(s) share this footprint ({peers}); confirm with the Quartus Pin Migration View.
2. Altera lists footprint migration in this package with {peers}; verify with the Pin Migration View before substituting.
3. Same-footprint devices per Altera's migration table: {peers} (check pin migration in Quartus before relying on it).

**CTA**

1. Send quantity, date-code and packaging requirements for a quote; third-party visual, X-ray or electrical checks can be arranged if required.
2. Request a quote with your quantity and any date-code limits; independent inspection (marking, X-ray, JTAG ID read) can be arranged on request.
3. Submit an RFQ with quantity and traceability needs; on request we can arrange independent lab inspection before shipment.
4. Send an RFQ stating quantity and acceptable date codes; we will report available sources and can arrange independent inspection on request.
5. For an RFQ, include quantity, target date codes and whether third-party testing is needed; we can arrange it on request.

**CONTEXT (applications; used on series page only, kept for families without a series page)**

1. Altera positioned Stratix V {vname} for {apps}.
2. Altera's own target list for the {vname} variant was {apps}.
3. Stratix V {vname} was aimed by Altera at {apps}.

**LIFECYCLE** (function `lifecycle()`): three phrasings each for (a) PDN1825 GT codes, (b) codes listed in PDN2007/PDN2009 with dates and the replacement code, (c) G-suffix replacement codes (names the original code and PDN, then the owner's obsolete policy and the advice to confirm factory status).

## 5. Spec-table template

| Attribute | Value rule |
|---|---|
| Manufacturer | Altera |
| Family / variant | Stratix V {variant} ({vdesc}) |
| Device (member) | {base} |
| Embedded hard IP variant | M/E text (omitted for E variant) |
| Logic elements / ALMs / Registers | table lookup |
| M20K memory | {blocks} blocks / {Mbit} Mbit |
| Variable-precision multipliers | {18x18} / {27x27} |
| Fractional PLLs | table lookup (A3/D4: '20 (24 in F1517)') |
| Transceivers | count (GT: 4 x 28.05 + 32 x 12.5 Gbps; E: None) |
| Transceiver speed grade | PMA grade - max rate (omitted if not in datasheet) |
| User I/O / LVDS | package-row lookup; omitted if combination not in SV51001 (e.g. RH40, F46) |
| Package | type, code, pins, body mm, 1.0 mm pitch |
| Operating temperature | C/I with junction range; M: 'see factory data' |
| Core speed grade | {core} (1 = fastest) |
| Power option | Low-power (L) if present |
| RoHS code | N / G / P / none |
| Lifecycle | Obsolete - PDN number (+ replacement) or G-replacement note |
| Footprint migration | SV51001 Table 6 peers |
| Design software | Quartus II / Quartus Prime Standard (not Pro) |
| Data source | SV51001, SV53001, PDN notices |

## 6. Where the template must NOT be used

- Codes the decoder cannot parse (20 special Stratix V codes such as 5SGXAF40NAB, 5SGSMF35LNAA: 'Upon request' factory codes in PDN2007). Give them a short manual page: PN, 'special-order Stratix V code listed in PDN2007', RFQ.
- Codes with fields missing from the tables (F46 package, RH40 combination, M grade). The generator omits those fields automatically; spot-check these pages by hand.

## 7. Duplication strategy for sibling codes

Of the 3,515 Stratix V codes, many differ only in temperature grade, speed grade or suffix. The generator makes these differences explicit (grade, VCC, substitution and RoHS sentences, PDN-specific lifecycle text). A stress test of 600 random catalogue PNs measured median 5-gram Jaccard 0.07 between different devices and 0.15 between codes of the same device, with a maximum of 0.67 for codes that differ only in speed grade. If Search Console later shows that only one code of a group earns impressions, consider consolidating (a canonical group page per device + package + speed grade that lists all suffix variants). Base that decision on data; do not do it pre-emptively.