# Altera Stratix V FPGAs (GX, GT, GS, E): Specifications, Part Number Decoder and Obsolete-Part Sourcing

Stratix V is Altera's 28-nm high-end FPGA family. fpgacenter lists it as **obsolete** and quotes the parts on request for sustaining engineering, repair and last-time-buy shortfalls. This page covers how the variants differ, the published specification ranges, how to decode the ordering code, and what to check before you buy.

## What Stratix V is

Altera announced Stratix V on April 19, 2010, as its first 28-nm FPGA family. The devices are made on TSMC's 28-nm high-performance process, and Altera planned first samples for early 2011. The family was built for bandwidth-heavy systems. It combines serial transceivers, hard PCI Express Gen3 IP (x1 to x8, in an "Embedded HardCopy Block"), variable-precision DSP blocks and M20K memory with hard ECC. Core supply is 0.85 V or 0.90 V, depending on speed grade. Altera also offered a migration path to HardCopy V ASICs for volume production.

## The four variants: GX, GT, GS and E

| Variant | Devices | What sets it apart |
|---|---|---|
| **Stratix V GX** | 5SGXA3, A4, A5, A7, A9, AB, B5, B6, B9, BB | Up to 66 transceivers at up to 14.1 Gbps; the general-purpose, high-bandwidth variant |
| **Stratix V GT** | 5SGTC5, C7 | 4 x 28.05-Gbps GT channels plus 32 x 12.5-Gbps GX channels |
| **Stratix V GS** | 5SGSD3, D4, D5, D6, D8 | DSP-oriented: up to 3,926 18x18 (1,963 27x27) multipliers, with 14.1-Gbps transceivers |
| **Stratix V E** | 5SEE9, 5SEEB | Highest logic density (up to 952K LEs), no transceivers |

Within GX and GS, the letter after the variant shows how much embedded hard IP the device has. **M (mainstream)** devices have exactly one PCIe hard IP block. **E (extended)** devices have two or four, depending on the device and package. The E variant has no transceivers, so that letter is absent from its codes.

## Key specifications at a glance

Ranges below are from Altera's Stratix V Device Overview family-plan tables and the Stratix V Device Datasheet.

| Feature | Range across the family |
|---|---|
| Logic elements | 236K (5SGSD3) to 952K (5SGXAB, 5SGXBB, 5SEEB) |
| ALMs | 89,000 to 359,200 |
| M20K embedded memory | 13 to 52 Mbit |
| Variable-precision multipliers (18x18) | 512 to 3,926 (5SGSD8) |
| Transceivers | 12 to 66 (GX/GS, up to 14.1 Gbps); GT: 4 x 28.05 Gbps + 32 x 12.5 Gbps |
| User I/O (excluding transceivers) | 360 to 840, with up to 210 full-duplex LVDS channels (1.6 Gbps) |
| External memory | DDR3 up to 1,066 MHz, up to six x72 DIMM interfaces (device-dependent) |
| Packages | FineLine BGA F1152, F1517, F1760, F1932; Hybrid FineLine BGA H780, H1517, H1760; 1.0 mm ball pitch |
| Core speed grades | 1 (fastest) to 4; industrial parts are offered in grades 2 to 4 |
| Transceiver speed grades | GX/GS: 1 = 14.1, 2 = 12.5, 3 = 8.5 Gbps. GT: 2 = 28.05 Gbps, 3 = 25.78 Gbps (GT channels) |
| Operating temperature | Commercial (C) 0 to 85 °C junction; Industrial (I) -40 to 100 °C junction |

Exact I/O and transceiver counts depend on the device/package combination; each part page shows the values for its code.

## Where Stratix V was designed in

Altera's documentation names target markets for each variant. GX targeted 40G/100G optical transport, packet processing and traffic management in wireline, military communications and network test equipment. GT targeted 40G/100G/400G optical communications and optical test systems. GS targeted transceiver-based, DSP-centric designs in wireline, military, broadcast and high-performance computing. E targeted ASIC and system emulation, diagnostic imaging and instrumentation. Systems like these are expensive to re-qualify, which is why demand for the original FPGA continues.

## Design software

Stratix V designs were created in **Quartus II**. Altera announced initial support in version 10.0 (2010). Current support is in **Quartus Prime Standard Edition** (for example, 23.1std includes a Stratix V device package). Quartus Prime Pro Edition does **not** support Stratix V. Pro covers later families such as Stratix 10 and Agilex, which are not pin-compatible with Stratix V. Before re-compiling an archived project, check which Quartus II version built it.

## Lifecycle status: obsolete

### Discontinuance notices

Three Intel/Altera product discontinuance notices (PDNs) cover Stratix V ordering codes:

- **PDN1825** (issued November 2, 2018) discontinued **all Stratix V GT** devices. Last orders were accepted on May 2, 2019 and last shipments were made on November 2, 2019.
- **PDN2009** (March 30, 2020) discontinued codes with leaded solder balls and tin-lead bumps. These are typically the codes with no RoHS letter, e.g. 5SGXEA7K2F40C2.
- **PDN2007** (June 12, 2020) discontinued **N-suffix** (RoHS5) codes, which use leaded first-level bumps.
- For PDN2007 and PDN2009, the last order date was September 30, 2020 and the last shipment date was March 30, 2021. Both notices name a fully lead-free **G-suffix** replacement code for most parts. Intel states that G codes use the same silicon and specifications and are generally form, fit and function equivalent.

Every Stratix V code on fpgacenter is either discontinued in one of these notices or a G replacement named in them. We treat the whole family, G codes included, as obsolete. For factory status on a specific G code, check with Altera or an authorized distributor.

### Sourcing guidance for buyers

- **Quote the complete code.** The temperature grade, speed grade, L (low-power) option and RoHS letter all change what you receive.
- **Decide whether a G code is acceptable** for an N or no-suffix BOM line. The silicon is the same but the solder alloy differs.
- **Ask for date codes and traceability** (original packaging, lot labels, chain of custody) before you place the order.
- **Plan substitutions with engineering** (see the FAQ). Grades C1, C2, I2 and I3YY use a 0.90 V core supply; the others use 0.85 V.

## Counterfeit risk and inspection

Stratix V parts are high-value BGAs that have been out of factory supply for years. Common risks are re-marked parts (a slower or commercial part marked as faster or industrial), refurbished board pulls with replaced balls, and engineering-sample (ES) silicon sold as production parts. Depending on the source and your requirements, fpgacenter can arrange checks through an independent test laboratory:

- external visual and marking inspection against the ordering code and lot data;
- X-ray inspection of die and package construction, compared with a known-good reference where one is available;
- XRF analysis of solder-ball alloy, which separates lead-free (G) parts from leaded ones;
- a JTAG IDCODE read, which confirms the device (density) but not its speed or temperature grade;
- further electrical or functional testing when the application requires it.

State the inspection level you need in your RFQ; we will confirm what can be arranged for that lot.

## How to read a Stratix V part number

Example: **5SGXEA7K2F40C2** (the same scheme applies with an optional suffix such as **N**, **G** or **LG**).

| Position | In example | Meaning |
|---|---|---|
| Family signature | 5S | Stratix V |
| Family variant | GX | GX = 14.1-Gbps transceivers; GT = 28.05-Gbps transceivers; GS = DSP-oriented; E = highest density, no transceivers |
| Embedded hard IP variant | E | M = mainstream (one PCIe hard IP); E = extended (two or four). Absent on E-variant devices |
| Member code | A7 | GX: A3-AB, B5-BB; GT: C5, C7; GS: D3-D8; E: E9, EB |
| Transceiver count | K | E = 12, H = 24, K = 36, N = 48, R = 66 (absent on E variant) |
| Transceiver PMA speed grade | 2 | 1 (fastest), 2, 3 |
| Package type | F | F = FineLine BGA; H = Hybrid FineLine BGA |
| Ball-array dimension | 40 | 29 = 780, 35 = 1,152, 40 = 1,517, 43 = 1,760, 45 = 1,932 pins |
| Operating temperature | C | C = commercial (0 to 85 °C TJ); I = industrial (-40 to 100 °C TJ) |
| Core / transceiver PCS speed grade | 2 | 1 (fastest) to 4 |
| Optional suffix | (none) | L = low-power device; N = RoHS5; G = RoHS6 (fully lead-free); P = leaded; YY = special order (transceivers to 10.3125 Gbps); ES = engineering sample (older documents) |

So 5SGXEA7K2F40C2 is a Stratix V GX extended device, member A7 (622K LEs), with 36 transceivers, transceiver speed grade 2, in a 1,517-pin FineLine BGA, commercial temperature, core speed grade 2. It has no RoHS letter and is listed in PDN2009, with 5SGXEA7K2F40C2G named as its replacement.

Some codes carry further letters (for example W, CV or AA). Altera's Device Overview does not define these, so we do not interpret them.

## Frequently asked questions

**Is Stratix V still in production?**
fpgacenter treats it as obsolete. GT was discontinued under PDN1825. N-suffix and leaded codes were discontinued under PDN2007/PDN2009, with final shipments on March 30, 2021. For an individual G code, check with Altera or an authorized distributor.

**What is the difference between the N, G and no-suffix versions of the same part?**
Same silicon. N (RoHS5) parts have leaded bumps, parts with no RoHS letter have leaded balls and bumps, and G (RoHS6) parts are lead-free on both. Intel calls G codes generally form, fit and function equivalent; check the solder alloy suits your assembly process.

**Can I use a different temperature or speed grade?**
Often, in one direction only. An I part can usually replace a C part, and a faster grade (lower number) a slower one, after a timing re-run and a core-supply check (0.90 V or 0.85 V by grade).

**Are GX and GS devices pin-compatible?**
Some are. In the F1517 (KF40) package, for example, 5SGXA3-AB and 5SGSD4-D8 share a footprint. Verify any migration in the Quartus Pin Migration View.

**Which software do I need?**
Quartus II (version 10.0 onward) or Quartus Prime Standard Edition. Quartus Prime Pro does not support Stratix V.

**What should an RFQ include?**
The full ordering code, quantity, acceptable date codes and any inspection or test requirements. Each quote is prepared for the specific request.
