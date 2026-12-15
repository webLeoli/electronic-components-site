## 5CEBA5 device resources

The 5CEBA5 is the member of Altera's Cyclone V E family with {{member_desc}} (member code {{member}}), built on TSMC's {{process_nm}} nm low-power process. [[code.member, res.le_k, family.process]]
Altera describes the E variant as "{{variant_desc_lc}}". [[family.variant_desc]]

Check the letter after the E before you order. [[editorial]]
In the manufacturer's ordering code, B means "{{hardip_B}}" and F means "{{hardip_F}}". [[code.hardip_B, code.hardip_F]]
So the 5CEBA5 is the version without a hard memory controller, and the 5CEFA5 is the same member code with the F option. [[code.hardip_B, code.hardip_F, code.member]]

{{table:resources}}

These are the manufacturer's maximum counts for member code {{member}}; the total embedded memory figure is taken from the handbook. [[res.alm, mem.embedded]]
User I/O and LVDS counts depend on the package, as the package section below shows. [[pkg.plan, io.lvds]]

## How to read a 5CEBA5 ordering code

An orderable code is the base device followed by a package type, a package code, a temperature grade, a speed grade and an optional suffix. [[code.package_codes, code.temp_C, code.speed_grades, code.suffix_N]]
Here is {{example_code}}, one of the codes listed on this page, field by field. [[site.codes]]

{{table:decode}}

Other values appear in the same positions: package types U ({{pkg_U}}) and M ({{pkg_M}}), temperature grades I ({{temp_I}}) and A ({{temp_A}}), speed grades {{speed_list}}, and the suffixes ES ({{suffix_ES}}) and SC ({{suffix_SC}}). [[code.pkg_U, code.pkg_M, code.temp_I, code.temp_A, code.speed_grades, code.speed_6, code.suffix_ES, code.suffix_SC]]
The manufacturer's figure lists what each position can mean across the Cyclone V E family; it does not show which combinations were produced for the 5CEBA5, so confirm an exact code before you design it in. [[editorial]]

## 5CEBA5 packages: {{pc_U}} vs {{pc_F}} vs {{pc_M}}

The package plan gives member code {{member}} three packages. [[pkg.plan]]

{{table:packages}}

The LVDS figures are true LVDS channels, added up over the sides of the device, and do not include dedicated clock pins. [[io.lvds, io.lvds_note, derived.lvds_totals]]

{{pc_U}} and {{pc_F}} are easy to confuse because both have {{pins_UF}} pins. [[code.package_codes]]
They are different packages: {{mm_U}} mm against {{mm_F}} mm, and the I/O count differs in {{bank_diff}}. [[pkg.plan, io.banks]]

{{table:banks}}

A board laid out for one of these packages does not accept the other, so treat {{pc_U}} and {{pc_F}} codes as different parts even when the rest of the code matches. [[inference: pkg.plan, code.package_codes]]
FPGACenter currently lists 5CEBA5 ordering codes in the {{site_pkgs}} packages. [[site.codes]]

## 5CEBA5 substitutes and migration paths

**Another density in the same package.** The Cyclone V handbook's vertical-migration figure shows a migration path across member codes {{mig_members}} in each of the {{mig_pkgs}} packages. [[fig.migration]]
For a 5CEBA5 board in either package, that makes the {{sibling_links}} the documented candidates in the same package. [[fig.migration, site.siblings]]
User I/O counts change along the path: {{mig_io}}. [[pkg.plan_all]]
It follows that {{mig_limit}}. [[inference: pkg.plan_all]]
Equal totals can hide different banks: {{mig_bank_diff}}. [[io.banks_path]]
A migration therefore has to fit bank by bank, and the candidate's other resources need the same comparison. [[editorial]]
The handbook adds that you can also migrate across densities in the same package "if the devices have the same dedicated pins, configuration pins, and power pins", and it directs you to the Pin Migration View in the Quartus Prime Pin Planner to verify a migration. [[mig.rule, mig.verify]]
In the {{mig_small_pkg}} package the figure shows a path between {{mig_small_members}}, and a second path that reaches {{member}} only for designs using no more than {{mig_small_gpio}} I/Os; the handbook adds that this second path is not shown in the Pin Migration View. [[fig.migration, mig.red, mig.red_view]]

**A 5CEFA5 in place of a 5CEBA5.** The ordering code separates the two only by the embedded hard IP field. [[code.hardip_B, code.hardip_F]]
The documents cited here do not say whether an F device can be fitted in a B design without other changes, so do not assume it; check the migration in Quartus Prime or ask the manufacturer first. [[editorial]]

**Another speed or temperature grade.** The ordering code defines the grades, but the documents cited here do not say when one grade may stand in for another. [[editorial]]
That depends on your design's timing margins and qualification requirements, so settle it with your own engineering team before you accept an alternate. [[editorial]]

**{{pc_U}} for {{pc_F}}, or the reverse.** These are different packages and are not interchangeable on an existing board. [[inference: pkg.plan, code.package_codes]]

## External memory and configuration on the 5CEBA5

With no hard memory controller, a 5CEBA5 design reaches external memory through a soft controller. [[inference: code.hardip_B, mem.standards]]
The handbook lists {{mem_list}} for the Cyclone V family, at half rate with a soft memory controller and full rate with a hard one. [[mem.standards]]

For configuration, Altera lists {{config_options}} for the family. [[family.config_options]]
The handbook also describes configuration via protocol (CvP), which it presents as using the PCIe hard IP block; the B option has no hard PCIe, so do not plan on CvP for a 5CEBA5. [[inference: cfg.cvp, code.hardip_B]]
Partial reconfiguration is available on Cyclone V E parts that carry the SC suffix in the part number, and the handbook refers you to the manufacturer's sales representatives for their availability. [[cfg.partial, cfg.partial_avail]]
The handbook's configuration table marks partial reconfiguration as supported only in the {{pr_modes}} modes. [[cfg.partial_modes]]

### Sources

{{sources}}

The figures on this page were checked against these revisions on {{checked}}. [[editorial]]
Altera states that the device information in its overview is correct at the time of publication, so confirm against the current revision before you commit a design. [[family.disclaimer]]
