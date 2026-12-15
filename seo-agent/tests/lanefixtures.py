"""A small made-up manufacturer, family and pair of documents for the content lane tests.

The documents are served by a fake portal with the same addresses as the real one, so the snapshot
is taken by the real fetcher. Every number can be overridden to plant an error.
"""
import json

from seo_agent.content_lane.sources import fetch_fluidtopics

BASE = "https://docs.acme.example"
DEVICES = [
    {"slug": "axbm1", "basePart": "AXBM1", "vendor": "Acme", "family": "Alpha X"},
    {"slug": "axfm1", "basePart": "AXFM1", "vendor": "Acme", "family": "Alpha X"},
    {"slug": "axbm2", "basePart": "AXBM2", "vendor": "Acme", "family": "Alpha X"},
    {"slug": "axfm2", "basePart": "AXFM2", "vendor": "Acme", "family": "Alpha X"},
    {"slug": "axq9", "basePart": "AXQ9", "vendor": "Acme", "family": "Alpha X"},        # does not fit the pattern
    {"slug": "beta1", "basePart": "BETA1", "vendor": "Acme", "family": "Beta"},         # another family
]
FAMILY = {"key": "acme-alpha-x", "page_type": "fpga_device", "vendor": "Acme", "family": "Alpha X",
          "documents": ["OV", "HB"], "base_part": r"^AX(?P<option>[BF])(?P<member>M[12])$",
          "derived": {"group": {"from": "member", "map": {"M1": "M1 and M2", "M2": "M1 and M2"}}}}

# member -> resource figures, as printed
NUMBERS = {
    "le": {"M1": "10", "M2": "20"}, "alm": {"M1": "3,800", "M2": "7,600"}, "reg": {"M1": "15,200", "M2": "30,400"},
    "blk_kb": {"M1": "1,000", "M2": "2,000"}, "lut_kb": {"M1": "100", "M2": "200"}, "gpio": {"M1": "120", "M2": "200"},
    "ctl": {"M1": "1", "M2": "2"}, "blk": {"M1": "100", "M2": "200"}, "total_kb": {"M1": "1,100", "M2": "2,200"},
    "p100": {"M1": "80", "M2": "—"}, "p200": {"M1": "120", "M2": "200"},
    "bank_1": {"M1/P100": "30", "M1/P200": "50", "M2/P200": "90"},
    "bank_2": {"M1/P100": "50", "M1/P200": "70", "M2/P200": "110"},
}


def numbers(**changes):
    """NUMBERS with some cells changed: numbers(alm={"M2": "7,601"})."""
    out = {k: dict(v) for k, v in NUMBERS.items()}
    for key, cells in changes.items():
        out[key].update(cells)
    return out


def resources_table(n):
    row = lambda label, key: f'<tr><td colspan="2">{label}</td><td>{n[key]["M1"]}</td><td>{n[key]["M2"]}</td></tr>'
    return f"""
<table><caption><span class="enumeration">Table 1. </span>Maximum Resource Counts for Alpha X Devices</caption>
<thead><tr><th colspan="2" rowspan="2">Resource</th><th colspan="2">Member Code</th></tr>
<tr><th>M1</th><th>M2</th></tr></thead>
<tbody>
{row("Logic Elements (K)", "le")}
{row("ALM", "alm")}
{row("Register", "reg")}
<tr><td rowspan="2">Memory (Kb)</td><td>BLK</td><td>{n["blk_kb"]["M1"]}</td><td>{n["blk_kb"]["M2"]}</td></tr>
<tr><td>LUT</td><td>{n["lut_kb"]["M1"]}</td><td>{n["lut_kb"]["M2"]}</td></tr>
{row("GPIO", "gpio")}
{row("Hard Controller", "ctl")}
</tbody></table>"""


def memory_table(n):
    return f"""
<table><caption><span class="enumeration">Table 2. </span>Embedded Memory in Alpha Devices</caption>
<thead><tr><th rowspan="2">Variant</th><th rowspan="2">Member Code</th><th colspan="2">BLK</th><th rowspan="2">Total RAM Bit (Kb)</th></tr>
<tr><th>Block</th><th>RAM Bit (Kb)</th></tr></thead>
<tbody>
<tr><td rowspan="2"><span class="keyword">Alpha</span> X</td><td>M1</td><td>{n["blk"]["M1"]}</td><td>{n["blk_kb"]["M1"]}</td><td>{n["total_kb"]["M1"]}</td></tr>
<tr><td>M2</td><td>{n["blk"]["M2"]}</td><td>{n["blk_kb"]["M2"]}</td><td>{n["total_kb"]["M2"]}</td></tr>
<tr><td>Alpha Y</td><td>M1</td><td>55</td><td>550</td><td>600</td></tr>
</tbody></table>"""


def plan_table(n, number, sizes=True, note=False):
    mark = '<span name="fnsrc_1" class="ft-internal-link" data-section="fntarg_1"><sup>1</sup></span>' if note else ""
    head = lambda p, mm: f'<th>{p}{" (" + mm + ")" if sizes else ""}{mark if p == "P100" else ""}</th>'
    return f"""
<table><caption><span class="enumeration">Table {number}. </span>Package Plan for Alpha X Devices</caption>
<thead><tr><th rowspan="2">Member Code</th>{head("P100", "10 mm")}{head("P200", "14 mm")}</tr>
<tr><th>GPIO</th><th>GPIO</th></tr></thead>
<tbody>
<tr><td>M1</td><td>{n["p100"]["M1"]}</td><td>{n["p200"]["M1"]}</td></tr>
<tr><td>M2</td><td>{n["p100"]["M2"]}</td><td>{n["p200"]["M2"]}</td></tr>
</tbody></table>"""


def banks_table(n):
    cells = lambda key: "".join(f"<td>{n[key][c]}</td>" for c in ("M1/P100", "M1/P200", "M2/P200"))
    total = lambda c: str(int(n["bank_1"][c]) + int(n["bank_2"][c]))
    return f"""
<table><caption><span class="enumeration">Table 7. </span>I/O Banks for Alpha X M1 and M2 Devices</caption>
<thead><tr><th colspan="2">Member Code</th><th colspan="2">M1</th><th>M2</th></tr>
<tr><th colspan="2">Package</th><th>P100</th><th>P200</th><th>P200</th></tr></thead>
<tbody>
<tr><td rowspan="2">I/O Bank</td><td>1</td>{cells("bank_1")}</tr>
<tr><td>2</td>{cells("bank_2")}</tr>
<tr><td colspan="2">Total</td><td>{total("M1/P100")}</td><td>{total("M1/P200")}</td><td>{total("M2/P200")}</td></tr>
</tbody></table>"""


PROSE = """
<div class="body"><p class="p">The <span class="keyword">
   Alpha<sup>®</sup>
   </span> X family is built on a 40-nm process. You can migrate a design between densities in the same
   package if the devices have the same power pins. Bus speed follows the I<sup>2</sup>C standard<span name="fnsrc_2"
   class="ft-internal-link" data-section="fntarg_2"><sup>2</sup></span>.</p>
<ul class="ul"><li class="li">Low static power</li><li class="li">1.1 V core voltage</li></ul>
<div class="note"><span class="notetitle">Note: </span>Verify pin compatibility with the vendor tool before you order.</div></div>"""

FIGURE = f"""
<div class="fig fignone"><span class="figcap"><span class="enumeration">Figure 1. </span>Sample Ordering Code for
Alpha X Devices</span><br><embed src="{BASE}/api/khub/maps/MAP-OV/resources/RID1/content?filename=code.svg"></div>"""

SVG = """<svg xmlns="http://www.w3.org/2000/svg"><g>
<text x="1" y="1">Member Code</text><text>M1</text><text>:</text><text>10K logic elements</text>
<text>M2</text><text>:</text><text>20K logic elements</text>
<text>B</text><text>:</text><text>No hard</text><text>controller</text>
<text>F</text><text>:</text><text>Hard controller</text>
<text>C</text><text>:</text><text>Commercial (T</text><text>J</text><text>= 0° C to 85° C)</text>
<text>AX</text><text>F</text><text>M2</text><text>P200</text><text>C</text></g></svg>"""


def overview_pdf(n):
    r = lambda label, key: f"   {label:<34}{n[key]['M1']:>10}{n[key]['M2']:>12}"
    return [
        "Acme Alpha Device Overview", "", "Table 1.     Maximum Resource Counts for Alpha X Devices",
        "            Resource                          Member Code", "                                         M1          M2",
        r("Logic Elements (K)", "le"), "", r("ALM", "alm"), "", r("Register", "reg"),
        f"   Memory (Kb)        BLK             {n['blk_kb']['M1']:>10}{n['blk_kb']['M2']:>12}",
        f"                      LUT             {n['lut_kb']['M1']:>10}{n['lut_kb']['M2']:>12}",
        r("GPIO", "gpio"), r("Hard Controller", "ctl"), "", "Alpha Device Overview     Send Feedback", "7", "",
        "Table 2.     Embedded Memory in Alpha Devices",
        "     Variant     Member Code      BLK                    Total RAM Bit (Kb)",
        "                               Block   RAM Bit (Kb)",
        f"                    M1      {n['blk']['M1']:>8}{n['blk_kb']['M1']:>12}{n['total_kb']['M1']:>14}",
        f"     Alpha X        M2      {n['blk']['M2']:>8}{n['blk_kb']['M2']:>12}{n['total_kb']['M2']:>14}",
        "     Alpha Y        M1            55         550           600", "",
        "Table 3.     Package Plan for Alpha X Devices", "    Member Code     P100 (10 mm)     P200 (14 mm)",
        "                        GPIO             GPIO",
        f"        M1         {n['p100']['M1']:>8}{n['p200']['M1']:>16}", f"        M2         {n['p100']['M2']:>8}{n['p200']['M2']:>16}",
    ]


def handbook_pdf(n):
    total = lambda c: str(int(n["bank_1"][c]) + int(n["bank_2"][c]))
    line = lambda label, key: f"   {label:<18}" + "".join(f"{n[key][c]:>10}" for c in ("M1/P100", "M1/P200", "M2/P200"))
    return [
        "Acme Alpha Device Handbook", "", "Table 5-1: Package Plan for Alpha X Devices", "    Member Code       P100(1)        P200",
        "                        GPIO             GPIO",
        f"        M1         {n['p100']['M1']:>8}{n['p200']['M1']:>16}", f"        M2         {n['p100']['M2']:>8}{n['p200']['M2']:>16}", "",
        "Table 5-9: I/O Banks for Alpha X M1 and M2 Devices", "   Member Code               M1              M2",
        "   Package                P100      P200      P200", line("          1", "bank_1"), "   I/O Bank", line("          2", "bank_2"),
        f"   {'Total':<18}" + "".join(f"{total(c):>10}" for c in ("M1/P100", "M1/P200", "M2/P200")),
    ]


def make_pdf(lines):
    """A real one-font PDF that prints the given lines, so the PDF text is read by the real tool."""
    pages = [lines[i:i + 60] for i in range(0, max(len(lines), 1), 60)]
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None,
               "<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"]
    kids = []
    for page in pages:
        text = ["BT /F1 8 Tf 30 800 Td 10 TL"]
        for line in page:
            safe = line.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
            text.append(f"({safe}) Tj T*")
        stream = "\n".join(text + ["ET"]).encode("cp1252")
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 700 842] /Contents {len(objects)} 0 R "
                       f"/Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + (obj if isinstance(obj, bytes) else obj.encode("cp1252")) + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


class Portal:
    """Answers the portal's addresses for one document."""

    def __init__(self, map_id, title, revision, publication, topics, pdf_lines=None, figures=None):
        self.api = f"{BASE}/api/khub/maps/{map_id}"
        self.pages = {
            self.api: json.dumps({"title": title, "readerUrl": f"/r/docs/{publication}/current/x", "originId": publication,
                                  "metadata": [{"key": "pubdate", "values": [revision]},
                                               {"key": "publication_content_id", "values": [publication]}]}).encode(),
            self.api + "/toc": json.dumps([{"title": title, "contentId": "c0", "tocId": "t0", "children": [
                {"title": name, "contentId": f"c{i}", "tocId": f"t{i}", "children": []}
                for i, name in enumerate(topics, 1)]}]).encode(),
            self.api + "/topics/c0/content": f"<div><p>{title}</p></div>".encode(),
            self.api + "/attachments": json.dumps(
                [{"id": "a1", "file": "doc.pdf", "mimeType": "application/pdf"}] if pdf_lines else []).encode(),
        }
        for i, body in enumerate(topics.values(), 1):
            self.pages[f"{self.api}/topics/c{i}/content"] = body.encode()
        for rid, (name, svg) in (figures or {}).items():
            self.pages[f"{self.api}/resources/{rid}/content?filename={name}"] = svg.encode()
        if pdf_lines:
            self.pages[self.api + "/attachments/a1/content"] = make_pdf(pdf_lines)
        self.asked = []

    def get(self, url):
        self.asked.append(url)
        return self.pages[url]


def overview(n=None, **kw):
    n = n or NUMBERS
    topics = {"Maximum Resources": resources_table(n), "Embedded Memory": memory_table(n),
              "Package Plan": plan_table(n, 3), "Features": PROSE, "Available Options": FIGURE}
    topics.update(kw.pop("topics", {}))
    return Portal("MAP-OV", "Acme Alpha X Device Overview", "2026.01.01", "1001", topics,
                  kw.pop("pdf", None) or overview_pdf(n), {"RID1": ("code.svg", kw.pop("svg", SVG))})


def handbook(n=None, **kw):
    n = n or NUMBERS
    topics = {"5.1. I/O Resources Per Package": plan_table(n, 26, sizes=False, note=True), "5.6. I/O Banks": banks_table(n)}
    topics.update(kw.pop("topics", {}))
    return Portal("MAP-HB", "Acme Alpha X Device Handbook", "2025.06.30", "2002", topics, kw.pop("pdf", None) or handbook_pdf(n))


PROPOSAL = {
    "author": "test",
    "locators": [
        {"key": "res.le_k", "doc": "OV", "table": "Maximum Resource Counts for Alpha X Devices", "unit": "K",
         "row": {"Resource": ["Logic Elements (K)"]}, "column": "Member Code / {member}"},
        {"key": "res.alm", "doc": "OV", "table": "Maximum Resource Counts for Alpha X Devices",
         "row": {"Resource": ["ALM"]}, "column": "Member Code / {member}"},
        {"key": "res.registers", "doc": "OV", "table": "Maximum Resource Counts for Alpha X Devices",
         "row": {"Resource": ["Register"]}, "column": "Member Code / {member}"},
        {"key": "res.blk_kb", "doc": "OV", "table": "Maximum Resource Counts for Alpha X Devices", "unit": "Kb",
         "row": {"Resource": ["Memory (Kb)", "BLK"]}, "column": "Member Code / {member}",
         "also": [{"doc": "OV", "table": "Embedded Memory in Alpha Devices",
                   "row": {"Variant": "Alpha X", "Member Code": "{member}"}, "column": "BLK / RAM Bit (Kb)"}]},
        {"key": "res.gpio", "doc": "OV", "table": "Maximum Resource Counts for Alpha X Devices",
         "row": {"Resource": ["GPIO"]}, "column": "Member Code / {member}"},
        {"key": "res.ctl", "doc": "OV", "table": "Maximum Resource Counts for Alpha X Devices",
         "row": {"Resource": ["Hard Controller"]}, "column": "Member Code / {member}", "only": {"option": "F"},
         "assumption": "option B has no hard controller"},
        {"key": "mem.blocks", "doc": "OV", "table": "Embedded Memory in Alpha Devices",
         "row": {"Variant": "Alpha X", "Member Code": "{member}"}, "column": "BLK / Block"},
        {"key": "pkg.{pkg}.gpio", "type": "int?", "each": {"pkg,size": [["P100", "10 mm"], ["P200", "14 mm"]]},
         "doc": "OV", "table": "Package Plan for Alpha X Devices", "row": {"Member Code": "{member}"}, "column": "{pkg} ({size}) / GPIO",
         "also": [{"doc": "HB", "table": "Package Plan for Alpha X Devices", "row": {"Member Code": "{member}"}, "column": "{pkg} / GPIO"}]},
        {"key": "io.{pkg}.bank_{b}", "each": {"pkg": ["P100", "P200"], "b": ["1", "2"]}, "when": "pkg.{pkg}.gpio",
         "doc": "HB", "table": "I/O Banks for Alpha X {group} Devices",
         "row": {"Member Code / Package": ["I/O Bank", "{b}"]}, "column": "{member} / {pkg}"},
        {"key": "family.process", "kind": "quote", "doc": "OV", "topic": "Features",
         "text": "The Alpha X family is built on a 40-nm process."},
        {"key": "family.core", "kind": "quote", "doc": "OV", "topic": "Features", "text": "1.1 V core voltage"},
        {"key": "code.option_B", "kind": "figure_text", "doc": "OV", "figure": "Sample Ordering Code for Alpha X Devices",
         "lead": ["B", ":"], "text": ["No hard", "controller"]},
    ],
    "derive": [
        {"key": "io.{pkg}.sum", "each": {"pkg": ["P100", "P200"]}, "when": "pkg.{pkg}.gpio",
         "expr": "io.{pkg}.bank_1 + io.{pkg}.bank_2"},
    ],
    "relations": [
        "res.registers == res.alm * 4",
        "res.blk_kb == mem.blocks * 10",
        "res.gpio == max(pkg.ANY.gpio)",
        {"expr": "io.{pkg}.sum == pkg.{pkg}.gpio", "each": {"pkg": ["P100", "P200"]}, "when": "pkg.{pkg}.gpio"},
    ],
}


def take(tmp_path, portal, doc_id):
    """Snapshot a fake portal's document the way the command does. Returns (registry entry, manifest)."""
    manifest = fetch_fluidtopics(BASE, portal.api.rsplit("/", 1)[1], tmp_path / f".in-{doc_id}", get=portal.get)
    target = tmp_path / doc_id / str(manifest["publication_id"])
    target.parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / f".in-{doc_id}").rename(target)
    entry = {"id": doc_id, "vendor": "Acme", "title": manifest["title"], "url": f"{BASE}/r/docs/{manifest['publication_id']}/current/x",
             "portal": "fluidtopics", "map_id": manifest["map_id"], "revision": manifest["revision"],
             "publication_id": str(manifest["publication_id"]), "digest": manifest["digest"], "status": "registered"}
    return entry, manifest


# ----------------------------------------------------------------------------- sentence templates for the made-up family

TEMPLATE = {
    "family": "acme-alpha-x", "author": "test",
    "blocks": [
        {"id": "resources", "heading": "{device} resources", "family_heading": "The Alpha X family", "items": [
            {"p": [
                {"basis": "facts", "text": "The {device} has {res.le_k} logic elements, {res.alm} ALMs and {res.registers} registers."},
                {"basis": "editorial", "text": "Read the row of the package you intend to buy."}]},
            {"table": {"caption": "Resources of the {device}", "columns": ["Resource", "{device}"], "rows": [
                {"cells": ["Logic elements", "{res.le_k}"]},
                {"cells": ["Block memory", "{res.blk_kb}"]},
                {"cells": ["Hard controllers", "{res.ctl}"]}]}},
            {"p": [
                {"basis": "facts", "text": "The manufacturer says: {family.process} ({family.process:doc})"},
                {"basis": "facts", "text": "Its summary lists {family.core}."}]},
            {"table": {"across": "devices", "caption": "Every device of the family",
                       "columns": ["Device", "ALMs", "Block memory (Kb)"],
                       "rows": [{"cells": ["{device}", "{res.alm}", "{res.blk_kb:n}"]}]}}]},
        {"id": "packages", "heading": "{device} packages", "family_heading": "Packages", "items": [
            {"table": {"caption": "User I/O of the {device} by package", "columns": ["Package", "User I/O"], "rows": [
                {"cells": ["{pkg}", "{pkg.{pkg}.gpio}"], "each": {"pkg": ["P100", "P200"]}}]}},
            {"table": {"caption": "I/O banks of the {device}; a dash is a package it is not offered in",
                       "columns": ["Package", "User I/O", "First bank"], "rows": [
                {"cells": ["{pkg}", "{pkg.{pkg}.gpio:d}", "{io.P200.bank_1}"], "each": {"pkg": ["P100", "P200"]}, "only": {"member": "M2"}}]}},
            {"p": [{"basis": "facts", "text": "In its largest package the {device} gives {res.gpio} user I/O pins."}]}]},
        {"id": "migration", "heading": "Migrating from the {device}", "family_heading": "", "items": [
            {"all": True, "p": [
                {"basis": "facts", "text": "In the P200 package the {device} has {io.P200.bank_1} pins in its first bank."},
                {"basis": "inference", "id": "bank-check", "from": ["io.P200.bank_1"],
                 "text": "Migrating to another density has to be checked bank by bank."}]}]},
        {"id": "ordering", "heading": "", "family_heading": "Reading an ordering code", "items": [
            {"table": {"caption": "Positions of the code", "columns": ["Code", "Meaning"],
                       "rows": [{"cells": ["B", "{code.option_B}"]}]}}]},
    ],
}
