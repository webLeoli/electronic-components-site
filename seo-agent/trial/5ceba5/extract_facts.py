"""Rule-based fact extraction for the 5CEBA5 trial.

Every number that ends up on the page is taken from the manufacturer's tables by this script:
a row is located by its label, a column by its header, and the verbatim source line is kept
next to the value. Nothing here is typed in by a person or a model. Where two documents state
the same thing, both are read and they must agree, or the script stops.

Usage: python3 -I extract_facts.py <overview.txt> <handbook.txt> <live_page.html> <out.json>
"""
import json
import re
import sys

MEMBERS = ["A2", "A4", "A5", "A7", "A9"]
MEMBER = "A5"
NUM = r"\d[\d,]*"
DASH = "—"


def squash(text):
    return " ".join(text.split())


def fail(message):
    sys.exit(f"extract_facts: {message}")


def section(lines, start_pat, end_pat, nth=1):
    """Lines from the nth line matching start_pat up to the next line matching end_pat."""
    hits = [i for i, line in enumerate(lines) if re.search(start_pat, line)]
    if len(hits) < nth:
        fail(f"start not found: {start_pat}")
    start = hits[nth - 1]
    for end in range(start + 1, len(lines)):
        if re.search(end_pat, lines[end]):
            return lines[start:end], start
    fail(f"end not found: {end_pat}")


def member_row(block, label_pat, what):
    """A table row with one value per member code (A2 A4 A5 A7 A9): returns A5's value."""
    header = [l for l in block if l.split() == MEMBERS]
    if not header:
        fail(f"{what}: member-code header line not found")
    for line in block:
        m = re.search(label_pat, line)
        if not m:
            continue
        cells = line[m.end():].split()
        if len(cells) == len(MEMBERS) and all(re.fullmatch(NUM, c) for c in cells):
            return cells[MEMBERS.index(MEMBER)], squash(line)
    fail(f"{what}: row not found for {label_pat}")


def overview_facts(lines, src):
    facts = {}
    # The Cyclone V E part of the document sits between its ordering-code figure and the GX chapter.
    e_part, _ = section(lines, r"F : FineLine BGA \(FBGA\)", r"^\s*Cyclone V GX\s*$")
    if not any("E : Enhanced logic/memory" in l for l in e_part):
        fail("ordering-code figure for Cyclone V E not found")

    # ---- Figure 1: ordering code. Each legend entry is a literal "key : meaning" string.
    figure = e_part[:next(i for i, l in enumerate(e_part) if "Maximum Resources" in l)]
    text = squash(" ".join(figure))
    legend = {
        "family": ("5C", "5C : Cyclone V"),
        "variant": ("E", "E : Enhanced logic/memory"),
        "member": (MEMBER, "A5 : 77K logic elements"),
        "pkg_F": ("F", "F : FineLine BGA (FBGA)"),
        "pkg_U": ("U", "U : Ultra FineLine BGA (UBGA)"),
        "pkg_M": ("M", "M : Micro FineLine BGA (MBGA)"),
        "temp_C": ("C", "C : Commercial (TJ = 0° C to 85° C)"),
        "temp_I": ("I", "I : Industrial (TJ = -40° C to 100° C)"),
        "temp_A": ("A", "A : Automotive (TJ = -40° C to 125° C)"),
        "speed_6": ("6", "6 (fastest)"),
        "suffix_N": ("N", "N : Lead-free packaging"),
        "suffix_ES": ("ES", "ES : Engineering sample"),
        "suffix_SC": ("SC", "SC : Internal scrubbing support"),
    }
    for key, (code, quote) in legend.items():
        if quote not in text:
            fail(f"legend entry not found verbatim: {quote}")
        facts[f"code.{key}"] = {"value": quote.split(" : ", 1)[-1] if " : " in quote else quote,
                                "code": code, "quote": quote, "source": src, "where": "Figure 1",
                                "by": "rule: literal legend string"}
    # Two legend entries wrap across lines, and the neighbouring column is interleaved between
    # the halves, so each half is matched on its own line and the pair must be adjacent.
    wrapped = {
        "hardip_B": ("B", "B : No hard PCIe or hard", "memory controller"),
        "hardip_F": ("F", "F : No hard PCIe and maximum", "2 hard memory controllers"),
    }
    for key, (code, first, second) in wrapped.items():
        rows = [i for i, l in enumerate(figure) if first in l]
        if len(rows) != 1 or second not in figure[rows[0] + 1]:
            fail(f"wrapped legend entry not found: {first} / {second}")
        facts[f"code.{key}"] = {"value": f"{first.split(' : ', 1)[1]} {second}", "code": code,
                                "quote": f"{first} {second}", "parts": [first, second], "source": src, "where": "Figure 1",
                                "by": "rule: literal legend string on two adjacent lines"}
    # Speed grades: 6 (fastest), then 7 and 8 listed beneath it in the same column.
    grade_col = [i for i, l in enumerate(figure) if "6 (fastest)" in l][0]
    col = figure[grade_col].index("6 (fastest)")
    below = [figure[grade_col + k][col:col + 12].strip() for k in (1, 2)]
    if below != ["7", "8"]:
        fail(f"speed grades under '6 (fastest)' are {below}, expected 7 and 8")
    facts["code.speed_grades"] = {"value": ["6", "7", "8"], "quote": "6 (fastest) / 7 / 8",
                                  "parts": ["6 (fastest)"] + [squash(figure[grade_col + k]) for k in (1, 2)], "source": src,
                                  "where": "Figure 1", "by": "rule: column under 'FPGA Fabric Speed Grade'"}

    # Package codes: read in line order under each "xBGA Package Type" heading.
    codes, current = {}, None
    for line in figure:
        events = [(m.start(), "type", m.group(1)) for m in re.finditer(r"(FBGA|UBGA|MBGA) Package Type", line)]
        events += [(m.start(), "code", (m.group(1), m.group(2))) for m in re.finditer(r"\b(\d\d) : (\d+) pins", line)]
        for _, kind, value in sorted(events):
            if kind == "type":
                current = value
            elif current:
                codes.setdefault(current, {})[value[0]] = value[1]
    expected_types = {"FBGA", "UBGA", "MBGA"}
    if set(codes) != expected_types:
        fail(f"package-code groups found: {sorted(codes)}")
    facts["code.package_codes"] = {"value": codes, "source": src, "where": "Figure 1",
                                   "quote": "FBGA Package Type 17 : 256 pins 23 : 484 pins 27 : 672 pins 31 : 896 pins; "
                                            "UBGA Package Type 15 : 324 pins 19 : 484 pins; "
                                            "MBGA Package Type 13 : 383 pins 15 : 484 pins",
                                   "parts": [f"{t} Package Type" for t in codes] + [f"{c} : {p} pins" for t in codes.values() for c, p in t.items()],
                                   "by": "rule: 'NN : NNN pins' entries in line order under each heading"}

    # ---- Table 4: maximum resource counts, one column per member code.
    table4, _ = section(e_part, r"Table 4: Maximum Resource Counts for Cyclone V E Devices", r"Table 5: Package Plan")
    rows = {
        "le_k": r"Logic Elements \(LE\) \(K\)", "alm": r"\bALM\b", "registers": r"\bRegister\b",
        "m10k_kb": r"\bM10K\b", "mlab_kb": r"\bMLAB\b", "dsp_blocks": r"Variable-precision DSP",
        "mult_18x18": r"18 x 18 Multiplier", "pll": r"\bPLL\b", "gpio_max": r"\bGPIO\b",
        "lvds_tx_max": r"\bTransmitter\b", "lvds_rx_max": r"\bReceiver\b",
        "hmc_max": r"Hard Memory Controller",
    }
    for key, pat in rows.items():
        value, quote = member_row(table4, pat, f"Table 4 {key}")
        facts[f"res.{key}"] = {"value": value, "quote": quote, "source": src, "where": "Table 4, column A5",
                               "by": "rule: row by label, column by member-code header"}

    # ---- Table 5: package plan. Header gives package names and body sizes; row A5 gives GPIO.
    table5, _ = section(e_part, r"Table 5: Package Plan for Cyclone V E Devices", r"^\s*Cyclone V GX\s*$|\bA9\b.*\d")
    names = next((l.split() for l in table5 if re.fullmatch(r"\s*([MUF]\d{3}\s*){8}", l)), None)
    sizes = next((re.findall(r"\((\d+) mm\)", l) for l in table5 if l.count(" mm)") == 8), None)
    row = next((l for l in table5 if l.split()[:1] == [MEMBER]), None)
    if not (names and sizes and row):
        fail("Table 5 header or A5 row not found")
    cells = row.split()[1:]
    if len(cells) != len(names):
        fail("Table 5 A5 row does not have one cell per package")
    plan = {n: {"gpio": c, "body_mm": s} for n, s, c in zip(names, sizes, cells) if c != DASH}
    facts["pkg.plan"] = {"value": plan, "quote": squash(row) + "; " + "; ".join(f"({s} mm)" for s in sizes) + "; " + " ".join(names),
                         "header": " ".join(f"{n} ({s} mm)" for n, s in zip(names, sizes)),
                         "source": src, "where": "Table 5, row A5", "by": "rule: row by member code, column by package header"}
    all_rows = {l.split()[0]: l.split()[1:] for l in e_part if l.split()[:1] and l.split()[0] in MEMBERS
                and len(l.split()) == 9 and not l.split()[1].startswith("(")}
    facts["pkg.plan_all"] = {"value": {mc: dict(zip(names, cells)) for mc, cells in all_rows.items()}, "source": src,
                             "where": "Table 5", "quote": "; ".join(f"{mc} {' '.join(c)}" for mc, c in all_rows.items()) + "; " + " ".join(names),
                             "by": "rule: all member-code rows"}
    if set(all_rows) != set(MEMBERS):
        fail(f"Table 5 rows found for {sorted(all_rows)}")

    # ---- Family-level statements, verbatim.
    full = squash(" ".join(lines))
    statements = {
        "family.variant_desc": ("Optimized for the lowest system cost and power requirement for a wide spectrum of "
                                "general logic and DSP applications", "Table 3"),
        "family.process": ("TSMC's 28-nm low-power (28LP) process technology", "Table 2"),
        "family.core_voltage": ("1.1 V core voltage", "Table 2"),
        "family.config_options": ("Active serial (AS) x1 and x4, passive serial (PS), JTAG, and fast passive parallel "
                                  "(FPP) x8 and x16 configuration options", "Table 2"),
        "family.disclaimer": ("The information in this section is correct at the time of publication. For the latest "
                              "information and to get more details, refer to the Altera Product Selector.",
                              "Cyclone V E section"),
    }
    for key, (quote, where) in statements.items():
        if quote not in full:
            fail(f"statement not found verbatim: {quote[:50]}")
        facts[key] = {"value": quote, "quote": quote, "source": src, "where": where, "by": "rule: literal sentence"}
    return facts


def handbook_facts(lines, src):
    facts = {}
    full = squash(" ".join(lines))

    # ---- Table 5-1: package plan (same content as the overview's Table 5; must agree).
    t51, _ = section(lines, r"Table 5-1: Package Plan for Cyclone V E Devices", r"Table 5-2:")
    names = next(re.findall(r"[MUF]\d{3}", l) for l in t51 if len(re.findall(r"[MUF]\d{3}", l)) == 8)
    row = next(l for l in t51 if l.split()[:1] == [MEMBER])
    plan_rows = {l.split()[0]: dict(zip(names, l.split()[1:])) for l in t51 if l.split()[:1] and l.split()[0] in MEMBERS
                 and len(l.split()) == 9}
    if set(plan_rows) != set(MEMBERS):
        fail(f"Table 5-1 rows found for {sorted(plan_rows)}")
    facts["pkg.plan_hb"] = {"value": {n: c for n, c in zip(names, row.split()[1:]) if c != DASH}, "quote": squash(row) + "; " + " ".join(names),
                            "source": src, "where": "Table 5-1, row A5", "by": "rule: row by member code, column by package header"}

    # ---- Table 5-15: I/O per bank. A5's packages are the first three columns.
    t515, _ = section(lines, r"Table 5-15: Modular I/O Banks for Cyclone V E A5, A7, and A9 Devices", r"Altera Corporation")
    member_line = next(l for l in t515 if "Member Code" in l)
    if member_line.split()[2:] != ["A5", "A7", "A9"]:
        fail("Table 5-15 member-code header changed")
    packages = next(l.split()[1:] for l in t515 if l.split()[:1] == ["Package"])
    # The columns belong to A5, A7 and A9 in turn; each member has the packages Table 5-1 gives it, in that order.
    groups = {mc: [n for n in names if plan_rows[mc][n] != DASH] for mc in ("A5", "A7", "A9")}
    if packages != groups["A5"] + groups["A7"] + groups["A9"]:
        fail(f"Table 5-15 package header {packages} does not match Table 5-1")
    a5_packages = packages[:3]
    banks = {}
    for line in t515:
        m = re.search(r"\b([3-8][AB])\s", line)
        label = m.group(1) if m else ("Total" if line.split()[:1] == ["Total"] else None)
        if not label:
            continue
        cells = line[m.end():].split() if m else line.split()[1:]
        if len(cells) != len(packages):
            fail(f"Table 5-15 row {label} has {len(cells)} cells")
        banks[label] = {"cells": dict(zip(a5_packages, cells[:3])), "all": cells, "quote": squash(line)}
    if list(banks) != ["3A", "3B", "4A", "5A", "5B", "6A", "7A", "8A", "Total"]:
        fail(f"Table 5-15 rows found: {list(banks)}")
    for pkg in a5_packages:
        total = sum(int(b["cells"][pkg]) for name, b in banks.items() if name != "Total" and b["cells"][pkg] != DASH)
        if total != int(banks["Total"]["cells"][pkg]):
            fail(f"Table 5-15 {pkg}: banks add up to {total}, table says {banks['Total']['cells'][pkg]}")
    by_member, offset = {}, 0
    for mc in ("A5", "A7", "A9"):
        for k, pkg in enumerate(groups[mc]):
            column = {name: b["all"][offset + k] for name, b in banks.items()}
            total = sum(int(c) for name, c in column.items() if name != "Total" and c != DASH)
            if not total == int(column["Total"]) == int(plan_rows[mc][pkg]):
                fail(f"Table 5-15 {mc} {pkg}: banks {total}, Total row {column['Total']}, Table 5-1 {plan_rows[mc][pkg]}")
            by_member.setdefault(mc, {})[pkg] = column
        offset += len(groups[mc])
    facts["io.banks_path"] = {"value": by_member, "quote": "; ".join(v["quote"] for v in banks.values()) + "; Package " + " ".join(packages),
                              "source": src, "where": "Table 5-15",
                              "by": "rule: column groups derived from Table 5-1; each column's sum checked against its Total and Table 5-1"}
    facts["io.banks"] = {"value": {b: v["cells"] for b, v in banks.items()}, "quote": "; ".join(v["quote"] for v in banks.values()) + "; Package " + " ".join(packages),
                         "header": " ".join(a5_packages), "source": src, "where": "Table 5-15, columns under A5",
                         "by": "rule: row by bank, column by package header; bank sum checked against Total row"}

    # ---- Table 5-35: true LVDS channels per side. A5 is the first block on its page.
    t535, start = section(lines, r"Table 5-35: LVDS Channels Supported in Cyclone V E Devices", r"Table 5-36:")
    page = next(i for i, l in enumerate(t535) if re.search(r"Member Code\s+Package\s+Side\s+TX\s+RX", l) and i > 5)
    side_rows = []
    for line in t535[page + 1:]:
        m = re.search(r"\b(Top|Left|Right|Bottom)\s+(\d+)\s+(\d+)\s*$", line)
        if m:
            side_rows.append((line, m.group(1), m.group(2), m.group(3)))
        if len(side_rows) == 18:
            break
    a5_rows, next_rows = side_rows[:9], side_rows[9:]
    if sum("A5" in r[0].split() for r in a5_rows) != 1 or not any("A7" in r[0].split() for r in next_rows):
        fail("Table 5-35: could not confirm the A5 block by its member-code label")
    wanted = {"383-pin Micro FineLine BGA": "M383", "484-pin Ultra FineLine BGA": "U484", "484-pin FineLine BGA": "F484"}
    lvds = {}
    for k in range(0, 9, 3):
        group = a5_rows[k:k + 3]
        name = next((n for n in wanted for r in group if n in r[0]), None)
        if not name or [r[1] for r in group] != ["Top", "Right", "Bottom"]:
            fail("Table 5-35: A5 package group not as expected")
        lvds[wanted[name]] = {"sides": {r[1]: {"tx": r[2], "rx": r[3]} for r in group},
                              "quote": "; ".join(squash(r[0]) for r in group)}
    if set(lvds) != set(a5_packages):
        fail("Table 5-35: packages do not match Table 5-15")
    for name, short in wanted.items():
        if not name.startswith(short[1:] + "-pin"):
            fail(f"package name {name} does not carry the pin count of {short}")
    facts["pkg.names"] = {"value": {short: name for name, short in wanted.items()}, "quote": "; ".join(wanted),
                          "source": src, "where": "Table 5-35, member code A5", "by": "rule: package names on the A5 rows"}
    facts["io.lvds"] = {"value": {p: v["sides"] for p, v in lvds.items()}, "quote": " | ".join(v["quote"] for v in lvds.values()),
                        "source": src, "where": "Table 5-35, member code A5", "by": "rule: side rows grouped by package name"}
    note = "The LVDS channel count does not include dedicated clock pins."
    if note not in full:
        fail("LVDS note not found")
    facts["io.lvds_note"] = {"value": note, "quote": note, "source": src, "where": "above Table 5-35", "by": "rule: literal sentence"}

    # ---- Table 2-1: embedded memory (cross-check for the overview's Table 4).
    row = next((l for l in lines if re.search(r"Cyclone V E\s+A5\s+446\b", l)), None)
    cells = row.split()[-5:] if row else fail("Table 2-1 row for Cyclone V E A5 not found")
    facts["mem.embedded"] = {"value": dict(zip(["m10k_blocks", "m10k_kb", "mlab_blocks", "mlab_kb", "total_kb"], cells)),
                             "header": "Table 2-1: Embedded Memory Capacity and Distribution in Cyclone V Devices",
                             "quote": squash(row), "source": src, "where": "Table 2-1, row Cyclone V E A5",
                             "by": "rule: last five cells of the row"}

    # ---- Table 6-1: memory standards and controller rate.
    t61, _ = section(lines, r"Table 6-1: Supported External Memory Standards in Cyclone V Devices", r"Related Information")
    standards = {}
    for line in t61:
        m = re.fullmatch(r"\s*((?:DDR3|DDR2|LPDDR2) SDRAM)\s+(Full rate)\s+(Half rate)\s*", line)
        if m:
            standards[m.group(1)] = {"hard": m.group(2), "soft": m.group(3)}
    if list(standards) != ["DDR3 SDRAM", "DDR2 SDRAM", "LPDDR2 SDRAM"]:
        fail(f"Table 6-1 rows: {list(standards)}")
    facts["mem.standards"] = {"value": standards, "quote": "DDR3 SDRAM Full rate Half rate; DDR2 SDRAM Full rate Half rate; "
                              "LPDDR2 SDRAM Full rate Half rate", "header": "Memory Standard / Hard Memory Controller / Soft Memory Controller",
                              "source": src, "where": "Table 6-1", "by": "rule: three rows, fixed column order"}

    # ---- Table 7-1: which configuration modes are marked for partial reconfiguration.
    t71, _ = section(lines, r"Table 7-1: Configuration Schemes and Features Supported by Cyclone V Devices",
                     r"Instead of using an external flash")
    if not any(re.search(r"Mode\s+Data\s+Max\s+Max Data\s+Decompres\S*\s+Design\s+Partial\s+Remote System", l) for l in t71):
        fail("Table 7-1 column order changed")
    modes = {"AS": r"AS through the\s+1 bit, 4", "PS": r"PS through\s+1 bit", "FPP 8 bits": r"^\s*8 bits",
             "FPP 16 bits": r"^\s*16 bits", "CvP (PCIe)": r"CvP \(PCIe\)\s+x1, x2,", "JTAG": r"JTAG\s+1 bit"}
    partial, quotes, at = {}, [], {}
    for mode, pat in modes.items():
        hits = [(i, re.search(pat, l)) for i, l in enumerate(t71) if re.search(pat, l)]
        if len(hits) != 1:
            fail(f"Table 7-1: row for {mode} found {len(hits)} times")
        i, m = hits[0]
        cells = t71[i][m.end():].split()       # clock, data rate, decompression, security, partial reconfiguration
        if len(cells) < 5 or any(not re.fullmatch(r"\d+|Yes|" + DASH, c) for c in cells[:5]):
            fail(f"Table 7-1: row for {mode} has unexpected cells {cells}")
        partial[mode], at[mode] = cells[4], i
        quotes.append(squash(t71[i]))
    fpp = [i for i, l in enumerate(t71) if l.split()[:1] == ["FPP"]]
    if len(fpp) != 1 or not at["FPP 8 bits"] < fpp[0] < at["FPP 16 bits"]:
        fail("Table 7-1: the 8-bit and 16-bit rows are not the FPP rows")
    facts["cfg.partial_modes"] = {"value": [m for m, cell in partial.items() if cell == "Yes"], "quote": "; ".join(quotes),
                                  "source": src, "where": "Table 7-1, column Partial Reconfiguration",
                                  "by": "rule: fifth cell of each mode row; column order checked against the header"}

    # ---- Statements, verbatim.
    statements = {
        "mig.rule": ("You can also migrate your design across device densities in the same package option if the devices "
                     "have the same dedicated pins, configuration pins, and power pins.", "Figure 5-1, caption"),
        "mig.red": ("You can achieve the vertical migration shaded in red if you use only up to 175 GPIOs for the M383 "
                    "package", "Figure 5-1, note"),
        "mig.red_view": ("These migration paths are not shown in the Intel Quartus Prime software Pin Migration View.",
                         "Figure 5-1, note"),
        "mig.verify": ("To verify the pin migration compatibility, use the Pin Migration View window in the Intel Quartus "
                       "Prime software Pin Planner.", "Figure 5-1, note"),
        "cfg.cvp": ("The CvP mode offers the fastest configuration rate and flexibility with the easy-to-use PCIe hard IP "
                    "block interface.", "below Table 7-1"),
        "cfg.partial": ("The partial reconfiguration feature is available for Cyclone V E, GX, SE, and SX devices with the "
                        "\"SC\" suffix in the part number.", "Table 7-1, note 19"),
        "cfg.partial_avail": ("For device availability and ordering, contact your local Intel sales representatives.",
                              "Table 7-1, note 19"),
    }
    for key, (quote, where) in statements.items():
        if quote not in full:
            fail(f"statement not found verbatim: {quote[:50]}")
        facts[key] = {"value": quote, "quote": quote, "source": src, "where": where, "by": "rule: literal sentence"}
    return facts


def site_facts(page_html):
    codes = sorted(set(re.findall(r'href="/product/altera/(5CEBA5[A-Z0-9]+)"', page_html)))
    siblings = sorted(set(re.findall(r'href="(/fpga/5ce[a-z0-9]+)"', page_html)))
    if not codes:
        fail("no ordering codes found on the live page")
    return {
        "site.codes": {"value": codes, "source": "live", "where": "links to /product/altera/ on the page",
                       "quote": ", ".join(codes), "by": "rule: product links in the fetched HTML"},
        "site.siblings": {"value": siblings, "source": "live", "where": "links to /fpga/ on the page",
                          "quote": ", ".join(siblings), "by": "rule: base-device links in the fetched HTML"},
    }


def cross_checks(f):
    """Independent statements of the same thing must agree. Returns a list of what was compared."""
    done = []

    def same(what, a, b):
        if a != b:
            fail(f"cross-check failed: {what}: {a!r} != {b!r}")
        done.append(f"{what}: {a}")

    plan = {k: v["gpio"] for k, v in f["pkg.plan"]["value"].items()}
    same("package plan, overview Table 5 vs handbook Table 5-1", plan, f["pkg.plan_hb"]["value"])
    same("package plan vs Total row of handbook Table 5-15", plan, f["io.banks"]["value"]["Total"])
    same("M10K Kb, overview Table 4 vs handbook Table 2-1", f["res.m10k_kb"]["value"], f["mem.embedded"]["value"]["m10k_kb"])
    same("MLAB Kb, overview Table 4 vs handbook Table 2-1", f["res.mlab_kb"]["value"], f["mem.embedded"]["value"]["mlab_kb"])
    same("largest package GPIO vs Table 4 GPIO maximum", str(max(int(v) for v in plan.values())), f["res.gpio_max"]["value"])
    lvds = f["io.lvds"]["value"]
    tx = {p: sum(int(s["tx"]) for s in sides.values()) for p, sides in lvds.items()}
    rx = {p: sum(int(s["rx"]) for s in sides.values()) for p, sides in lvds.items()}
    same("largest LVDS TX total (Table 5-35) vs Table 4 maximum", str(max(tx.values())), f["res.lvds_tx_max"]["value"])
    same("largest LVDS RX total (Table 5-35) vs Table 4 maximum", str(max(rx.values())), f["res.lvds_rx_max"]["value"])
    # Package code in the part number equals the body size in mm, and the pin count is in the package name.
    type_letter = {"FBGA": "F", "UBGA": "U", "MBGA": "M"}
    for name, entry in f["pkg.plan"]["value"].items():
        kind = next(t for t, letter in type_letter.items() if letter == name[0])
        same(f"{name}: figure says {kind} code {entry['body_mm']} has this many pins",
             f["code.package_codes"]["value"][kind].get(entry["body_mm"]), name[1:])
    # A true LVDS channel takes two pins, so channels cannot outnumber the pins of the package. Where the
    # two sides are equal, every user I/O is accounted for and no row of the LVDS table can be missing.
    for pkg in lvds:
        pins = 2 * (tx[pkg] + rx[pkg])
        if pins > int(plan[pkg]):
            fail(f"cross-check failed: {pkg} has more LVDS pins ({pins}) than user I/Os ({plan[pkg]})")
        done.append(f"{pkg}: LVDS channels use {pins} of {plan[pkg]} user I/Os")
    same("LE count in legend vs Table 4", re.match(r"\d+", f["code.member"]["value"]).group(), f["res.le_k"]["value"])
    # Relations the documents themselves state: an ALM has four registers, a DSP block gives two 18 x 18
    # multipliers, an M10K block holds 10 Kb, and total memory is M10K plus MLAB.
    n = lambda key: int(f[key]["value"].replace(",", ""))
    mem = {k: int(x.replace(",", "")) for k, x in f["mem.embedded"]["value"].items()}
    same("registers = 4 x ALM", n("res.registers"), 4 * n("res.alm"))
    same("18 x 18 multipliers = 2 x DSP blocks", n("res.mult_18x18"), 2 * n("res.dsp_blocks"))
    same("M10K Kb = 10 x M10K blocks (Table 2-1)", mem["m10k_kb"], 10 * mem["m10k_blocks"])
    same("total memory = M10K + MLAB (Table 2-1)", mem["total_kb"], mem["m10k_kb"] + mem["mlab_kb"])
    f["derived.lvds_totals"] = {"value": {p: {"tx": str(tx[p]), "rx": str(rx[p])} for p in lvds}, "source": "derived",
                                "where": "sum of sides in Table 5-35", "quote": f["io.lvds"]["quote"],
                                "by": "rule: addition; largest total checked against Table 4"}
    return done


def main(overview_path, handbook_path, live_path, out_path):
    overview = open(overview_path, encoding="utf-8", errors="replace").read().split("\n")
    handbook = open(handbook_path, encoding="utf-8", errors="replace").read().split("\n")
    live = open(live_path, encoding="utf-8", errors="replace").read()
    facts = {}
    facts.update(overview_facts(overview, "CV-51001"))
    facts.update(handbook_facts(handbook, "CV-5V2"))
    facts.update(site_facts(live))
    checks = cross_checks(facts)
    json.dump({"facts": facts, "cross_checks": checks}, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(facts)} facts, {len(checks)} cross-checks passed")
    for line in checks:
        print("  agree:", line)


if __name__ == "__main__":
    main(*sys.argv[1:5])
