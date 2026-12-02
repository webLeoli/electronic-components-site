# Automated check rules for part pages (implemented in `check_desc.py`)

Severity: **FAIL** blocks publishing, **WARN** goes to human review, **INFO** is for information only. Rules marked (obsolete) apply to families flagged obsolete in `OBSOLETE_FAMILIES`. Before a rule set is applied to an active family (e.g. Agilex, Stratix 10), it has to be configured per lifecycle.

| ID | Rule | Severity | How it is checked |
|---|---|---|---|
| R0 | Ordering code must decode against the family's ordering-code scheme | FAIL | regex + member/package tables in `sv_facts.py`. Undecodable codes get a manual page |
| R1 | (obsolete) No claims that are wrong for a legacy part: 5G, AI, machine learning, data center, cloud, IoT, edge computing, ADAS, "latest", "next-generation", "cutting-edge", "state-of-the-art", "new design(s)", "in production", "active", "currently manufactured", "recommended for new", NRND | FAIL | case-insensitive regex list `FORBIDDEN` |
| R2 | No stock, price or guarantee claims: "in stock", "stock", "N pcs/units/reels", qty, $/USD, price, best/lowest/cheapest, 100 %, guarantee, warranty, genuine, "original new", factory-sealed, brand-new, "ships today", "ready to ship" | FAIL | regex list `COMMERCIAL` |
| R3 | Exact PN at the start of the title, and present in the meta and the description | FAIL | string match |
| R4 | Lifecycle stated: the description says obsolete/discontinued. If the PN appears in a PDN, that PDN number is cited, and the PDN's replacement code is mentioned (WARN) | FAIL/WARN | PDN OPN lists (`sources/pdn_lists.json`) |
| R5 | Attribute consistency with the decoded code: variant name, LE count, pin count, Hybrid vs FBGA wording, transceiver count (E = none; 28.05/25.78 Gbps only on GT), temperature text (C must state 0-85 °C and not -40-100 °C; I must state -40-100 °C; M must not state a range), core and transceiver speed grade, low-power wording only when the code has the L suffix | FAIL | text regex vs `decode()` |
| R6 | Every number on the page must come from the fact table for that PN (LE, ALM, memory, multipliers, I/O, pins, body size, rates, VCC, temperature, PDN dates, migration peer count). Any other number is flagged as unverified | FAIL | number extraction minus an allow-list built from `decode()` |
| R7 | Lengths: title <= 65 chars (INFO above 60), meta 120-160 chars, description 120-200 words | FAIL/INFO | len |
| R8 | Duplication: 5-gram Jaccard between descriptions of **different devices** <= 0.50 (WARN > 0.35). For **codes of the same device**, WARN > 0.75 and FAIL > 0.85. Template-skeleton similarity (numbers/PNs masked) WARN > 0.80. Overlap with the series page WARN > 25 % | FAIL/WARN | shingling |
| R9 | Unique title, meta and description across the batch | FAIL | set check |
| R10 | No other-family leakage: Stratix 10, Agilex, Arria 10, UltraScale, Virtex, Kintex, HBM, PCIe Gen4/5, DDR4/5, 7/10/14/16 nm, 58G/PAM4 | FAIL | regex list `OTHER_FAMILY` |
| R11 | An RFQ call to action is present | WARN | regex |
| R12 | No unconditional first-hand inspection claims ("we test every part") | FAIL | regex |
| R13 | Undocumented suffixes (W, CV, AA, ...) are not explained | FAIL | regex |
| R14 | Catalogue lifecycle field must be "Obsolete" for families on the obsolete list | FAIL | audit of `parts_clean.csv` (`--catalogue`) |

Run: `python3 check_desc.py [--csv file] [--stress N] [--catalogue]`. The script exits with code 1 if any check FAILs, so it can gate a CI/build step.
