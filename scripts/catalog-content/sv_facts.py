"""Stratix V verified fact tables + ordering-code decoder.

Every value here is transcribed from a public Altera/Intel document (see SOURCES).
If a field cannot be decoded from these tables, the decoder returns None and the
generator OMITS it (never guesses).
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))

SOURCES = {
    "S1": "Altera, Stratix V Device Overview (SV51001 / doc 683258), Family Plan tables 2-6 and Figure 2 'Ordering Information'. https://docs.altera.com/r/docs/683258/current/stratix-v-device-overview/stratix-v-family-plan",
    "S2": "Altera, Volume 2 Stratix V Device Datasheet (SV53001, 2019-05-31): Table 1/2 speed-grade offering, Table 6 recommended operating conditions (VCC, TJ). https://docs.altera.com/v/u/docs/654086/volume-2-stratix-v-device-datasheet",
    "S3": "Intel PSG, PDN1825 (issued 2018-11-02): discontinuance of Stratix V GT devices. https://docs.altera.com/v/u/docs/677819/product-discontinuance-notification-pdn1825",
    "S4": "Intel, PDN2007 rev 1.1.0 (issued 2020-06-12): discontinuance of OPNs with leaded 1st-level solder bumps ('N' suffix) for Arria II GZ, Arria V, Stratix III/IV/V.",
    "S5": "Intel, PDN2009 (issued 2020-03-30): discontinuance of OPNs with leaded solder balls + eutectic Sn-Pb bumps. https://docs.altera.com/api/khub/documents/6OdCJXwTGLbI81aPS0eBQQ/content",
    "S6": "Altera, Quartus Software Latest Version for Device Support. https://www.altera.com/design/guidance/software/device-support",
    "S7": "Altera press release, 19 April 2010, 'Altera Unveils 28-nm Stratix V FPGA Family' (via EEJournal / SEC exhibit 99.1).",
}

VARIANT = {
    "GX": "14.1-Gbps transceivers",
    "GT": "28.05-Gbps transceivers",
    "GS": "DSP-oriented, 14.1-Gbps transceivers",
    "E":  "highest logic density, no transceivers",
}
# Target applications exactly as worded by Altera in SV51001 "Stratix V Family Variants"
VARIANT_APPS = {
    "GT": "40G/100G/400G optical communications systems and optical test systems",
    "GX": "40G/100G optical transport, packet processing and traffic management in wireline, military communications and network test equipment",
    "GS": "transceiver-based, DSP-centric designs in wireline, military, broadcast and high-performance computing",
    "E":  "ASIC and system emulation, diagnostic imaging and instrumentation",
}
HARDIP = {"M": "Mainstream (one PCIe hard IP block)",
          "E": "Extended (two or four PCIe hard IP blocks, depending on device and package)"}

# member: LE(K), ALMs, registers(K), M20K blocks, M20K Mbit, 18x18, 27x27, fPLLs, max DDR3 x72
MEMBER = {
 "GX": {"A3":(340,128300,513,957,19,512,256,"20 (24 in F1517)",6),"A4":(420,158500,634,1900,37,512,256,24,6),
        "A5":(490,185000,740,2304,45,512,256,28,6),"A7":(622,234720,939,2560,50,512,256,28,6),
        "A9":(840,317000,1268,2640,52,704,352,28,6),"AB":(952,359200,1437,2640,52,704,352,28,6),
        "B5":(490,185000,740,2100,41,798,399,24,4),"B6":(597,225400,902,2660,52,798,399,24,4),
        "B9":(840,317000,1268,2640,52,704,352,32,4),"BB":(952,359200,1437,2640,52,704,352,32,4)},
 "GT": {"C5":(425,160400,642,2304,45,512,256,28,4),"C7":(622,234720,939,2560,50,512,256,28,4)},
 "GS": {"D3":(236,89000,356,688,13,1200,600,20,2),"D4":(360,135840,543,957,19,2088,1044,"20 (24 in F1517)",4),
        "D5":(457,172600,690,2014,39,3180,1590,24,4),"D6":(583,220000,880,2320,45,3550,1775,28,6),
        "D8":(695,262400,1050,2567,50,3926,1963,28,6)},
 "E":  {"E9":(840,317000,1268,2640,52,704,352,28,6),"EB":(952,359200,1437,2640,52,704,352,28,6)},
}
XCVR_COUNT = {"E":12,"H":24,"K":36,"N":48,"R":66}
PINS = {"29":780,"35":1152,"40":1517,"43":1760,"45":1932}
PKG_TYPE = {"F":"FineLine BGA (FBGA)","H":"Hybrid FineLine BGA"}
PKG_SHORT = {"F":"FBGA","H":"Hybrid FBGA"}
BODY_MM = {"H29":"33 x 33","F35":"35 x 35","F40":"40 x 40","F43":"42.5 x 42.5","H43":"45 x 45","F45":"45 x 45","H40":"45 x 45"}
# (variant, member, xcvr letter or '', pkgtype+pins) -> (GPIO, full-duplex LVDS, transceivers) from SV51001 tables 2-5
IO = {}
def _io(v, members, key, val):
    for m in members: IO[(v, m, key)] = val
_io("GX",["A3"],"EH29",(360,90,12)); _io("GX",["A3"],"HF35",(432,108,24))
_io("GX",["A4","A5","A7"],"HF35",(552,138,24)); _io("GX",["A3","A4","A5","A7"],"KF35",(432,108,36))
_io("GX",["A3","A4","A5","A7"],"KF40",(696,174,36)); _io("GX",["A9","AB"],"KH40",(696,174,36))
_io("GX",["A5","A7"],"NF40",(600,150,48)); _io("GX",["A5","A7","A9","AB"],"NF45",(840,210,48))
_io("GX",["B5","B6"],"RF40",(432,108,66)); _io("GX",["B5","B6"],"RF43",(600,150,66)); _io("GX",["B9","BB"],"RH43",(600,150,66))
_io("GT",["C5","C7"],"KF40",(600,150,36))
_io("GS",["D3","D4"],"EH29",(360,90,12)); _io("GS",["D3","D4"],"HF35",(432,108,24)); _io("GS",["D5"],"HF35",(552,138,24))
_io("GS",["D4","D5","D6","D8"],"KF40",(696,174,36)); _io("GS",["D6","D8"],"NF45",(840,210,48))
_io("E",["E9","EB"],"H40",(696,174,None)); _io("E",["E9","EB"],"F45",(840,210,None))

# Transceiver PMA speed grade -> max data rate (SV53001 Table 1/2)
PMA_RATE = {"GX":{"1":"14.1 Gbps","2":"12.5 Gbps","3":"8.5 Gbps"},
            "GS":{"1":"14.1 Gbps","2":"12.5 Gbps","3":"8.5 Gbps"},
            "GT":{"2":"28.05 Gbps GT / 12.5 Gbps GX channels","3":"25.78 Gbps GT / 12.5 Gbps GX channels"}}
# Allowed (PMA grade -> core grades) per SV53001 Table 1 (GX/GS) and Table 2 (GT)
COMBO = {"GX":{"1":{"C1","C2","I2"},"2":{"C1","C2","C3","I2","I3"},"3":{"C2","C3","C4","I3","I4"}},
         "GT":{"2":{"C1","C2"},"3":{"C1","C2","I2","I3"}}}
COMBO["GS"] = COMBO["GX"]
TEMP = {"C":("Commercial","0 to 85 °C junction"),"I":("Industrial","-40 to 100 °C junction"),
        "M":("Military (M)", None)}   # M range not published in SV51001 -> omitted

# Core VCC (typ) by grade, SV53001 Table 6; note (3): C2L and I2L can also run at 0.90 V on boards designed for C2/I2
VCC = {"C1":"0.90","C2":"0.90","I2":"0.90","I3YY":"0.90",
       "C2L":"0.85","C3":"0.85","C4":"0.85","I2L":"0.85","I3":"0.85","I3L":"0.85","I4":"0.85"}

PDN = json.load(open(os.path.join(HERE, "sources", "pdn_lists.json")))
PDN_SET = {k: set(v["disc"]) for k, v in PDN.items()}
REPL_OF = {}  # G code -> original code it replaces
for k in ("pdn2007","pdn2009"):
    for orig, rep in PDN[k]["rep"].items():
        if rep.startswith("5S"): REPL_OF.setdefault(rep, []).append((k, orig))

RX_T = re.compile(r"^5S(GX|GT|GS)([ME])([A-D][0-9AB])([EHKNR])([1-3])([FH])(\d\d)([CIM])([1-4])([A-Z]*)$")
RX_E = re.compile(r"^5SE(E9|EB)([FH])(\d\d)([CIM])([1-4])([A-Z]*)$")

def decode(pn):
    pn = pn.strip().upper()
    d = {"pn": pn, "valid": False, "notes": []}
    m = RX_T.match(pn)
    if m:
        v, hip, mem, xc, pma, pt, pc, tg, core, suf = m.groups()
        d.update(variant=v, hardip=hip, member=mem, xcvr_letter=xc, xcvr=XCVR_COUNT[xc], pma=pma)
    else:
        m = RX_E.match(pn)
        if not m:
            d["notes"].append("ordering code does not match the SV51001 Figure 2 pattern"); return d
        mem, pt, pc, tg, core, suf = m.groups(); v = "E"
        d.update(variant="E", hardip=None, member=mem, xcvr_letter="", xcvr=0, pma=None)
    d.update(pkg_type=pt, pkg_code=pc, pins=PINS.get(pc), temp=tg, core=core, suffix=suf)
    if d["pins"] is None: d["notes"].append(f"package code {pt}{pc} not in SV51001 pin-count legend: pin count omitted")
    if mem not in MEMBER[v]:
        d["notes"].append(f"member code {mem} not in {v} family plan"); return d
    d["base"] = f"5S{v}{mem}" if v != "E" else f"5SE{mem}"
    le, alm, reg, m20k, mbit, m18, m27, pll, ddr = MEMBER[v][mem]
    d.update(le_k=le, alms=alm, regs_k=reg, m20k_blocks=m20k, m20k_mbit=mbit, mult18=m18, mult27=m27, plls=pll, ddr3=ddr)
    key = (d["xcvr_letter"] + pt + pc) if v != "E" else (pt + pc)
    io = IO.get((v, mem, key))
    d["pkg_key"] = key; d["body_mm"] = BODY_MM.get(pt+pc)
    if io is None:
        d["notes"].append(f"package/transceiver combination {key} not listed for {d['base']} in SV51001: GPIO/LVDS omitted")
    else:
        d.update(gpio=io[0], lvds=io[1])
        if v != "E" and io[2] != d["xcvr"]:
            d["notes"].append("transceiver count mismatch vs package table"); return d
    if v != "E":
        d["xcvr_rate"] = PMA_RATE[v].get(pma)
        if d["xcvr_rate"] is None:
            d["notes"].append(f"PMA grade {pma} not in datasheet for {v}: data rate omitted")
        if tg in "CI" and pma in COMBO[v] and (tg+core) not in COMBO[v][pma]:
            d["notes"].append(f"PMA grade {pma} + core {tg}{core} not in datasheet speed-grade table (OPN may still be real; check PDN list)")
    # suffix decode (SV51001 Fig.2: L = low power; RoHS N = RoHS5, G = RoHS6, P = leaded; YY = special order; ES = engineering sample)
    s = suf; dec = {}
    if s.endswith("ES"): dec["es"] = True; s = s[:-2]
    if s.startswith("YY"): dec["yy"] = True; s = s[2:]
    if s.startswith("L"): dec["power"] = "Low-power (L)"; s = s[1:]
    if s[:1] in ("N","G","P"):
        dec["rohs"] = {"N":"RoHS5 (N)","G":"RoHS6, fully lead-free (G)","P":"Leaded (P)"}[s[0]]; s = s[1:]
    elif s == "":
        dec["rohs"] = None
    if s:
        dec["undecoded"] = s   # e.g. W, CV, AF - not documented in SV51001 -> omit meaning
    d["suffix_dec"] = dec
    d["temp_name"], d["temp_range"] = TEMP[tg]
    g = tg + core + ("YY" if dec.get("yy") else "") + ("L" if dec.get("power") else "")
    d["grade"] = g; d["vcc"] = VCC.get(g); d["vcc_alt"] = g in ("C2L", "I2L")
    # lifecycle evidence
    life = []
    if pn in PDN_SET["pdn1825"]: life.append(("PDN1825", None))
    for k in ("pdn2007","pdn2009"):
        if pn in PDN_SET[k]: life.append((k.upper(), PDN[k]["rep"].get(pn)))
    d["pdn"] = life
    d["replaces"] = REPL_OF.get(pn, [])
    d["real_opn"] = bool(life or d["replaces"])
    d["valid"] = True
    return d

if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]: print(json.dumps(decode(p), indent=1, default=str))
