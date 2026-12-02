#!/usr/bin/env python3
"""Automated content checks for fpgacenter part pages (pilot: Altera Stratix V).

Usage:
  python3 check_desc.py                      # check stratix_v_part_samples.csv (+ series page)
  python3 check_desc.py --csv other.csv      # any CSV with PN,title,meta,description
  python3 check_desc.py --stress 400         # also generate N random catalogue PNs and check them
  python3 check_desc.py --catalogue          # also audit lifecycle field in ../clean/parts_clean.csv
Exit code 1 if any FAIL.
"""
import argparse, csv, itertools, os, random, re, sys
from sv_facts import decode

HERE = os.path.dirname(os.path.abspath(__file__))
OBSOLETE_FAMILIES = {"Altera Stratix V"}          # families the owner has ruled obsolete

# R1 - claims that are wrong or unverifiable for an obsolete 28-nm family
FORBIDDEN = [r"\b5G\b", r"\bAI\b", r"artificial intelligence", r"machine learning", r"\bdeep learning\b",
             r"data[- ]?cent(er|re)s?", r"\bcloud\b", r"\bIoT\b", r"edge computing", r"autonomous", r"\bADAS\b",
             r"\blatest\b", r"next[- ]generation", r"cutting[- ]edge", r"state[- ]of[- ]the[- ]art", r"\bnewest\b",
             r"new designs?", r"in (full |mass |volume )?production(?!\?)", r"\bactive\b", r"currently (manufactured|produced)",
             r"recommended for new", r"\bNRND\b"]
# R2 - commercial claims we must not make (stock / price / guarantees)
COMMERCIAL = [r"\bin stock\b", r"\bstock\b", r"\d+\s*(pcs|pieces|units|reels?|trays?)\b", r"\bqty\b", r"\$\s*\d", r"\bUSD\b",
              r"\bprice[sd]?\b", r"\bcheapest\b", r"\blowest\b", r"\bbest\b", r"100\s*%", r"\bguarantee", r"\bwarrant",
              r"\bgenuine\b", r"\boriginal (and )?new\b", r"\b(100% )?original (stock|parts?)\b", r"factory[- ]sealed", r"brand[- ]new", r"ships? (today|same day|immediately)",
              r"ready to ship", r"\bfresh\b"]
# R10 - features of OTHER families (copy-paste leakage)
OTHER_FAMILY = [r"Stratix 10", r"Agilex", r"Arria 10", r"UltraScale", r"Virtex", r"Kintex", r"\bHBM\d?\b", r"PCIe Gen ?[45]",
                r"\bDDR4\b", r"\bDDR5\b", r"\b(14|16|7|10)[- ]?nm\b", r"58 ?G", r"PAM4"]

ALLOWED_CONST = {"28", "1.0", "18", "27", "18x18", "27x27", "14.1", "12.5", "40", "100", "400", "2", "30",
                 "2019", "2020", "2021", "1", "0", "85", "-40", "100"}

def numbers(text):
    t = re.sub(r"\b5S[A-Z0-9]+\b", " ", text)                 # strip ordering codes / device names
    t = re.sub(r"\bPDN\d+\b", " ", t)
    t = re.sub(r"\bM20K\b|\bRoHS\d\b|\b[EHKNR]?[FH]\d\d\b|\b[FH]\d{3,4}\b", " ", t)   # package codes like KF40 / F1517
    t = re.sub(r"(?<=[A-Za-z])-(?=\d)", " ", t)              # 'grade-2' -> 'grade 2' (not a minus sign)
    t = re.sub(r"\b(\d+)x(\d+)\b", r"\1 \2", t)
    t = re.sub(r"\b(\d+)G/", r"\1 ", t).replace("G/", " ")
    return [n.rstrip(".,") for n in re.findall(r"-?\d[\d,]*(?:\.\d+)?", t)]

def allowed_numbers(d):
    a = set(ALLOWED_CONST)
    for k in ("le_k", "alms", "regs_k", "m20k_blocks", "m20k_mbit", "mult18", "mult27", "ddr3", "gpio", "lvds", "pins", "xcvr", "core", "pma"):
        v = d.get(k)
        if v is not None: a |= {str(v), f"{v:,}" if isinstance(v, int) else str(v)}
    if isinstance(d.get("plls"), int): a.add(str(d["plls"]))
    a |= {d.get("pkg_code") or "", d.get("vcc") or "", "0.90", "3", "4"}
    for s in (d.get("body_mm") or "", d.get("xcvr_rate") or "", d.get("temp_range") or ""):
        a |= set(re.findall(r"-?\d+(?:\.\d+)?", s))
    if d["variant"] == "GT": a |= {"4", "32", "28.05", "25.78", "36"}
    return a

def shingles(text, n=5):
    w = re.findall(r"[a-z0-9\.\-]+", text.lower())
    return {" ".join(w[i:i+n]) for i in range(max(0, len(w)-n+1))}

def skeleton(text):
    t = re.sub(r"\b5S[A-Z0-9]+\b", "PN", text)
    return re.sub(r"\d[\d,\.]*", "#", t)

def jacc(a, b): return len(a & b) / max(1, len(a | b))

def check_row(r):
    """return list of (severity, rule, message)"""
    out = []; pn = r["PN"]; title, meta, desc = r["title"], r["meta"], r["description"]
    alltext = " ".join([title, meta, desc])
    d = decode(pn)
    if not d["valid"]:
        return [("FAIL", "R0-decode", f"ordering code not decodable: {d['notes']}")]
    for pat in FORBIDDEN:
        m = re.search(pat, alltext, re.I)
        if m: out.append(("FAIL", "R1-forbidden-term", f"'{m.group(0)}' (claim not valid for an obsolete family)"))
    for pat in COMMERCIAL:
        m = re.search(pat, alltext, re.I)
        if m: out.append(("FAIL", "R2-stock/price/guarantee", f"'{m.group(0)}'"))
    for pat in OTHER_FAMILY:
        m = re.search(pat, alltext, re.I)
        if m: out.append(("FAIL", "R10-other-family-leak", f"'{m.group(0)}'"))
    # R3 PN presence
    if not title.startswith(pn): out.append(("FAIL", "R3-pn", "title must start with the exact PN"))
    if pn not in meta: out.append(("FAIL", "R3-pn", "PN missing in meta"))
    if pn not in desc: out.append(("FAIL", "R3-pn", "PN missing in description"))
    # R4 lifecycle wording
    if not re.search(r"obsolete|discontinu", desc, re.I): out.append(("FAIL", "R4-lifecycle", "description must state obsolete/discontinued"))
    if not re.search(r"obsolete|discontinu", meta + title, re.I): out.append(("WARN", "R4-lifecycle", "title/meta does not signal obsolete status"))
    if d["pdn"]:
        for name, rep in d["pdn"]:
            if name not in desc: out.append(("FAIL", "R4-pdn", f"PN is listed in {name}; cite it"))
            if rep and rep.startswith("5S") and rep not in desc: out.append(("WARN", "R4-pdn", f"replacement {rep} not mentioned"))
    # R5 attribute consistency (text must agree with decoded ordering code)
    v = d["variant"]
    if not re.search(rf"Stratix V {v}\b", alltext): out.append(("FAIL", "R5-variant", f"variant 'Stratix V {v}' not stated"))
    for other in {"GX", "GT", "GS"} - {v}:
        if re.search(rf"Stratix V {other}\b(?! channels)", desc) and not (v == "GT" and other == "GX"):
            if not re.search(r"migration|footprint", desc): out.append(("FAIL", "R5-variant", f"mentions Stratix V {other}"))
    m = [x.replace(",", "") for x in re.findall(r"(\d[\d,]*)K (?:logic elements|LEs?)\b", alltext)]
    if not m: out.append(("FAIL", "R5-le", "logic element count missing"))
    elif any(int(x) != d["le_k"] for x in m): out.append(("FAIL", "R5-le", f"LE count {m} != {d['le_k']}K"))
    for x in re.findall(r"\b(\d{3,4})-pin\b", desc):
        if d.get("pins") is None or int(x) != d["pins"]: out.append(("FAIL", "R5-pins", f"{x}-pin != decoded {d.get('pins')}"))
    if d.get("pins") and str(d["pins"]) not in desc: out.append(("FAIL", "R5-pins", "pin count missing"))
    hyb = d["pkg_type"] == "H"
    if hyb != bool(re.search(r"Hybrid", desc)): out.append(("FAIL", "R5-package", "Hybrid/standard FBGA wording does not match package letter"))
    if v == "E":
        if re.search(r"\b\d+ (?:x )?transceivers|Gbps", desc): out.append(("FAIL", "R5-xcvr", "E variant has no transceivers"))
    else:
        cnt = re.findall(r"(\d+) transceivers", alltext)
        if any(int(c) != d["xcvr"] for c in cnt): out.append(("FAIL", "R5-xcvr", f"transceiver count {cnt} != {d['xcvr']}"))
        if v != "GT" and re.search(r"28(\.05)? ?-?Gbps|25\.78", desc): out.append(("FAIL", "R5-xcvr", "28G/25.78G rates only exist on GT"))
    tg = d["temp"]
    if tg == "C" and ("0 to 85" not in desc or "-40 to 100" in desc): out.append(("FAIL", "R5-temp", "C grade must state 0 to 85 °C and must not state -40 to 100 °C"))
    if tg == "I" and "-40 to 100" not in desc: out.append(("FAIL", "R5-temp", "I grade must state -40 to 100 °C"))
    if tg == "M" and re.search(r"-55|125", desc): out.append(("FAIL", "R5-temp", "M range is not published in SV51001: omit"))
    sg = re.findall(r"(?:core|fabric) speed grade (\d)", desc)
    if not sg or any(s != d["core"] for s in sg): out.append(("FAIL", "R5-speed", f"core speed grade {sg} != {d['core']}"))
    if d.get("pma"):
        tsg = re.findall(r"transceiver speed grade (\d)", desc)
        if any(s != d["pma"] for s in tsg): out.append(("FAIL", "R5-speed", f"transceiver speed grade {tsg} != {d['pma']}"))
    lp = bool(d["suffix_dec"].get("power"))
    if lp != bool(re.search(r"low-power", desc, re.I)): out.append(("FAIL", "R5-suffix", "low-power wording does not match L suffix"))
    if d["suffix_dec"].get("undecoded") and re.search(r"\bW suffix|\bCV\b", desc): out.append(("FAIL", "R13-suffix", "explains an undocumented suffix"))
    # R6 every number must come from the verified fact set
    allowed = allowed_numbers(d)
    allowed.add(str(len(set(re.findall(r"\b5S(?:GX|GS|GT|E)[A-Z0-9]{2}\b", desc)) - {d.get("base")})))  # migration peer count
    bad = sorted({n for n in numbers(desc + " " + meta + " " + title) if n not in allowed})
    if bad: out.append(("FAIL", "R6-unverified-number", f"numbers not in fact table: {bad}"))
    # R7 length
    if len(title) > 60: out.append(("FAIL", "R7-length", f"title {len(title)} chars > 60"))
    if not 120 <= len(meta) <= 160: out.append(("FAIL", "R7-length", f"meta {len(meta)} chars (need 120-160)"))
    wc = len(desc.split())
    if not 120 <= wc <= 200: out.append(("FAIL", "R7-length", f"description {wc} words (need 120-200)"))
    # R11 required sourcing/RFQ cue, R12 no first-hand claims
    if not re.search(r"RFQ|quote", desc, re.I): out.append(("WARN", "R11-cta", "no RFQ call to action"))
    if re.search(r"\bwe (test|inspect|certify|verify) (all|every)\b", desc, re.I): out.append(("FAIL", "R12-claim", "unconditional inspection claim"))
    return out

def sibling_key(pn):
    d = decode(pn)
    return d.get("base") if d["valid"] else pn     # same die -> sibling

def dup_checks(rows, series_text=None, raw_max=0.50, raw_warn=0.35, sib_warn=0.75, sib_max=0.85, skel_max=0.80):
    """R8: different devices must differ (raw 5-gram Jaccard <= raw_max).
    Siblings (same die, e.g. 5SGXA7; differ in package/temp/speed/suffix) are allowed more
    overlap because the silicon facts are identical: WARN > sib_warn, FAIL > sib_max (near-duplicate)."""
    out = []; raw = {r["PN"]: shingles(r["description"]) for r in rows}
    sk = {r["PN"]: shingles(skeleton(r["description"])) for r in rows}
    worst_raw = (0, None); worst_sk = (0, None)
    for a, b in itertools.combinations(raw, 2):
        j = jacc(raw[a], raw[b]); k = jacc(sk[a], sk[b])
        if j > worst_raw[0]: worst_raw = (j, (a, b))
        if k > worst_sk[0]: worst_sk = (k, (a, b))
        sib = sibling_key(a) == sibling_key(b)
        if not sib and j > raw_max: out.append(("FAIL", "R8-duplicate", f"{a} vs {b}: 5-gram Jaccard {j:.2f} > {raw_max} (different devices)"))
        elif not sib and j > raw_warn: out.append(("WARN", "R8-similar", f"{a} vs {b}: 5-gram Jaccard {j:.2f} > {raw_warn}"))
        if sib and j > sib_max: out.append(("FAIL", "R8-duplicate-sibling", f"{a} vs {b}: Jaccard {j:.2f} > {sib_max}"))
        elif sib and j > sib_warn: out.append(("WARN", "R8-sibling", f"{a} vs {b}: Jaccard {j:.2f} > {sib_warn}"))
        if k > skel_max: out.append(("WARN", "R8-template-skeleton", f"{a} vs {b}: skeleton Jaccard {k:.2f} > {skel_max}"))
    for f in ("title", "meta", "description"):
        seen = {}
        for r in rows:
            if r[f] in seen: out.append(("FAIL", "R9-unique", f"{f} identical for {seen[r[f]]} and {r['PN']}"))
            seen[r[f]] = r["PN"]
    if series_text:
        st = shingles(series_text)
        for r in rows:
            j = len(raw[r["PN"]] & st) / max(1, len(raw[r["PN"]]))
            if j > 0.25: out.append(("WARN", "R8-series-overlap", f"{r['PN']}: {j:.0%} of 5-grams also on series page"))
    return out, worst_raw, worst_sk

def dup_distribution(rows):
    raw = {r["PN"]: shingles(r["description"]) for r in rows}
    sib, non = [], []
    for a, b in itertools.combinations(raw, 2):
        (sib if sibling_key(a) == sibling_key(b) else non).append(jacc(raw[a], raw[b]))
    q = lambda xs, p: sorted(xs)[int(p * (len(xs) - 1))] if xs else float("nan")
    return {"different-die pairs": (len(non), q(non, .5), q(non, .99), max(non or [0])),
            "same-die pairs": (len(sib), q(sib, .5), q(sib, .99), max(sib or [0]))}

def catalogue_audit(path):
    import pandas as pd
    df = pd.read_csv(path, low_memory=False, usecols=["part_number_clean", "family", "lifecycle"])
    out = []
    for fam in OBSOLETE_FAMILIES:
        s = df[df.family == fam]
        bad = s[~s.lifecycle.astype(str).str.contains(r"obsolete|discontinu", case=False, regex=True)]
        if len(bad): out.append(("FAIL", "R14-catalogue-lifecycle", f"{fam}: {len(bad)}/{len(s)} rows have lifecycle '{bad.lifecycle.iloc[0]}' (must be Obsolete)"))
        undec = [p for p in s.part_number_clean if not decode(p)["valid"]]
        if undec: out.append(("INFO", "R0-decode", f"{fam}: {len(undec)} special/undecodable codes (template should not be used): {undec[:5]}..."))
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.path.join(HERE, "stratix_v_part_samples.csv"))
    ap.add_argument("--series", default=os.path.join(HERE, "stratix_v_series_page.md"))
    ap.add_argument("--stress", type=int, default=0)
    ap.add_argument("--catalogue", action="store_true")
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.csv, encoding="utf-8")))
    series = open(a.series, encoding="utf-8").read() if os.path.exists(a.series) else None
    if series and "PAGE COPY START" in series:      # only the published copy is checked
        series = series.split("<!-- PAGE COPY START -->")[1].split("<!-- PAGE COPY END -->")[0]
    nfail = 0
    print(f"== Per-page checks: {len(rows)} pages from {os.path.basename(a.csv)}")
    for r in rows:
        res = check_row(r)
        f = [x for x in res if x[0] == "FAIL"]; nfail += len(f)
        print(f"{'PASS' if not f else 'FAIL'}  {r['PN']:<18} title={len(r['title'])}c meta={len(r['meta'])}c desc={len(r['description'].split())}w")
        for sev, rule, msg in res: print(f"      {sev:<4} {rule}: {msg}")
    d, wr, ws = dup_checks(rows, series)
    print(f"== Duplication: max raw 5-gram Jaccard {wr[0]:.2f} {wr[1]}; max template-skeleton Jaccard {ws[0]:.2f} {ws[1]}")
    for sev, rule, msg in d:
        print(f"      {sev:<4} {rule}: {msg}"); nfail += sev == "FAIL"
    if series:
        sres = [x for x in (re.search(p, series, re.I) for p in FORBIDDEN + COMMERCIAL[:6] + COMMERCIAL[8:]) if x]
        print(f"== Series page forbidden-term scan: {'PASS' if not sres else 'FAIL ' + str([x.group(0) for x in sres])}")
        nfail += len(sres)
    if a.stress:
        import pandas as pd
        from gen_parts import build
        df = pd.read_csv(os.path.join(HERE, "..", "clean", "parts_clean.csv"), low_memory=False, usecols=["part_number_clean", "family"])
        pns = [p for p in df[df.family == "Altera Stratix V"].part_number_clean if decode(p)["valid"]]
        random.seed(7); pns = random.sample(pns, min(a.stress, len(pns)))
        gen = []
        for p in pns:
            b = build(p); gen.append({"PN": p, "title": b["title"], "meta": b["meta"], "description": b["description"]})
        fails = {}
        for r in gen:
            for sev, rule, msg in check_row(r):
                if sev == "FAIL": fails.setdefault(rule, []).append(r["PN"])
        print(f"== Stress test: {len(gen)} random catalogue PNs generated + checked")
        d2, wr2, ws2 = dup_checks(gen)
        dfail = [x for x in d2 if x[0] == "FAIL"]
        import collections
        cnt = collections.Counter(x[1] for x in d2)
        print(f"      duplication findings by rule: {dict(cnt)}")
        for k, (n, med, p99, mx) in dup_distribution(gen).items():
            print(f"      {k}: n={n} median={med:.2f} p99={p99:.2f} max={mx:.2f}")
        for x in dfail[:5]: print(f"        {x[1]}: {x[2]}")
        print(f"      per-page FAIL rules: {({k: len(v) for k, v in fails.items()}) or 'none'}")
        for k, v in fails.items(): print(f"        {k}: e.g. {v[:4]}")
        print(f"      duplication: max raw Jaccard {wr2[0]:.2f} {wr2[1]}; max skeleton {ws2[0]:.2f}; raw-duplicate FAIL pairs: {len(dfail)}")
        nfail += sum(len(v) for v in fails.values()) + len(dfail)
    if a.catalogue:
        print("== Catalogue audit")
        for sev, rule, msg in catalogue_audit(os.path.join(HERE, "..", "clean", "parts_clean.csv")):
            print(f"      {sev:<4} {rule}: {msg}"); nfail += sev == "FAIL"
    print(f"== TOTAL FAIL: {nfail}")
    sys.exit(1 if nfail else 0)

if __name__ == "__main__":
    main()
