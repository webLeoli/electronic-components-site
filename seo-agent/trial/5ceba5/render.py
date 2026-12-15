"""Fill the prose template from the fact set and write the page block.

The template is the only thing a model writes. It contains no figures: every number, part
number and quotation is a placeholder that this script fills from facts.json, and every table
is built here from the same facts. Each sentence carries [[tags]] naming the facts it rests
on; the tags are stripped from the published text and kept in the ledger.

Usage: python3 render.py <dir>     (reads facts.json, manual_facts.json, sources.json,
                                    content.tmpl.md; writes content.md, content.html, ledger.json)
"""
import html
import json
import re
import sys
from pathlib import Path

CODE_RE = re.compile(r"^(5C)(E)([BF])(A\d)([FUM])(\d\d)([CIA])(\d)(N|ES|SC)?$")
TAG_RE = re.compile(r"\s*\[\[([^\]]+)\]\]")
DASH = "—"


def join_and(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def decode(code, f):
    m = CODE_RE.match(code)
    if not m:
        raise SystemExit(f"render: cannot decode {code}")
    family, variant, hardip, member, ptype, pcode, temp, speed, suffix = m.groups()
    kind = {"F": "FBGA", "U": "UBGA", "M": "MBGA"}[ptype]
    pins = f["code.package_codes"]["value"][kind][pcode]
    return {"family": family, "variant": variant, "hardip": hardip, "member": member, "ptype": ptype,
            "pcode": pcode, "pins": pins, "temp": temp, "speed": speed, "suffix": suffix,
            "package": f"{ptype}{pins}", "short": f"{ptype}{pcode}"}


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(" --- " for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def build(folder):
    data = json.loads((folder / "facts.json").read_text(encoding="utf-8"))
    f = data["facts"]
    f.update(json.loads((folder / "manual_facts.json").read_text(encoding="utf-8")))
    src = json.loads((folder / "sources.json").read_text(encoding="utf-8"))
    device, member = src["device"], src["member"]
    v = lambda key: f[key]["value"]

    plan = v("pkg.plan")
    short = {name: f"{name[0]}{entry['body_mm']}" for name, entry in plan.items()}   # U484 -> U19
    order = ["M383", "U484", "F484"]
    assert set(order) == set(plan)

    codes = v("site.codes")
    decoded = {c: decode(c, f) for c in codes}
    example = codes[0]
    ex = decoded[example]
    if ex["member"] != member or ex["hardip"] != src["hardip"]:
        raise SystemExit("render: example code is not this device")

    banks = v("io.banks")
    diff = [b for b, cells in banks.items() if b != "Total" and cells["U484"] != cells["F484"]]
    lvds_total = v("derived.lvds_totals")

    mig = v("fig.migration")
    mig_pkgs = [p for p in order if member in mig.get(p, []) and len(mig[p]) > 2]
    paths = {tuple(mig[p]) for p in mig_pkgs}
    if len(paths) != 1:
        raise SystemExit("render: the migration paths that include this member differ between packages")
    path = list(paths.pop())
    plan_all = v("pkg.plan_all")
    # A device can only sit on a migration path in a package the package plan gives it.
    for pkg, members in mig.items():
        for mc in members:
            if plan_all[mc][pkg.split("_")[0]] == DASH:
                raise SystemExit(f"render: figure reading puts {mc} in {pkg}, but the package plan has no such device")
    siblings = v("site.siblings")
    sibling_links = []
    for mc in path:
        if mc == member:
            continue
        name = f"5CE{src['hardip']}{mc}"
        slug = f"/fpga/{name.lower()}"
        if slug not in siblings:
            raise SystemExit(f"render: {slug} is not linked from the live page")
        sibling_links.append(f"[{name}]({slug})")

    def io_along(pkg):
        groups = {}
        for mc in path:
            groups.setdefault(plan_all[mc][pkg], []).append(mc)
        return f"in {pkg}, " + " and ".join(f"{n} on {join_and(ms)}" for n, ms in groups.items())

    limits = []
    for pkg in mig_pkgs:
        own = int(plan_all[member][pkg])
        fewer = [mc for mc in path if int(plan_all[mc][pkg]) < own]
        if fewer:
            low = max(int(plan_all[mc][pkg]) for mc in fewer)
            limits.append(f"a {device} design in {pkg} that uses more than {low} user I/Os cannot move to "
                          + ", ".join(fewer[:-1]) + (" or " if len(fewer) > 1 else "") + fewer[-1])
    if not limits:
        raise SystemExit("render: no I/O limit to state for this device; the template sentence must be dropped")

    by_member = v("io.banks_path")
    bank_notes = []
    for pkg in mig_pkgs:
        for bank, own in by_member[member][pkg].items():
            if bank == "Total":
                continue
            others = {}
            for mc in path:
                if mc != member and mc in by_member and by_member[mc][pkg][bank] != own:
                    others.setdefault(by_member[mc][pkg][bank], []).append(mc)
            for count, members in others.items():
                bank_notes.append(f"in {pkg}, bank {bank} has {own} I/Os on {member} and {count} on {join_and(members)}")
    if not bank_notes:
        raise SystemExit("render: no bank difference to state for this device; the template sentence must be dropped")

    small = next(p for p in order if p not in mig_pkgs)
    if member not in mig[f"{small}_red"] or plan[small]["gpio"] not in f["mig.red"]["quote"]:
        raise SystemExit("render: the restricted path does not match the handbook note")

    lc = lambda s: s[0].lower() + s[1:]
    flat = lambda s: re.sub(r" \(([^()]+)\)$", r", \1", s)     # "X (Y)" -> "X, Y" when it goes inside brackets
    ctx = {
        "member_desc": v("code.member"), "member": member,
        "process_nm": re.search(r"(\d+)-nm", v("family.process")).group(1),
        "variant_desc_lc": lc(v("family.variant_desc")),
        "hardip_B": v("code.hardip_B"), "hardip_F": v("code.hardip_F"),
        "example_code": example,
        "pkg_U": flat(v("code.pkg_U")), "pkg_M": flat(v("code.pkg_M")),
        "temp_I": flat(v("code.temp_I")), "temp_A": flat(v("code.temp_A")),
        "speed_list": f"{v('code.speed_6')}, " + " and ".join(v("code.speed_grades")[1:]),
        "suffix_ES": lc(v("code.suffix_ES")), "suffix_SC": lc(v("code.suffix_SC")),
        "pc_M": short["M383"], "pc_U": short["U484"], "pc_F": short["F484"],
        "pins_UF": "U484"[1:] if "U484"[1:] == "F484"[1:] else "?",
        "mm_U": plan["U484"]["body_mm"], "mm_F": plan["F484"]["body_mm"],
        "bank_diff": " and ".join(f"bank {b} ({banks[b]['U484']} in U484, {banks[b]['F484']} in F484)" for b in diff),
        "site_pkgs": join_and(sorted({d["short"] for d in decoded.values()})),
        "mig_members": join_and(path), "mig_pkgs": join_and(mig_pkgs),
        "sibling_links": join_and(sibling_links),
        "mig_io": "; ".join(io_along(p) for p in mig_pkgs), "mig_limit": "; ".join(limits), "mig_bank_diff": "; ".join(bank_notes),
        "mig_small_pkg": small, "mig_small_members": join_and(mig[small]), "mig_small_gpio": plan[small]["gpio"],
        "mem_list": join_and([k.replace(" SDRAM", "") for k in v("mem.standards")]) + " SDRAM",
        "config_options": lc(v("family.config_options")),
        "pr_modes": join_and([re.sub(r"^(\w+) (\d+ bits)$", r"\1 (\2)", m) for m in v("cfg.partial_modes")]),
        "checked": src["checked"],
    }

    used = set()   # facts that feed tables

    def use(*keys):
        used.update(keys)

    use("res.le_k", "res.alm", "res.registers", "res.m10k_kb", "res.mlab_kb", "mem.embedded", "res.dsp_blocks",
        "res.mult_18x18", "res.pll", "res.gpio_max", "res.lvds_tx_max", "res.lvds_rx_max", "res.hmc_max", "code.hardip_B")
    resources = table(["Resource", device], [
        ["Logic elements", f"{v('res.le_k')}K"],
        ["Adaptive logic modules (ALMs)", v("res.alm")],
        ["Registers", v("res.registers")],
        ["M10K block memory", f"{v('res.m10k_kb')} Kb"],
        ["MLAB memory", f"{v('res.mlab_kb')} Kb"],
        ["Total embedded memory", f"{v('mem.embedded')['total_kb']} Kb"],
        ["Variable-precision DSP blocks", v("res.dsp_blocks")],
        ["18 x 18 multipliers", v("res.mult_18x18")],
        ["PLLs", v("res.pll")],
        ["User I/O, largest package", v("res.gpio_max")],
        ["LVDS transmitters / receivers, largest package", f"{v('res.lvds_tx_max')} / {v('res.lvds_rx_max')}"],
        ["Hard memory controllers", f"None (B option); the count of {v('res.hmc_max')} given for member code {member} applies to the F option"],
    ])

    use("code.family", "code.variant", "code.hardip_B", "code.member", "code.pkg_F", "code.package_codes",
        "code.temp_C", "code.speed_grades", "code.suffix_N")
    ptype_key = f"code.pkg_{ex['ptype']}"
    decode_table = table(["Part of the code", "Field", "Meaning"], [
        [ex["family"], "Family", v("code.family")],
        [ex["variant"], "Variant", v("code.variant")],
        [ex["hardip"], "Embedded hard IP", v(f"code.hardip_{ex['hardip']}")],
        [ex["member"], "Member code", v("code.member")],
        [ex["ptype"], "Package type", v(ptype_key)],
        [ex["pcode"], "Package code", f"{ex['pins']} pins"],
        [ex["temp"], "Operating temperature", v(f"code.temp_{ex['temp']}")],
        [ex["speed"], "Speed grade", f"{ex['speed']}; the manufacturer lists {ctx['speed_list']}"],
        [ex["suffix"], "Optional suffix", v(f"code.suffix_{ex['suffix']}")],
    ])

    use("pkg.plan", "pkg.names", "io.lvds", "derived.lvds_totals", "io.banks")
    names = v("pkg.names")
    packages = table(["In the part number", "Package", "Size", "User I/O", "LVDS TX", "LVDS RX"], [
        [short[p], f"{names[p]} ({p})", f"{plan[p]['body_mm']} mm", plan[p]["gpio"], lvds_total[p]["tx"], lvds_total[p]["rx"]]
        for p in order])
    bank_rows = [[("Total" if b == "Total" else f"Bank {b}")] + [cells[p] for p in order]
                 for b, cells in banks.items() if any(cells[p] != DASH for p in order)]
    banks_table = table(["I/O bank"] + [f"{p} ({short[p]})" for p in order], bank_rows)
    tables = {"resources": resources, "decode": decode_table, "packages": packages, "banks": banks_table}

    template = (folder / "content.tmpl.md").read_text(encoding="utf-8")
    ledger, out_lines = [], []
    for raw in template.split("\n"):
        m = re.fullmatch(r"\{\{table:(\w+)\}\}", raw.strip())
        if m:
            out_lines.append(tables[m.group(1)])
            continue
        if raw.strip() == "{{sources}}":
            out_lines.append("{{sources}}")
            continue
        tags = [t.strip() for group in TAG_RE.findall(raw) for t in group.split(",")]
        text = TAG_RE.sub("", raw)
        missing = [k for k in re.findall(r"\{\{(\w+)\}\}", text) if k not in ctx]
        if missing:
            raise SystemExit(f"render: unknown placeholder {missing}")
        text = re.sub(r"\{\{(\w+)\}\}", lambda mm: ctx[mm.group(1)], text)
        out_lines.append(text)
        if tags:
            kind = "inference" if tags[0].startswith("inference:") else ("editorial" if tags == ["editorial"] else "fact")
            keys = [t.replace("inference:", "").strip() for t in tags if t != "editorial"]
            unknown = [k for k in keys if k not in f]
            if unknown:
                raise SystemExit(f"render: sentence cites unknown fact {unknown}")
            used.update(keys)
            ledger.append({"sentence": text.strip(), "kind": kind, "facts": keys})

    # Sources: one line per document, listing the tables and figures actually used.
    cited = {}
    for key in sorted(used):
        fact = f[key]
        if fact["source"] in src:
            where = re.search(r"(Table|Figure) [\d-]+", fact["where"])
            if where:
                cited.setdefault(fact["source"], set()).add(where.group(0))
    def where_order(w):
        kind, _, num = w.partition(" ")
        return (kind != "Figure", [int(x) for x in re.findall(r"\d+", num)])
    lines = []
    for doc_id in ("CV-51001", "CV-5V2"):
        d = src[doc_id]
        lines.append(f"- {d['publisher']}, *{d['title']}*, {doc_id}, revision {d['revision']}: "
                     f"{', '.join(sorted(cited[doc_id], key=where_order))}.")
    text = "\n".join(out_lines).replace("{{sources}}", "\n".join(lines))
    # Sentences are one per line in the template; join them back into paragraphs.
    paragraphs = []
    for block in re.split(r"\n\s*\n", text.strip()):
        rows = block.split("\n")
        if rows[0].startswith(("|", "- ", "#")):
            paragraphs.append(block)
        else:
            paragraphs.append(" ".join(r.strip() for r in rows))
    markdown = "\n\n".join(paragraphs) + "\n"
    return markdown, ledger, f, sorted(used), tables


def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)


def to_html(markdown):
    out = []
    for block in markdown.strip().split("\n\n"):
        rows = block.split("\n")
        if rows[0].startswith("### "):
            out.append(f"<h3>{inline(rows[0][4:])}</h3>")
        elif rows[0].startswith("## "):
            out.append(f"<h2>{inline(rows[0][3:])}</h2>")
        elif rows[0].startswith("|"):
            cells = [[c.strip() for c in r.strip("|").split("|")] for r in rows if not re.fullmatch(r"[|\s-]+", r)]
            head = "".join(f"<th scope=\"col\">{inline(c)}</th>" for c in cells[0])
            body = "".join("<tr>" + "".join(
                (f"<th scope=\"row\">{inline(c)}</th>" if i == 0 else f"<td>{inline(c)}</td>") for i, c in enumerate(r)) + "</tr>"
                for r in cells[1:])
            out.append(f"<div class=\"table-scroll\"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>")
        elif rows[0].startswith("- "):
            out.append("<ul>" + "".join(f"<li>{inline(r[2:])}</li>" for r in rows) + "</ul>")
        else:
            out.append(f"<p>{inline(block)}</p>")
    return "\n".join(out) + "\n"


def main(folder):
    folder = Path(folder)
    markdown, ledger, facts, used, _ = build(folder)
    (folder / "content.md").write_text(markdown, encoding="utf-8")
    (folder / "content.html").write_text(to_html(markdown), encoding="utf-8")
    (folder / "ledger.json").write_text(json.dumps(
        {"sentences": ledger, "facts_used": {k: facts[k] for k in used}}, ensure_ascii=False, indent=1), encoding="utf-8")
    words = len(re.findall(r"[A-Za-z0-9']+", re.sub(r"\]\([^)]*\)", "]", markdown)))
    print(f"content.md: {words} words, {len(ledger)} tagged sentences, {len(used)} facts used")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
