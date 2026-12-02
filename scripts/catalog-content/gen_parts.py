"""Parameter-driven Stratix V part-page generator (pilot).

Input : ordering code(s)  ->  sv_facts.decode()  ->  slot-filled text
Output: title, meta description, 120-200 word description, spec table.
Rules : only facts present in sv_facts tables are written; unknown fields are omitted.
        No stock counts, no prices, no application claims beyond Altera's own wording.
"""
import csv, hashlib, json, os, sys
from sv_facts import decode, VARIANT, VARIANT_APPS, HARDIP, PKG_TYPE, PKG_SHORT, MEMBER, IO, PINS

HERE = os.path.dirname(os.path.abspath(__file__))
URL = "https://fpgacenter.com/product/altera/{pn}"

def pick(pn, slot, options):
    h = int(hashlib.md5(f"{pn}|{slot}".encode()).hexdigest(), 16)
    return options[h % len(options)]

# ---------- footprint-migration columns (SV51001 Table 6) ----------
MIGR = {"EH29":["5SGXA3","5SGSD3","5SGSD4"], "HF35":["5SGXA3","5SGXA4","5SGXA5","5SGXA7","5SGSD3","5SGSD4","5SGSD5"],
        "KF35":["5SGXA3","5SGXA4","5SGXA5","5SGXA7"],
        "KF40":["5SGXA3","5SGXA4","5SGXA5","5SGXA7","5SGXA9","5SGXAB","5SGSD4","5SGSD5","5SGSD6","5SGSD8"],
        "NF40":["5SGXA5","5SGXA7","5SGTC5","5SGTC7"], "RF40":["5SGXB5","5SGXB6"], "H40":["5SEE9","5SEEB"],
        "RF43":["5SGXB5","5SGXB6"], "NF45":["5SGXA5","5SGXA7","5SGXA9","5SGXAB","5SGSD6","5SGSD8"],
        "F45":["5SEE9","5SEEB"], "RH43":["5SGXB9","5SGXBB"]}
def migr_col(d):
    k = d.get("pkg_key")
    if d["variant"] == "GT": return "NF40"
    if k == "KH40": return "KF40"
    return k if k in MIGR else None

# ---------- snippet banks (family boilerplate with variation) ----------
INTRO = [
 "{pn} is an Altera Stratix V {vname} FPGA on TSMC's 28-nm process, built around the {base} device with {le}K logic elements ({alms} ALMs){xc_intro}.",
 "The {pn} belongs to Altera's 28-nm Stratix V {vname} variant ({vdesc}). As the {base} device it provides {le}K logic elements, {alms} adaptive logic modules{xc_intro}.",
 "Altera's {pn} is a Stratix V {vname} device: {le}K logic elements, {alms} ALMs{xc_intro}, fabricated on a 28-nm TSMC process.",
 "Built on 28-nm TSMC silicon, {pn} is a {base} member of the Stratix V {vname} line, offering {le}K logic elements ({alms} ALMs){xc_intro}.",
 "Ordering code {pn} identifies a Stratix V {vname} FPGA from Altera based on the {base} device: {le}K logic elements, {alms} ALMs{xc_intro}.",
 "{pn} (Altera Stratix V {vname}, {base}) is a 28-nm FPGA with {le}K logic elements, {alms} ALMs{xc_intro}.",
]
RES = [
 "Embedded resources include {m20k_mbit} Mbit of M20K block RAM ({m20k_blocks} blocks) and {mult18} 18x18 ({mult27} 27x27) variable-precision multipliers.",
 "The fabric carries {m20k_blocks} M20K memory blocks ({m20k_mbit} Mbit) plus {mult18} variable-precision 18x18 multipliers, configurable as {mult27} 27x27.",
 "For memory and arithmetic it has {m20k_mbit} Mbit of M20K RAM and {mult18} 18x18 multipliers ({mult27} in 27x27 mode).",
 "On-chip memory totals {m20k_mbit} Mbit across {m20k_blocks} M20K blocks; the DSP fabric offers {mult18} 18x18 or {mult27} 27x27 multipliers.",
 "Its DSP and RAM budget: {mult18} 18x18 multipliers ({mult27} at 27x27) and {m20k_blocks} M20K blocks totalling {m20k_mbit} Mbit.",
]
PKG = [
 "It comes in a {pins_txt}{pkgname}{body_txt}{io_txt}.",
 "The package is a {pins_txt}{pkgname}{body_txt}{io_txt}.",
 "Packaging: {pins_txt}{pkgname}{body_txt}{io_txt}.",
 "Physically it is a {pins_txt}{pkgname}{body_txt}{io_txt}.",
]
GRADE = [
 "It is {a_tname}-grade part with core speed grade {core}{pma_txt}{lp_txt}{vcc_txt}.",
 "Ordering-code fields: {tname} temperature, fabric speed grade {core}{pma_txt}{lp_txt}{vcc_txt}.",
 "Grade: {tname}; core speed grade {core}{pma_txt}{lp_txt}{vcc_txt}.",
 "The {grade} suffix means {tname} temperature and core speed grade {core}{pma_txt}{lp_txt}{vcc_txt}.",
]
# buyer guidance chosen by attribute (not by hash), so sibling codes that differ in one field get different text
ADV_TEMP = {
 "C": ["C-grade parts are rated 0 to 85 °C junction; an I-grade code can usually cover a C-grade BOM line, but not the reverse.",
       "Its commercial rating is 0 to 85 °C junction, so it should not be used against an industrial-grade BOM line."],
 "I": ["As an I-grade part it is rated -40 to 100 °C junction; C-grade codes are not a like-for-like substitute.",
       "Industrial rating: -40 to 100 °C junction, wider than the 0 to 85 °C of the C-grade siblings."],
 "M": ["Military (M) codes were special-order parts; confirm the temperature range with the factory documentation."],
}
ADV_VCC_ALT = "Altera notes {grade} parts can also run at 0.90 V on boards designed for the non-L grade."
ADV_SPEED = {
 "1": ["Grade 1 is the fastest core grade, so any slower substitute needs a repeat Quartus timing sign-off.",
       "As a grade-1 (fastest) part it has the fewest alternates; slower grades need timing re-verification."],
 "2": ["Changing from grade 2 alters both timing and, for some codes, the core-supply level, so check both.",
       "Grade 2 sits between the fastest (1) and slower (3, 4) fabrics; any grade change needs timing re-closure."],
 "3": ["A faster grade can often replace grade 3 after a timing re-run and a core-supply check.",
       "If grade 3 is short, a faster grade may be evaluated, provided timing and VCC are re-checked."],
 "4": ["Grade 4 is the slowest core grade, so faster grades are the usual alternates after timing and VCC checks.",
       "Faster grades (3, 2) are typical alternates for a grade-4 code, subject to a timing re-run."],
}
ADV_ROHS = {
 "G": "Per Intel, G codes use the same silicon as the N codes and are generally form, fit and function equivalent.",
 "N": "N (RoHS5) means leaded first-level bumps; Intel calls its G replacement generally form, fit and function equivalent.",
 "": "With no RoHS letter, it has leaded balls and tin-lead bumps, which matters for the assembly process.",
}
CONTEXT = [
 "Altera positioned Stratix V {vname} for {apps}.",
 "Altera's own target list for the {vname} variant was {apps}.",
 "Stratix V {vname} was aimed by Altera at {apps}.",
]
MIG = [
 "Per Altera's migration table, {npeers} other Stratix V device(s) share this footprint ({peers}); confirm with the Quartus Pin Migration View.",
 "Altera lists footprint migration in this package with {peers}; verify with the Pin Migration View before substituting.",
 "Same-footprint devices per Altera's migration table: {peers} (check pin migration in Quartus before relying on it).",
]
CTA = [
 "Send quantity, date-code and packaging requirements for a quote; third-party visual, X-ray or electrical checks can be arranged if required.",
 "Request a quote with your quantity and any date-code limits; independent inspection (marking, X-ray, JTAG ID read) can be arranged on request.",
 "Submit an RFQ with quantity and traceability needs; on request we can arrange independent lab inspection before shipment.",
 "Send an RFQ stating quantity and acceptable date codes; we will report available sources and can arrange independent inspection on request.",
 "For an RFQ, include quantity, target date codes and whether third-party testing is needed; we can arrange it on request.",
]

ORD = {1: "largest", 2: "second-largest", 3: "third-largest", 4: "fourth-largest", 5: "fifth-largest"}
NUMW = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}

def device_note(d):
    """Per-device sentence derived only from the SV51001 tables (differs between base devices)."""
    v, mem = d["variant"], d["member"]
    les = sorted({x[0] for x in MEMBER[v].values()}, reverse=True)
    rank = les.index(d["le_k"]) + 1
    same = [m for m, x in MEMBER[v].items() if x[0] == d["le_k"] and m != mem]
    n = len(MEMBER[v])
    if rank == len(les): pos = f"the smallest of the {NUMW[n]} Stratix V {v} devices by logic density"
    elif rank in ORD: pos = f"the {ORD[rank]} of the {NUMW[n]} Stratix V {v} devices by logic density" if n > 2 else f"the larger of the two Stratix V {v} devices"
    else: pos = f"a mid-density Stratix V {v} device"
    if same: pos += f" (equal to {', '.join(d['base'][:-2] + s for s in same)})"
    opts = sorted({k[2] for k in IO if k[0] == v and k[1] == mem})
    pk = opts[0] if len(opts) == 1 else ", ".join(opts[:-1]) + " and " + opts[-1]
    if len(opts) == 1:
        s = pick(d["pn"], "dev", [f"The {d['base']} is {pos}; Altera offered it only as {pk}.",
                                  f"Altera sold the {d['base']} only in the {pk} configuration; it is {pos}.",
                                  f"Within the family, the {d['base']} is {pos}, available solely as {pk}."])
    elif v == "E":
        s = f"The {d['base']} is {pos}; Altera offered it in the {pk} packages."
    else:
        s = pick(d["pn"], "dev", [f"The {d['base']} is {pos}; Altera offered it in {pk} package/transceiver combinations.",
                                  f"Altera built the {d['base']} in {NUMW.get(len(opts), len(opts))} package/transceiver options ({pk}); it is {pos}.",
                                  f"Within the family, the {d['base']} is {pos}, sold in {pk} configurations."])
    if v == "GS" and d["mult18"] == max(x[5] for x in MEMBER["GS"].values()):
        s = s[:-1] + ", and it has the highest multiplier count in the Stratix V family."
    return s

def lifecycle(d):
    pn = d["pn"]
    for name, rep in d["pdn"]:
        if name == "PDN1825":
            return pick(pn, "life", [
                "Obsolete: Intel PSG discontinued all Stratix V GT devices under PDN1825 (last orders May 2, 2019; last shipments November 2, 2019).",
                "Lifecycle: discontinued. PDN1825 withdrew every Stratix V GT ordering code, with last orders on May 2, 2019 and final shipments on November 2, 2019.",
                "This GT code is obsolete: PDN1825 set the last-order date at May 2, 2019 and the last-shipment date at November 2, 2019."])
        if name in ("PDN2007", "PDN2009"):
            why = ("leaded first-level bumps" if name == "PDN2007" else "leaded balls and tin-lead bumps")
            r = rep if rep and rep.startswith("5S") else None
            opts = [
                f"Obsolete: {name} discontinued this code ({why}); last orders were accepted September 30, 2020 and last shipments made March 30, 2021." + (f" Intel's listed replacement is {r}." if r else ""),
                f"Lifecycle: discontinued under {name} (last order September 30, 2020; last shipment March 30, 2021)." + (f" The notice names {r} as the replacement code." if r else ""),
                f"This ordering code appears in Intel's {name} discontinuance list, which closed orders on September 30, 2020 and shipments on March 30, 2021." + (f" {r} is the listed successor code." if r else ""),
            ]
            return pick(pn, "life", opts)
    if d["replaces"]:
        k, orig = d["replaces"][0]
        return pick(pn, "life", [
            f"Lifecycle: Intel named this lead-free (G) code in {k.upper()} as the replacement for {orig}; as fpgacenter treats Stratix V as obsolete, confirm factory status with Altera or an authorized distributor.",
            f"Status: {k.upper()} lists this code as the G replacement for {orig}. fpgacenter classes the whole Stratix V family as obsolete; check current factory status with Altera or an authorized distributor.",
            f"It is the RoHS6 successor Intel assigned to {orig} in {k.upper()}. We list Stratix V as an obsolete family, so factory availability of this code should be confirmed with Altera or an authorized distributor.",
        ])
    return "Lifecycle: fpgacenter treats Stratix V as an obsolete family; confirm factory status with Altera or an authorized distributor."

def fields(d):
    v = d["variant"]
    f = dict(pn=d["pn"], base=d["base"], vname=v, vdesc=VARIANT[v], le=d["le_k"], alms=f"{d['alms']:,}",
             m20k_mbit=d["m20k_mbit"], m20k_blocks=f"{d['m20k_blocks']:,}", mult18=f"{d['mult18']:,}", mult27=f"{d['mult27']:,}",
             apps=VARIANT_APPS[v], tname=d["temp_name"].split(" (")[0].lower() if d["temp"]!="M" else "military (M)")
    if v == "E":
        f["xc_intro"] = " and no high-speed transceivers"
    elif v == "GT":
        f["xc_intro"] = f" and {d['xcvr']} transceivers (4 x 28.05-Gbps GT plus 32 x 12.5-Gbps GX channels)"
    else:
        f["xc_intro"] = f" and {d['xcvr']} transceivers"
    f["pins_txt"] = f"{d['pins']}-pin " if d.get("pins") else ""
    f["pkgname"] = PKG_TYPE[d["pkg_type"]] + f", code {d['pkg_type']}{d['pkg_code']}"
    f["body_txt"] = f", {d['body_mm']} mm, 1.0 mm pitch" if d.get("body_mm") else ""
    f["io_txt"] = (f" with {d['gpio']} user I/Os and {d['lvds']} full-duplex LVDS channels" if d.get("gpio") else "")
    f["trange"] = f" ({d['temp_range']})" if d.get("temp_range") else ""
    f["core"] = d["core"]
    f["pma_txt"] = (f", transceiver speed grade {d['pma']} ({d['xcvr_rate']})" if v != "E" and d.get("xcvr_rate") else "")
    f["lp_txt"] = ", low-power (L) option" if d["suffix_dec"].get("power") else ""
    f["grade"] = d["grade"]
    f["a_tname"] = ("an " if f["tname"][:1] in "aeiou" else "a ") + f["tname"]
    f["vcc_txt"] = (f", with a {d['vcc']} V typical core supply" if d.get("vcc") else "")
    col = migr_col(d)
    peers = [p for p in MIGR.get(col, []) if p != d["base"]] if col else []
    f["peers"] = ", ".join(peers); f["npeers"] = len(peers)
    return f, peers

def words(t): return len(t.split())

def build(pn):
    d = decode(pn)
    if not d["valid"]:
        raise ValueError(f"{pn}: {d['notes']}")
    f, peers = fields(d)
    s_intro = pick(pn, "intro", INTRO).format(**f)
    s_res = pick(pn, "res", RES).format(**f)
    s_pkg = pick(pn, "pkg", PKG).format(**f)
    s_grade = pick(pn, "grade", GRADE).format(**f)
    s_temp = pick(pn, "tadv", ADV_TEMP[d["temp"]])
    s_vccalt = ADV_VCC_ALT.format(**f) if d.get("vcc_alt") else ""
    s_spd = pick(pn, "spd", ADV_SPEED[d["core"]])
    rk = d["suffix_dec"].get("rohs") or ""
    rk = "G" if rk.startswith("RoHS6") else "N" if rk.startswith("RoHS5") else "" if not rk else None
    s_rohs = ADV_ROHS[rk] if rk is not None else ""
    s_ctx = pick(pn, "ctx", CONTEXT).format(**f)
    s_dev = device_note(d)
    s_mig = pick(pn, "mig", MIG).format(**f) if peers else ""
    s_life = lifecycle(d)
    s_cta = pick(pn, "cta", CTA)
    mid = [s_res, s_pkg] if pick(pn, "order", [0, 1]) == 0 else [s_pkg, s_res]
    adv = [s_temp, s_vccalt, s_spd, s_rohs] if pick(pn, "order3", [0, 1]) == 0 else [s_temp, s_vccalt, s_rohs, s_spd]
    tail = [s_mig, s_life, s_cta] if pick(pn, "order2", [0, 1]) == 0 else [s_life, s_mig, s_cta]
    body = [x for x in [s_intro, s_dev] + mid + [s_grade] + adv + tail if x]   # s_ctx (applications) lives on the series page
    desc = " ".join(body)
    # length guard: drop optional sentences in priority order until <= 200 words
    for drop in (s_mig, s_rohs, s_spd, s_vccalt, s_res, s_dev):
        if words(desc) <= 200: break
        if drop and drop in body: body.remove(drop); desc = " ".join(body)
    pk = (f"{d['pkg_type']}{d['pins']} {PKG_SHORT[d['pkg_type']]}" if d.get("pins") else PKG_SHORT[d["pkg_type"]])
    title = pick(pn, "title", [
        f"{pn} Stratix V {d['variant']} FPGA, {d['le_k']}K LE, {pk} | RFQ",
        f"{pn} | Altera Stratix V {d['variant']} FPGA, {pk} (Obsolete)",
        f"{pn} Altera Stratix V {d['variant']}, {d['le_k']}K LE, {pk} - RFQ",
    ])
    if len(title) > 60: title = f"{pn} Stratix V {d['variant']} FPGA | RFQ"
    xc = "no transceivers" if d["variant"] == "E" else f"{d['xcvr']} transceivers"
    meta = pick(pn, "meta", [
        f"{pn}: obsolete Altera Stratix V {d['variant']} FPGA, {d['le_k']}K LEs, {xc}, {pk}, {d['temp_name'].split(' ')[0].lower()} grade. Request a quote.",
        f"Source the discontinued {pn} Stratix V {d['variant']} FPGA ({d['le_k']}K LEs, {xc}, {pk}). Decoded specs, PDN status and RFQ.",
        f"{pn} Stratix V {d['variant']} ({d['le_k']}K LEs, {xc}, {pk}): ordering-code decode, discontinuance notice and RFQ for legacy builds.",
    ])
    if len(meta) > 160: meta = f"{pn}: obsolete Stratix V {d['variant']} FPGA, {d['le_k']}K LEs, {pk}. Decoded specs, PDN status, RFQ."
    if len(meta) < 120: meta = meta.rstrip(".") + ". Ordering-code decode and PDN status."
    spec = spec_table(d)
    return dict(pn=pn, url=URL.format(pn=pn), title=title, meta=meta, description=desc, spec=spec, decode=d)

def spec_table(d):
    v = d["variant"]; rows = [("Manufacturer", "Altera"), ("Family / variant", f"Stratix V {v} ({VARIANT[v]})"),
        ("Device (member)", d["base"])]
    if d.get("hardip"): rows.append(("Embedded hard IP variant", HARDIP[d["hardip"]]))
    rows += [("Logic elements", f"{d['le_k']}K"), ("ALMs", f"{d['alms']:,}"), ("Registers", f"{d['regs_k']:,}K"),
             ("M20K memory", f"{d['m20k_blocks']:,} blocks / {d['m20k_mbit']} Mbit"),
             ("Variable-precision multipliers", f"{d['mult18']:,} (18x18) / {d['mult27']:,} (27x27)"),
             ("Fractional PLLs", str(d["plls"]))]
    if v == "GT": rows.append(("Transceivers", "36 (4 x 28.05-Gbps GT + 32 x 12.5-Gbps GX)"))
    elif v != "E": rows.append(("Transceivers", f"{d['xcvr']} (family max 14.1 Gbps)"))
    else: rows.append(("Transceivers", "None (E variant)"))
    if v != "E" and d.get("xcvr_rate"): rows.append(("Transceiver speed grade", f"{d['pma']} - {d['xcvr_rate']}"))
    if d.get("gpio"): rows.append(("User I/O / full-duplex LVDS", f"{d['gpio']} / {d['lvds']} (GPIO count excludes transceiver pins)"))
    pkg = PKG_TYPE[d["pkg_type"]] + f", code {d['pkg_type']}{d['pkg_code']}"
    if d.get("pins"): pkg += f", {d['pins']} pins"
    if d.get("body_mm"): pkg += f", {d['body_mm']} mm, 1.0 mm pitch"
    rows.append(("Package", pkg))
    rows.append(("Operating temperature", d["temp_name"] + (f", {d['temp_range']}" if d.get("temp_range") else " (range: see factory data)")))
    rows.append(("Core (fabric) speed grade", f"{d['core']} (1 = fastest)"))
    sd = d["suffix_dec"]
    if sd.get("power"): rows.append(("Power option", sd["power"]))
    rows.append(("RoHS code", sd["rohs"] if sd.get("rohs") else "No RoHS letter in code"))
    if d["pdn"]:
        rows.append(("Lifecycle", "Obsolete - " + "; ".join(n + (f" (replacement: {r})" if r and r.startswith("5S") else "") for n, r in d["pdn"])))
    elif d["replaces"]:
        rows.append(("Lifecycle", f"Obsolete family (fpgacenter policy); G-suffix replacement for {d['replaces'][0][1]} per {d['replaces'][0][0].upper()}"))
    col = migr_col(d)
    peers = [p for p in MIGR.get(col, []) if p != d["base"]] if col else []
    if peers: rows.append(("Footprint migration (SV51001 Table 6)", ", ".join(peers) + " - verify in Quartus Pin Migration View"))
    rows.append(("Design software", "Quartus II / Quartus Prime Standard Edition (not Pro)"))
    rows.append(("Data source", "Altera SV51001 Device Overview, SV53001 Datasheet, Intel PDN notices"))
    return rows

SAMPLES = ["5SGXEA7K2F40C2", "5SGXMA3E3H29I3N", "5SGXMA5H3F35C4N", "5SGXEA7N1F40C1G", "5SGXMA9N1F45C2LG",
           "5SGXMBBR1H43C2N", "5SGTMC7K3F40I3N", "5SGSED8N2F45I2LG", "5SEEBH40I4G"]

def md_table(rows):
    out = ["| Attribute | Value |", "|---|---|"]
    out += [f"| {a} | {b} |" for a, b in rows]
    return "\n".join(out)

def main(pns, out_md, out_csv, out_json):
    res = [build(p) for p in pns]
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["PN", "url", "title", "meta", "description"])
        for r in res: w.writerow([r["pn"], r["url"], r["title"], r["meta"], r["description"]])
    json.dump([{k: v for k, v in r.items()} for r in res], open(out_json, "w"), indent=1, default=str)
    if out_md:
        L = ["# Stratix V part-page samples (pilot)", "",
             "Generated by `gen_parts.py` from decoded ordering-code fields + verified family tables (`sv_facts.py`). "
             "No stock counts or prices are included by design. Validation: see `check_desc.py` report at the end of this file / in the Word document.", ""]
        L.append("| # | PN | Variant | LE | Transceivers | Package | Temp | Core / XCVR grade | Suffix | PDN status |")
        L.append("|---|---|---|---|---|---|---|---|---|---|")
        for i, r in enumerate(res, 1):
            d = r["decode"]
            L.append(f"| {i} | {r['pn']} | {d['variant']}{('-'+d['hardip']) if d.get('hardip') else ''} | {d['le_k']}K | {d['xcvr']} | "
                     f"{d['pkg_type']}{d['pkg_code']} ({d.get('pins')}) | {d['temp']} | {d['core']} / {d.get('pma') or '-'} | {d['suffix'] or '-'} | "
                     f"{', '.join(n for n,_ in d['pdn']) or ('G replacement ('+d['replaces'][0][0].upper()+')' if d['replaces'] else '-')} |")
        L.append("")
        for i, r in enumerate(res, 1):
            L += [f"## {i}. {r['pn']}", "", f"URL: {r['url']}", "",
                  f"**Title tag** ({len(r['title'])} chars): {r['title']}", "",
                  f"**Meta description** ({len(r['meta'])} chars): {r['meta']}", "",
                  f"**H1:** {r['pn']} - Altera Stratix V {r['decode']['variant']} FPGA", "",
                  f"**Description** ({words(r['description'])} words):", "", r["description"], "",
                  "**Spec table:**", "", md_table(r["spec"]), ""]
            if r["decode"]["notes"]: L += ["Decoder notes (fields omitted): " + "; ".join(r["decode"]["notes"]), ""]
        open(out_md, "w", encoding="utf-8").write("\n".join(L))
    return res

if __name__ == "__main__":
    main(SAMPLES, os.path.join(HERE, "stratix_v_part_samples.md"), os.path.join(HERE, "stratix_v_part_samples.csv"),
         os.path.join(HERE, "stratix_v_part_samples.json"))
    print("ok")
