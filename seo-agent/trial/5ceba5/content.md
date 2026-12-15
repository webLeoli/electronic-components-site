## 5CEBA5 device resources

The 5CEBA5 is the member of Altera's Cyclone V E family with 77K logic elements (member code A5), built on TSMC's 28 nm low-power process. Altera describes the E variant as "optimized for the lowest system cost and power requirement for a wide spectrum of general logic and DSP applications".

Check the letter after the E before you order. In the manufacturer's ordering code, B means "No hard PCIe or hard memory controller" and F means "No hard PCIe and maximum 2 hard memory controllers". So the 5CEBA5 is the version without a hard memory controller, and the 5CEFA5 is the same member code with the F option.

| Resource | 5CEBA5 |
| --- | --- |
| Logic elements | 77K |
| Adaptive logic modules (ALMs) | 29,080 |
| Registers | 116,320 |
| M10K block memory | 4,460 Kb |
| MLAB memory | 424 Kb |
| Total embedded memory | 4,884 Kb |
| Variable-precision DSP blocks | 150 |
| 18 x 18 multipliers | 300 |
| PLLs | 6 |
| User I/O, largest package | 240 |
| LVDS transmitters / receivers, largest package | 60 / 60 |
| Hard memory controllers | None (B option); the count of 2 given for member code A5 applies to the F option |

These are the manufacturer's maximum counts for member code A5; the total embedded memory figure is taken from the handbook. User I/O and LVDS counts depend on the package, as the package section below shows.

## How to read a 5CEBA5 ordering code

An orderable code is the base device followed by a package type, a package code, a temperature grade, a speed grade and an optional suffix. Here is 5CEBA5F23C8N, one of the codes listed on this page, field by field.

| Part of the code | Field | Meaning |
| --- | --- | --- |
| 5C | Family | Cyclone V |
| E | Variant | Enhanced logic/memory |
| B | Embedded hard IP | No hard PCIe or hard memory controller |
| A5 | Member code | 77K logic elements |
| F | Package type | FineLine BGA (FBGA) |
| 23 | Package code | 484 pins |
| C | Operating temperature | Commercial (TJ = 0° C to 85° C) |
| 8 | Speed grade | 8; the manufacturer lists 6 (fastest), 7 and 8 |
| N | Optional suffix | Lead-free packaging |

Other values appear in the same positions: package types U (Ultra FineLine BGA, UBGA) and M (Micro FineLine BGA, MBGA), temperature grades I (Industrial, TJ = -40° C to 100° C) and A (Automotive, TJ = -40° C to 125° C), speed grades 6 (fastest), 7 and 8, and the suffixes ES (engineering sample) and SC (internal scrubbing support). The manufacturer's figure lists what each position can mean across the Cyclone V E family; it does not show which combinations were produced for the 5CEBA5, so confirm an exact code before you design it in.

## 5CEBA5 packages: U19 vs F23 vs M13

The package plan gives member code A5 three packages.

| In the part number | Package | Size | User I/O | LVDS TX | LVDS RX |
| --- | --- | --- | --- | --- | --- |
| M13 | 383-pin Micro FineLine BGA (M383) | 13 mm | 175 | 38 | 48 |
| U19 | 484-pin Ultra FineLine BGA (U484) | 19 mm | 224 | 56 | 56 |
| F23 | 484-pin FineLine BGA (F484) | 23 mm | 240 | 60 | 60 |

The LVDS figures are true LVDS channels, added up over the sides of the device, and do not include dedicated clock pins.

U19 and F23 are easy to confuse because both have 484 pins. They are different packages: 19 mm against 23 mm, and the I/O count differs in bank 5B (32 in U484, 16 in F484) and bank 7A (48 in U484, 80 in F484).

| I/O bank | M383 (M13) | U484 (U19) | F484 (F23) |
| --- | --- | --- | --- |
| Bank 3A | 16 | 16 | 16 |
| Bank 3B | 21 | 32 | 32 |
| Bank 4A | 38 | 48 | 48 |
| Bank 5A | 16 | 16 | 16 |
| Bank 5B | 14 | 32 | 16 |
| Bank 7A | 39 | 48 | 80 |
| Bank 8A | 31 | 32 | 32 |
| Total | 175 | 224 | 240 |

A board laid out for one of these packages does not accept the other, so treat U19 and F23 codes as different parts even when the rest of the code matches. FPGACenter currently lists 5CEBA5 ordering codes in the F23 and U19 packages.

## 5CEBA5 substitutes and migration paths

**Another density in the same package.** The Cyclone V handbook's vertical-migration figure shows a migration path across member codes A2, A4, A5, A7 and A9 in each of the U484 and F484 packages. For a 5CEBA5 board in either package, that makes the [5CEBA2](/fpga/5ceba2), [5CEBA4](/fpga/5ceba4), [5CEBA7](/fpga/5ceba7) and [5CEBA9](/fpga/5ceba9) the documented candidates in the same package. User I/O counts change along the path: in U484, 224 on A2, A4 and A5 and 240 on A7 and A9; in F484, 224 on A2, A4 and A9 and 240 on A5 and A7. It follows that a 5CEBA5 design in F484 that uses more than 224 user I/Os cannot move to A2, A4 or A9. Equal totals can hide different banks: in U484, bank 5B has 32 I/Os on A5 and 48 on A7 and A9; in F484, bank 7A has 80 I/Os on A5 and 64 on A9. A migration therefore has to fit bank by bank, and the candidate's other resources need the same comparison. The handbook adds that you can also migrate across densities in the same package "if the devices have the same dedicated pins, configuration pins, and power pins", and it directs you to the Pin Migration View in the Quartus Prime Pin Planner to verify a migration. In the M383 package the figure shows a path between A2 and A4, and a second path that reaches A5 only for designs using no more than 175 I/Os; the handbook adds that this second path is not shown in the Pin Migration View.

**A 5CEFA5 in place of a 5CEBA5.** The ordering code separates the two only by the embedded hard IP field. The documents cited here do not say whether an F device can be fitted in a B design without other changes, so do not assume it; check the migration in Quartus Prime or ask the manufacturer first.

**Another speed or temperature grade.** The ordering code defines the grades, but the documents cited here do not say when one grade may stand in for another. That depends on your design's timing margins and qualification requirements, so settle it with your own engineering team before you accept an alternate.

**U19 for F23, or the reverse.** These are different packages and are not interchangeable on an existing board.

## External memory and configuration on the 5CEBA5

With no hard memory controller, a 5CEBA5 design reaches external memory through a soft controller. The handbook lists DDR3, DDR2 and LPDDR2 SDRAM for the Cyclone V family, at half rate with a soft memory controller and full rate with a hard one.

For configuration, Altera lists active serial (AS) x1 and x4, passive serial (PS), JTAG, and fast passive parallel (FPP) x8 and x16 configuration options for the family. The handbook also describes configuration via protocol (CvP), which it presents as using the PCIe hard IP block; the B option has no hard PCIe, so do not plan on CvP for a 5CEBA5. Partial reconfiguration is available on Cyclone V E parts that carry the SC suffix in the part number, and the handbook refers you to the manufacturer's sales representatives for their availability. The handbook's configuration table marks partial reconfiguration as supported only in the FPP (16 bits) and CvP (PCIe) modes.

### Sources

- Altera, *Cyclone V Device Overview*, CV-51001, revision 2015.06.12: Figure 1, Table 2, Table 3, Table 4, Table 5.
- Altera (Intel), *Cyclone V Device Handbook, Volume 1: Device Interfaces and Integration*, CV-5V2, revision 2022.07.05: Figure 5-1, Table 2-1, Table 5-15, Table 5-35, Table 6-1, Table 7-1.

The figures on this page were checked against these revisions on 15 December 2026. Altera states that the device information in its overview is correct at the time of publication, so confirm against the current revision before you commit a design.
