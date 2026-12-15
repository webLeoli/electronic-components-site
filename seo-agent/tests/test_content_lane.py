"""Content lane, the fact-table half (flow figure 10): everything a rule decides, on made-up documents.

The second half of the file plants errors (a changed number, a locator one row off, a tampered
snapshot, a broken table) and checks that each one keeps the value out of the fact table.
"""
import copy
import json
import random
import shutil
from pathlib import Path

import pytest
from selectolax.lexbor import LexborHTMLParser

import lanefixtures as fx
from seo_agent.content_lane import checks, facts, locate, values
from seo_agent.content_lane.__main__ import fetch
from seo_agent.content_lane.document import Document
from seo_agent.content_lane.sources import Snapshot, SourceError, check_source, fetch_fluidtopics
from seo_agent.content_lane.tables import parse_tables
from seo_agent.content_lane.text import plain, take_footnotes, text_of

pytestmark = pytest.mark.skipif(shutil.which("pdftotext") is None, reason="pdftotext is not installed")


# ----------------------------------------------------------------------------- helpers

def build(tmp_path, ov=None, hb=None, proposal=None, family=None, entries=None, confirmations=(), devices=None, domains=None):
    """Snapshot both documents and build the fact table. `entries` may change the registry records."""
    root = tmp_path / "sources"
    registry = {}
    for doc_id, portal in (("OV", ov or fx.overview()), ("HB", hb or fx.handbook())):
        registry[doc_id], _ = fx.take(root, portal, doc_id)
    for doc_id, change in (entries or {}).items():
        registry[doc_id].update(change)
    family = family or fx.FAMILY
    docs, problems = facts.open_sources(family, domains or {"Acme": ["docs.acme.example"]}, registry, root)
    return facts.build(family, proposal or fx.PROPOSAL, docs, problems, devices or fx.DEVICES, confirmations)


def value(table, key, device=None):
    hits = [f for f in table["facts"] if f["key"] == key and f["device"] == device]
    return hits[0]["value"] if hits else None


def refusal(table, key, device=None):
    return next((r["reason"] for r in table["refused"] if r["key"] == key and r["device"] == device), None)


def one_table(html):
    (table,) = parse_tables(html)
    return table


# ----------------------------------------------------------------------------- reading text

def test_text_inline_joins_blocks_separate_marks_dropped():
    node = LexborHTMLParser(fx.PROSE).body
    notes = take_footnotes(node)
    text = text_of(node)
    assert notes == ["2"]
    assert "The Alpha X family is built on a 40-nm process." in text      # no gap left by the (R) mark inside the span
    assert "I2C standard." in text                                         # superscript joins, footnote mark is gone
    assert "Low static power 1.1 V core voltage" in text                   # list items are separate blocks


def test_text_stray_spaces_around_punctuation():
    assert plain("PCI Express ( PCIe ) , Gen2") == "PCI Express (PCIe), Gen2"
    assert plain("Arm® -based  HPS") == "Arm-based HPS"
    assert plain("Cyclone® V") == "Cyclone V"


def test_real_superscripts_are_kept():
    node = LexborHTMLParser("<p>10<sup>6</sup> cycles<sup>(3)</sup> and <sup><a href='#n'>4</a></sup></p>").body
    assert take_footnotes(node) == ["(3)", "4"]
    assert text_of(node) == "106 cycles and"


# ----------------------------------------------------------------------------- tables

def test_table_header_paths_and_spans():
    t = one_table(fx.resources_table(fx.NUMBERS))
    assert not t.problems and (len(t.body), t.width) == (7, 4)
    assert [t.header_path(c) for c in range(4)] == [("Resource",), ("Resource",), ("Member Code", "M1"), ("Member Code", "M2")]
    assert t.columns_under(("Member Code",)) == [2, 3]
    assert [c.text for c in t.cells_in(3, [0, 1])] == ["Memory (Kb)", "BLK"]
    assert [c.text for c in t.cells_in(4, [0, 1])] == ["Memory (Kb)", "LUT"]        # the row span reaches the next row
    assert [c.text for c in t.cells_in(0, [0, 1])] == ["Logic Elements (K)"]          # one cell over two columns
    assert t.title == "Maximum Resource Counts for Alpha X Devices" and t.number == "Table 1."


def test_table_footnote_mark_in_header_is_a_note_not_text():
    t = one_table(fx.plan_table(fx.NUMBERS, 26, sizes=False, note=True))
    assert t.header_path(1) == ("P100", "GPIO")
    assert t.head[0][1].notes == ("1",) and t.head[0][1].raw == "P1001"


@pytest.mark.parametrize("body, problem", [
    ("<tr><td>a</td><td>b</td></tr><tr><td>c</td></tr>", "empty slot"),
    ("<tr><td rowspan='3'>a</td><td>b</td></tr><tr><td>c</td></tr>", "past the last row"),
    ("<tr><td rowspan='2'>a</td><td>b</td></tr><tr><td colspan='2'>c</td></tr>", "empty slot"),
])
def test_table_that_does_not_fill_a_rectangle_is_unusable(body, problem):
    t = one_table(f"<table><caption>T</caption><thead><tr><th>x</th><th>y</th></tr></thead><tbody>{body}</tbody></table>")
    assert any(problem in p for p in t.problems)


def test_table_without_header_section_is_unusable_and_nested_table_is_not_a_table():
    html = ("<table><caption>Outer</caption><thead><tr><th>h</th></tr></thead><tbody><tr><td>"
            "<table><tbody><tr><td>inner</td></tr></tbody></table></td></tr></tbody></table>"
            "<table><caption>Bare</caption><tbody><tr><td>1</td></tr></tbody></table>")
    outer, bare = parse_tables(html)
    assert not outer.problems and outer.body[0][0].text == "inner"
    assert bare.problems == ["no header section"]


TWO_PARTS = """<table><caption><span class="enumeration">Table 9. </span>Package Plan for Alpha Q Devices</caption>
<thead><tr><th rowspan="2">Member Code</th><th colspan="2">P100</th><th colspan="2">P200</th></tr>
<tr><th>GPIO</th><th>XCVR</th><th>GPIO</th><th>XCVR</th></tr></thead>
<tbody><tr><td>Q1</td><td>80</td><td>2</td><td>120</td><td>4</td></tr><tr><td>Q2</td><td>—</td><td>—</td><td>200</td><td>4</td></tr></tbody>
<thead><tr><th rowspan="2">Member Code</th><th colspan="2">P300</th></tr><tr><th>GPIO</th><th>XCVR</th></tr></thead>
<tbody><tr><td>Q1</td><td>—</td><td>—</td></tr><tr><td>Q2</td><td>310</td><td>6</td></tr></tbody></table>"""


def test_table_printed_in_parts_is_read_part_by_part(tmp_path):
    """Two header sections in one table: the rows under the second header belong to the second header."""
    first, second = parse_tables(TWO_PARTS)
    assert (first.part, second.part, first.index, second.index) == (0, 1, 0, 0) and not first.problems + second.problems
    assert second.header_paths() == [("Member Code",), ("P300", "GPIO"), ("P300", "XCVR")] and len(first.body) == 2
    entry, _ = fx.take(tmp_path, fx.overview(topics={"Q": TWO_PARTS}), "OV")
    docs = {"OV": Document("OV", Snapshot(tmp_path / "OV" / "1001"))}
    read = lambda column: locate.resolve({"doc": "OV", "table": "Package Plan for Alpha Q Devices", "row": {"Member Code": "Q2"},
                                          "column": column, "type": "int?"}, docs)
    assert (read("P300 / GPIO").value, read("P200 / GPIO").value, read("P100 / GPIO").absent) == (310, 200, True)
    with pytest.raises(locate.LocatorError, match="0 parts"):
        read("P400 / GPIO")
    # each part lines up with the PDF under the one caption, in its own place
    pdf = ["Table 9.   Package Plan for Alpha Q Devices", " Member Code   P100        P200", "  Q1   80  2  120  4", "  Q2   —  —  200  4",
           " Member Code   P300", "  Q1   —  —", "  Q2   310  6"]
    assert checks.align_with_pdf(first, pdf) == ([2, 3], "") and checks.align_with_pdf(second, pdf) == ([5, 6], "")


def _random_partition(rng, rows, cols):
    """Cut a rows x cols grid into rectangles. Returns {(r, c): rectangle id} and the rectangles."""
    owner, rects = {}, []
    for r in range(rows):
        for c in range(cols):
            if (r, c) in owner:
                continue
            w = 1
            while c + w < cols and (r, c + w) not in owner and rng.random() < 0.3:
                w += 1
            h = 1
            while r + h < rows and all((r + h, c + k) not in owner for k in range(w)) and rng.random() < 0.3:
                h += 1
            rects.append((r, c, h, w))
            for dr in range(h):
                for dc in range(w):
                    owner[(r + dr, c + dc)] = len(rects) - 1
    return owner, rects


def test_grid_equals_the_layout_it_was_generated_from():
    """Random tables with row and column spans: the parsed grid must put every cell where the generator did."""
    rng = random.Random(20261215)
    for _ in range(300):
        rows, cols = rng.randint(1, 7), rng.randint(1, 7)
        owner, rects = _random_partition(rng, rows, cols)
        trs = []
        for r in range(rows):
            tds = "".join(f'<td rowspan="{h}" colspan="{w}">cell{i}</td>' for i, (rr, c, h, w) in enumerate(rects) if rr == r)
            trs.append(f"<tr>{tds}</tr>")
        head = "<thead><tr>" + "".join(f"<th>h{c}</th>" for c in range(cols)) + "</tr></thead>"
        t = one_table(f"<table><caption>R</caption>{head}<tbody>{''.join(trs)}</tbody></table>")
        assert not t.problems
        for (r, c), i in owner.items():
            assert t.body[r][c].text == f"cell{i}"


# ----------------------------------------------------------------------------- values

@pytest.mark.parametrize("text, kind, expected", [
    ("29,080", "int", (29080, False)), ("7", "int", (7, False)), ("1338", "int", (1338, False)),
    ("—", "int?", (None, True)), ("N/A", "text?", (None, True)), ("1.35", "number", (1.35, False)),
    ("Yes", "text", ("Yes", False)), ("≤ 24", "text?", ("≤ 24", False)),
])
def test_values_read(text, kind, expected):
    assert values.parse(text, kind) == expected


@pytest.mark.parametrize("text, kind", [
    ("29,08", "int"), ("1,2345", "int"), ("12 MHz", "int"), ("—", "int"), ("", "text"), ("1.5", "int"), ("abc", "number"),
    ("-5", "int"), ("5", "date"),
])
def test_values_refused(text, kind):
    with pytest.raises(values.ValueError_):
        values.parse(text, kind)


# ----------------------------------------------------------------------------- locators

@pytest.fixture
def docs(tmp_path):
    root = tmp_path / "sources"
    out = {}
    for doc_id, portal in (("OV", fx.overview()), ("HB", fx.handbook())):
        entry, _ = fx.take(root, portal, doc_id)
        out[doc_id] = Document(doc_id, Snapshot(root / doc_id / entry["publication_id"]))
    return out


RES = {"doc": "OV", "table": "Maximum Resource Counts for Alpha X Devices"}


def test_cell_locator_reads_one_cell_and_keeps_the_row(docs):
    hit = locate.resolve({**RES, "row": {"Resource": ["Memory (Kb)", "LUT"]}, "column": "Member Code / {member}", "unit": "Kb"},
                         docs, {"member": "M2"})
    assert (hit.value, hit.absent) == (200, False)
    assert hit.source["row"] == "Memory (Kb) | LUT | 100 | 200" and hit.source["column"] == "Member Code / M2"
    assert hit.source["where"] == "Table 1. Maximum Resource Counts for Alpha X Devices"


@pytest.mark.parametrize("locator, why", [
    ({**RES, "row": {"Resource": ["Flip-flops"]}, "column": "Member Code / M1"}, "0 rows"),
    ({**RES, "row": {"Resource": ["Memory (Kb)"]}, "column": "Member Code / M1"}, "0 rows"),          # needs both label cells
    ({**RES, "row": {"Resource": ["ALM"]}, "column": "Member Code"}, "2 cells"),                      # a group of columns
    ({**RES, "row": {"Resource": ["ALM"]}, "column": "Member Code / M9"}, "0 cells"),
    ({**RES, "row": {"Resource": ["ALM"]}, "column": "Resource"}, "label columns"),
    ({**RES, "row": {"Resource": ["ALM"]}, "column": "Member Code / M1", "unit": "MHz"}, "unit 'MHz' is not printed"),
    ({**RES, "row": {"Resource": ["ALM"]}, "column": "Member Code / M1", "type": "text?", "table": "No Such Table"}, "0 tables"),
    ({**RES, "row": {}, "column": "Member Code / M1"}, "needs a row condition"),
    ({**RES, "row": {"Resource": ["ALM"]}, "column": "Member Code / {member}"}, "no value for {member}"),
    ({"doc": "ZZ", "table": "x", "row": {"a": "b"}, "column": "c"}, "not a source of this family"),
    ({"doc": "OV", "table": "Embedded Memory in Alpha Devices", "row": {"Member Code": "M1"}, "column": "BLK / Block"}, "2 rows"),
    ({"doc": "OV", "table": "Package Plan for Alpha X Devices", "row": {"Member Code": "M2"}, "column": "P100 (10 mm) / GPIO"},
     "not offered"),
    ({"doc": "OV", "kind": "poem", "text": "x"}, "unknown locator kind"),
])
def test_cell_locator_refused(docs, locator, why):
    with pytest.raises(locate.LocatorError, match=why.replace("(", r"\(").replace(")", r"\)").replace("{", r"\{").replace("}", r"\}")):
        locate.resolve(locator, docs, {})


def test_quote_must_be_whole_sentences_of_the_named_topic(docs):
    q = lambda text, topic="Features": locate.resolve({"kind": "quote", "doc": "OV", "topic": topic, "text": text}, docs)
    assert q("The Alpha X family is built on a 40-nm process.").value == "The Alpha X family is built on a 40-nm process."
    assert q("Verify pin compatibility with the vendor tool before you order.").source["topic"] == "Features"
    assert q("1.1 V core voltage").value == "1.1 V core voltage"                    # a whole list item
    for bad in ("The Alpha X family is built on a 40-nm",                           # cut before the end
                "family is built on a 40-nm process.",                              # cut at the start
                "The Alpha X family is built on a 28-nm process.",                  # a changed word
                "You can migrate a design between densities in the same package.",  # the condition dropped
                "Low static power 1.1 V core voltage",                              # two blocks glued together
                "40-nm process."):                                                  # too short to be a statement
        with pytest.raises(locate.LocatorError):
            q(bad)
    with pytest.raises(locate.LocatorError):
        q("The Alpha X family is built on a 40-nm process.", topic="Package Plan")  # right words, wrong place


def test_figure_labels_must_stand_together_exactly_once(docs):
    fig = {"kind": "figure_text", "doc": "OV", "figure": "Sample Ordering Code for Alpha X Devices"}
    assert locate.resolve({**fig, "lead": ["M2", ":"], "text": ["20K logic elements"]}, docs).value == "20K logic elements"
    assert locate.resolve({**fig, "lead": ["B", ":"], "text": ["No hard", "controller"]}, docs).value == "No hard controller"
    temp = {**fig, "lead": ["C", ":"], "text": ["Commercial (T", "J", "= 0° C to 85° C)"]}
    assert locate.resolve({**temp, "as": "Commercial (TJ = 0° C to 85° C)"}, docs).value == "Commercial (TJ = 0° C to 85° C)"
    for bad in ({**fig, "lead": ["M2", ":"], "text": ["10K logic elements"]},        # the neighbour's label
                {**fig, "text": [":"]},                                              # appears many times
                {**fig, "lead": ["F", ":"], "text": ["No hard", "controller"]},      # label of another code
                {**temp, "as": "Commercial (TJ = 0° C to 95° C)"},                   # `as` may only close gaps
                {**fig, "figure": "No Such Figure", "text": ["M1"]}):
        with pytest.raises(locate.LocatorError):
            locate.resolve(bad, docs)


# ----------------------------------------------------------------------------- arithmetic between facts

def test_relations_and_derived_values():
    look = {"a.x": 10, "a.y": 4, "b": 40}.get
    assert checks.holds("b == a.x * a.y", look) == (True, None)
    assert checks.holds("b <= a.x + a.y", look) == (False, None)
    assert checks.holds("b == max(a.x, a.y) * 4", look) == (True, None)
    assert checks.holds("b == a.x * missing.key", look) == (None, "missing.key")
    assert checks.value_of("a.x + a.y - 1", look) == (13, None)
    assert checks.relation_keys("b == max(a.x, a.y) + 2") == ["a.x", "a.y", "b"]


@pytest.mark.parametrize("expr", [
    "__import__('os').system('true') == 0", "a.x.bit_length() == 4", "a.x / 2 == 5", "a.x ** 2 == 100", "a.x == 10.0",
    "a.x == 10 == b", "a.x < 11", "len(a) == 1", "max() == 1", "'10' == a.x", "a.x", "a.x == [10][0]", "a.x if b else 1 == 1",
    "(lambda: 1)() == 1", "max(a.x, key=b) == 1",
])
def test_relation_language_allows_nothing_else(expr):
    with pytest.raises(checks.RelationError):
        checks.holds(expr, {"a.x": 10, "b": 40}.get)


# ----------------------------------------------------------------------------- the PDF as second rendition

def test_table_lines_up_with_the_pdf_whatever_the_numbering():
    t = one_table(fx.banks_table(fx.NUMBERS))
    found, problem = checks.align_with_pdf(t, fx.handbook_pdf(fx.NUMBERS))
    assert problem == "" and found == [11, 13, 14]                 # the caption there is numbered "5-9:", not "7."


def test_pdf_alignment_notices_a_wrong_or_misplaced_row():
    t = one_table(fx.banks_table(fx.NUMBERS))
    changed = fx.handbook_pdf(fx.numbers(bank_2={"M1/P200": "71"}))
    assert "row 2" in checks.align_with_pdf(t, changed)[1]
    lines = fx.handbook_pdf(fx.NUMBERS)
    lines[11], lines[13] = lines[13], lines[11]                    # rows in another order than the grid has them
    assert "is not printed in order" in checks.align_with_pdf(t, lines)[1]
    assert "no caption" in checks.align_with_pdf(t, fx.overview_pdf(fx.NUMBERS))[1]


# ----------------------------------------------------------------------------- snapshots and the registry

def test_snapshot_is_stable_and_notices_a_changed_document(tmp_path):
    a, _ = fx.take(tmp_path / "a", fx.overview(), "OV")
    b, _ = fx.take(tmp_path / "b", fx.overview(), "OV")
    c, _ = fx.take(tmp_path / "c", fx.overview(fx.numbers(alm={"M1": "3,801"})), "OV")
    d, _ = fx.take(tmp_path / "d", fx.overview(svg=fx.SVG.replace("10K", "11K")), "OV")
    assert a["digest"] == b["digest"] and len({a["digest"], c["digest"], d["digest"]}) == 3
    snap = Snapshot(tmp_path / "a" / "OV" / "1001")
    assert snap.verify() == [] and snap.pdf_path() is not None
    assert snap.manifest["revision"] == "2026.01.01" and len(snap.manifest["figures"]) == 1


def test_fetch_asks_only_the_registered_portal_and_refuses_a_fake_pdf(tmp_path):
    portal = fx.overview()
    fetch_fluidtopics(fx.BASE, "MAP-OV", tmp_path / "x", get=portal.get)
    assert all(url.startswith(fx.BASE + "/api/khub/maps/MAP-OV") for url in portal.asked)
    portal.pages[portal.api + "/attachments/a1/content"] = b"<html>sign in</html>"
    with pytest.raises(SourceError, match="not a PDF"):
        fetch_fluidtopics(fx.BASE, "MAP-OV", tmp_path / "y", get=portal.get)


def test_fetch_command_keeps_a_changed_document_beside_the_old_one(tmp_path):
    entry, _ = fx.take(tmp_path, fx.overview(), "OV")
    assert fetch(entry, tmp_path, get=fx.overview().get)[0] == "unchanged"
    state, where = fetch(entry, tmp_path, get=fx.overview(fx.numbers(alm={"M1": "3,801"})).get)
    assert state == "differs" and where != tmp_path / "OV" / "1001"
    assert Snapshot(tmp_path / "OV" / "1001").digest == entry["digest"]            # the registered snapshot is untouched


@pytest.mark.parametrize("change, domains, reason", [
    ({}, {"Acme": ["docs.acme.example"]}, None),
    ({"status": "proposed"}, {"Acme": ["docs.acme.example"]}, "a person has not registered"),
    ({}, {"Acme": ["acme.example"]}, "not a registered official domain"),
    ({}, {"Other": ["docs.acme.example"]}, "not a registered official domain"),
    ({"url": "https://mirror.example.org/acme/overview"}, {"Acme": ["docs.acme.example", "mirror.example.org"]},
     "not taken from the registered address"),
    ({"digest": "0" * 64}, {"Acme": ["docs.acme.example"]}, "digest differs"),
    ({"revision": "2027.01.01"}, {"Acme": ["docs.acme.example"]}, "revision"),
    ({"revision": ""}, {"Acme": ["docs.acme.example"]}, "no revision"),
])
def test_source_rules(tmp_path, change, domains, reason):
    entry, _ = fx.take(tmp_path, fx.overview(), "OV")
    snap = Snapshot(tmp_path / "OV" / "1001")
    ok, reasons = check_source({**entry, **change}, domains, snap, "Alpha X", lambda s: Document("OV", s).text)
    assert ok is (reason is None)
    assert reason is None or any(reason in r for r in reasons)


def test_source_must_mention_the_family(tmp_path):
    entry, _ = fx.take(tmp_path, fx.overview(), "OV")
    snap = Snapshot(tmp_path / "OV" / "1001")
    ok, reasons = check_source(entry, {"Acme": ["docs.acme.example"]}, snap, "Gamma Z", lambda s: Document("OV", s).text)
    assert not ok and reasons == ["the document never mentions 'Gamma Z'"]


# ----------------------------------------------------------------------------- the fact table

def test_fact_table_of_the_clean_documents(tmp_path):
    t = build(tmp_path)
    assert t["sources_accepted"] and t["refused"] == [] and t["devices_not_decoded"] == ["AXQ9"]
    assert sorted(t["devices"]) == ["axbm1", "axbm2", "axfm1", "axfm2"]            # the Beta device is not this family
    assert all(r["holds"] for r in t["relations"])
    # device-level by member code
    assert (value(t, "res.alm", "axbm1"), value(t, "res.alm", "axfm2")) == (3800, 7600)
    assert value(t, "res.blk_kb", "axbm2") == 2000
    # `only`: the controller count is taken for option F devices, and waits for a person
    assert value(t, "res.ctl", "axbm2") is None and value(t, "res.ctl", "axfm2") == 2
    ctl = next(f for f in t["facts"] if f["key"] == "res.ctl" and f["device"] == "axfm2")
    assert ctl["needs_confirmation"] == ["assumption: option B has no hard controller"] and not facts.usable(ctl)
    # `each`, "not offered", and `when`
    assert value(t, "pkg.P200.gpio", "axbm2") == 200
    m2_p100 = next(f for f in t["facts"] if f["key"] == "pkg.P100.gpio" and f["device"] == "axbm2")
    assert m2_p100["absent"] and m2_p100["value"] is None
    assert value(t, "io.P100.bank_1", "axbm1") == 30 and value(t, "io.P100.bank_1", "axbm2") is None
    assert t["not_applicable"] == 10          # the controller count for option B, and P100 rows for the member not offered in P100
    # derived, with the sources of its parts
    total = next(f for f in t["facts"] if f["key"] == "io.P200.sum" and f["device"] == "axbm2")
    assert total["value"] == 200 and total["derived_from"] == "io.P200.bank_1 + io.P200.bank_2"
    assert [s["row"] for s in total["sources"]] == ["I/O Bank | 1 | 30 | 50 | 90", "I/O Bank | 2 | 50 | 70 | 110"]   # both rows it adds up
    # family-level facts have no device and no placeholder
    assert value(t, "family.core") == "1.1 V core voltage"
    family_level = {f["key"] for f in t["facts"] if f["level"] == "family"}
    assert family_level == {"family.process", "family.core", "code.option_B"}
    # two places, and the PDF line kept as evidence
    plan = next(f for f in t["facts"] if f["key"] == "pkg.P100.gpio" and f["device"] == "axbm1")
    assert plan["double_sourced"] and [s["doc"] for s in plan["sources"]] == ["OV", "HB"]
    assert plan["sources"][0]["pdf_line"] == "M1 80 120" and plan["sources"][1]["notes"] == []
    # a figure label waits for a person
    label = next(f for f in t["facts"] if f["key"] == "code.option_B")
    assert label["needs_confirmation"] == ["read from a figure"] and label["confirmed_by"] is None
    # every number is covered by a relation or by a second place
    for f in t["facts"]:
        if f["type"].startswith("int") and not f["absent"] and f["key"] not in ("res.le_k", "res.ctl"):
            assert f["relations"] or f["double_sourced"], f["key"]


def test_stored_form_reads_back_the_same(tmp_path):
    t = build(tmp_path)
    assert facts.unpack(json.loads(facts.dumps(t))) == t
    packed = facts.pack(t)
    assert len(packed["places"]) < len(t["facts"]) and packed["keys"]["res.alm"]["level"] == "device"


def test_level_follows_the_locator_not_the_key(tmp_path):
    proposal = {"locators": [{"key": "x.fixed", "doc": "OV", "table": "Maximum Resource Counts for Alpha X Devices",
                              "row": {"Resource": ["ALM"]}, "column": "Member Code / M1"}]}
    t = build(tmp_path, proposal=proposal)
    (fact,) = t["facts"]
    assert (fact["level"], fact["device"], fact["value"]) == ("family", None, 3800)


def test_confirmation_is_tied_to_value_and_revision(tmp_path):
    t = build(tmp_path)
    digest = next(d["digest"] for d in t["documents"] if d["id"] == "OV")
    good = {"key": "code.option_B", "value": "No hard controller", "digests": {"OV": digest}, "by": "A. Engineer", "on": "2026-12-20"}
    runs = iter(range(100))
    confirmed = lambda c: next(f for f in build(tmp_path / str(next(runs)), confirmations=[c])["facts"] if f["key"] == "code.option_B")
    assert confirmed(good)["confirmed_by"] == {"by": "A. Engineer", "on": "2026-12-20"} and facts.usable(confirmed(good))
    for bad in ({**good, "value": "Hard controller"}, {**good, "digests": {"OV": "f" * 64}}, {**good, "digests": {}},
                {**good, "by": ""}, {**good, "key": "code.option_F"}, {**good, "device": "axbm1"}):
        assert confirmed(bad)["confirmed_by"] is None


# ----------------------------------------------------------------------------- planted errors

def test_planted_two_places_disagree(tmp_path):
    """The handbook prints another I/O count for M1 in P100 than the overview."""
    t = build(tmp_path, hb=fx.handbook(fx.numbers(p100={"M1": "81"})))
    assert "two places disagree" in refusal(t, "pkg.P100.gpio", "axbm1")
    assert value(t, "pkg.P100.gpio", "axbm1") is None
    assert value(t, "io.P100.bank_1", "axbm1") is None             # and nothing is read on the strength of it


def test_planted_html_differs_from_pdf(tmp_path):
    """One rendition was altered: the page says 7,601 ALMs where the PDF of the same publication says 7,600."""
    n = fx.numbers(alm={"M2": "7,604"}, reg={"M2": "30,416"})      # consistent with each other, so no relation notices
    t = build(tmp_path, ov=fx.overview(n, pdf=fx.overview_pdf(fx.NUMBERS)))
    assert "not confirmed by the PDF rendition" in refusal(t, "res.alm", "axbm2")
    assert value(t, "res.alm", "axbm1") is None                    # the whole table is distrusted, not one row
    assert value(t, "pkg.P200.gpio", "axbm2") == 200               # other tables are untouched


def test_planted_locator_one_row_off(tmp_path):
    """The proposer points at the row below (Register instead of ALM). Both print numbers; the relation notices."""
    proposal = copy.deepcopy(fx.PROPOSAL)
    proposal["locators"][1]["row"] = {"Resource": ["Register"]}
    t = build(tmp_path, proposal=proposal)
    assert "res.registers == res.alm * 4 does not hold" in refusal(t, "res.alm", "axbm1")
    assert value(t, "res.alm", "axbm1") is None and value(t, "res.registers", "axbm1") is None


def test_planted_locator_one_column_off(tmp_path):
    """The proposer reads the neighbouring member's column for a value printed in two places."""
    proposal = copy.deepcopy(fx.PROPOSAL)
    proposal["locators"][3]["column"] = "Member Code / M2"
    t = build(tmp_path, proposal=proposal)
    assert "two places disagree" in refusal(t, "res.blk_kb", "axbm1")


def test_planted_wrong_number_in_one_document_fails_its_relation(tmp_path):
    """The source itself is inconsistent (a bank count that no longer adds up to the package total)."""
    t = build(tmp_path, hb=fx.handbook(fx.numbers(bank_1={"M2/P200": "95"})))
    assert "does not hold for axbm2" in refusal(t, "io.P200.sum", "axbm2")
    assert value(t, "pkg.P200.gpio", "axbm2") is None and value(t, "io.P200.bank_1", "axbm2") is None
    assert value(t, "pkg.P200.gpio", "axbm1") == 120               # the other member's figures still stand
    failed = [r for r in t["relations"] if r["holds"] is False]
    assert {r["device"] for r in failed} == {"axbm2", "axfm2"}
    # the member's maximum was read from another table and stands, but the check that leaned on the removed figure is void
    gpio = next(f for f in t["facts"] if f["key"] == "res.gpio" and f["device"] == "axbm2")
    assert gpio["value"] == 200 and gpio["relations"] == []
    assert {"relation": "res.gpio == max(pkg.ANY.gpio)", "device": "axbm2", "holds": None,
            "note": "names a fact that was taken out"} in t["relations"]


def test_planted_tampered_snapshot_is_never_read(tmp_path):
    root = tmp_path / "sources"
    registry = {}
    for doc_id, portal in (("OV", fx.overview()), ("HB", fx.handbook())):
        registry[doc_id], _ = fx.take(root, portal, doc_id)
    topic = next((root / "OV" / "1001" / "topics").glob("c1.html"))
    topic.write_text(topic.read_text().replace("3,800", "3,900"))
    docs, problems = facts.open_sources(fx.FAMILY, {"Acme": ["docs.acme.example"]}, registry, root)
    assert "OV" not in docs and any("checksum" in why for why in problems["OV"])
    t = facts.build(fx.FAMILY, fx.PROPOSAL, docs, problems, fx.DEVICES)
    assert not t["sources_accepted"]
    assert all(src["doc"] == "HB" for f in t["facts"] for src in f["sources"])
    assert "not a source of this family" in refusal(t, "res.alm", "axbm1")


def test_planted_unregistered_source_gives_a_draft(tmp_path):
    t = build(tmp_path, entries={"HB": {"status": "proposed"}})
    assert not t["sources_accepted"] and "a person has not registered" in t["source_problems"]["HB"][0]
    assert value(t, "res.alm", "axbm1") == 3800                    # readable for review, flagged as not publishable
    assert "SOURCES NOT ACCEPTED" in facts.summary(t)


def test_planted_broken_table_is_not_read(tmp_path):
    broken = fx.resources_table(fx.NUMBERS).replace('<td colspan="2">ALM</td>', "<td>ALM</td>")     # a cell went missing
    t = build(tmp_path, ov=fx.overview(topics={"Maximum Resources": broken}))
    assert "cannot be read safely" in refusal(t, "res.alm", "axbm1")
    assert value(t, "res.gpio", "axbm1") is None                   # nothing is read from that table


def test_planted_key_defined_twice(tmp_path):
    proposal = copy.deepcopy(fx.PROPOSAL)
    proposal["locators"].append({**proposal["locators"][1], "row": {"Resource": ["GPIO"]}})
    t = build(tmp_path, proposal=proposal)
    assert refusal(t, "res.alm", "axbm1") == "the key is already defined for this device"
    assert value(t, "res.alm", "axbm1") == 3800                    # the first reading stands


# ----------------------------------------------------------------------------- do the checks have teeth?

def test_fault_parser_that_forgets_row_spans_is_caught(tmp_path, monkeypatch):
    """If the grid builder lost its row-span handling, values would be read from shifted cells.
    The checks that follow have to notice without being told."""
    from seo_agent.content_lane import tables
    real = tables._cell

    def no_rowspan(node):
        cell = real(node)
        cell.rowspan = 1
        return cell

    monkeypatch.setattr(tables, "_cell", no_rowspan)
    t = build(tmp_path)
    assert value(t, "res.blk_kb", "axbm1") is None and value(t, "io.P100.bank_1", "axbm1") is None
    assert not any(f["key"].startswith(("res.", "io.", "mem.")) for f in t["facts"])


def test_fault_value_reader_that_drops_thousands_is_caught(tmp_path, monkeypatch):
    real = values.parse
    monkeypatch.setattr(values, "parse", lambda text, kind: real(text.split(",")[0], kind))        # "3,800" read as 3
    t = build(tmp_path)
    assert value(t, "res.alm", "axbm1") is None and value(t, "res.blk_kb", "axbm1") is None


# ----------------------------------------------------------------------------- the first real family

REAL = Path(__file__).parent.parent / "content" / "families" / "altera-cyclone-v-e"
ON_DISK = all((Path(__file__).parent.parent / "data" / "sources" / d).exists() for d in ("CV-51001/666729", "CV-5V2/666995"))


@pytest.mark.skipif(not ON_DISK, reason="no snapshots of official documents on disk (see README: content lane)")
def test_cyclone_v_e_fact_table_from_the_official_documents():
    root = Path(__file__).parent.parent
    t = facts.build_family(REAL, root / "content" / "registry" / "sources.yaml",
                           root.parent / "src" / "data" / "fpga-base-devices.js", root / "data" / "sources")
    assert len(t["devices"]) == 10 and t["devices_not_decoded"] == []
    assert not any("checksum" in why or "digest" in why or "revision" in why for whys in t["source_problems"].values() for why in whys)
    # the one disagreement between the two official documents, and nothing else, is refused
    failed = {(r["relation"], r["device"]) for r in t["relations"] if r["holds"] is False}
    assert failed == {("res.lvds_rx == max(lvds.ANY.rx)", d) for d in ("5ceba2", "5cefa2", "5ceba4", "5cefa4")}
    assert all("res.lvds_rx == max(lvds.ANY.rx) does not hold" in r["reason"] for r in t["refused"])
    # the same values as the trial, which read other renditions of the documents (a 2015 and a 2022 PDF)
    trial = json.loads((root / "trial" / "5ceba5" / "facts.json").read_text(encoding="utf-8"))["facts"]
    num = lambda text: int(str(text).replace(",", ""))
    for old, new in (("res.le_k", "res.le_k"), ("res.alm", "res.alm"), ("res.registers", "res.registers"), ("res.m10k_kb", "res.m10k_kb"),
                     ("res.mlab_kb", "res.mlab_kb"), ("res.dsp_blocks", "res.dsp"), ("res.mult_18x18", "res.mult18"), ("res.pll", "res.pll"),
                     ("res.gpio_max", "res.gpio"), ("res.lvds_tx_max", "res.lvds_tx"), ("res.lvds_rx_max", "res.lvds_rx")):
        assert value(t, new, "5ceba5") == num(trial[old]["value"]), new
    for package, count in trial["pkg.plan_hb"]["value"].items():
        assert value(t, f"pkg.{package}.gpio", "5ceba5") == num(count)
    # option B devices get no hard memory controller figures; option F devices get them, pending a person
    assert value(t, "res.hmc", "5ceba5") is None and value(t, "res.hmc", "5cefa5") == 2
    assert not facts.usable(next(f for f in t["facts"] if f["key"] == "res.hmc" and f["device"] == "5cefa5"))
