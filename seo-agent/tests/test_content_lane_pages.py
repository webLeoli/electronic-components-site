"""Content lane, flow figure 11, the steps done by rule: template validation, rendering, the ledger,
product validation and the rollout dry-run. Run on the made-up family of lanefixtures, then on the
committed Cyclone V E fact table."""
import copy
import json
import shutil
from pathlib import Path

import pytest

import lanefixtures as fx
from test_content_lane import build
from seo_agent.content_lane import __main__ as cli
from seo_agent.content_lane import facts, product, templates

pytestmark = pytest.mark.skipif(shutil.which("pdftotext") is None, reason="pdftotext is not installed")

ROOT = Path(__file__).resolve().parents[1]


# ----------------------------------------------------------------------------- helpers

@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build(tmp_path_factory.mktemp("pages"))


@pytest.fixture
def table(built):
    return copy.deepcopy(built)


def sentence(text, basis="facts", **more):
    return {"basis": basis, "text": text, **more}


GOOD = sentence("The {device} has {res.alm} ALMs.")
FAMILY_GOOD = sentence("Its summary lists {family.core}.")


def one(*items, heading="{device} facts", family_heading="The family"):
    """A template of one block."""
    return {"blocks": [{"id": "b", "heading": heading, "family_heading": family_heading, "items": list(items)}]}


def para(*sentences, **more):
    return {"p": list(sentences), **more}


def rows(*cells, columns=("Label", "Value"), caption="", **more):
    return {"table": {"caption": caption, "columns": list(columns), "rows": [c if isinstance(c, dict) else {"cells": list(c)} for c in cells],
                      **more}}


def found(template, table):
    return [str(p) for p in templates.validate(template, table)]


def confirm_all(table):
    """A copy of the table in which a person has confirmed everything that waits."""
    out = copy.deepcopy(table)
    for fact in out["facts"]:
        if fact["needs_confirmation"]:
            fact["confirmed_by"] = {"by": "A. Engineer", "on": "2026-12-20"}
    return out


def inference_ok(table, template=None, inference="bank-check", **change):
    """The record of a person confirming an inference of the template, as confirmations.yaml holds it."""
    for block in (template or fx.TEMPLATE)["blocks"]:
        for item in block["items"]:
            for s in item.get("p", []):
                if s.get("id") == inference:
                    record = {"inference": inference, "text": templates.text_sha(s["text"]), "by": "A. Engineer", "on": "2026-12-20",
                              "digests": {d["id"]: d["digest"] for d in table["documents"]}}
                    record.update(change)
                    return record
    raise AssertionError(inference)


def entries(rendered, page, part=""):
    return [e for e in rendered["ledger"] if e["page"] == page and part in e["where"]]


def edit(rendered, page, old, new):
    """Change a text on a page and in the ledger alike, as a faulty renderer would."""
    out = copy.deepcopy(rendered)
    hits = 0
    for e in out["ledger"]:
        if e["page"] == page and old in e["text"]:
            e["text"] = e["text"].replace(old, new)
            hits += 1
    target = out["family"] if page == "family" else out["devices"][page]
    for block in target["blocks"]:
        for item in block["items"]:
            if "p" in item:
                item["p"] = [s.replace(old, new) for s in item["p"]]
            else:
                t = item["table"]
                t["caption"] = t["caption"].replace(old, new)
                t["columns"] = [c.replace(old, new) for c in t["columns"]]
                t["rows"] = [[c.replace(old, new) for c in row] for row in t["rows"]]
    assert hits, f"{old!r} is not on {page}"
    return out


def codes(problems):
    return sorted({p.split()[0] for p in problems})


# ----------------------------------------------------------------------------- the template rules

def test_the_fixture_template_is_accepted(table):
    assert found(fx.TEMPLATE, table) == []


RULES = [
    # structure
    ("T0", {"blocks": [{"id": "b", "heading": "x", "family_heading": "", "items": [para(GOOD)]},
                       {"id": "b", "heading": "y", "family_heading": "", "items": [para(GOOD)]}]}, "id of its own"),
    ("T0", one({"list": ["a"]}), "neither a paragraph nor a table"),
    ("T0", one(rows(["{device}", "{res.alm}"], across="packages")), "across 'devices'"),
    # headings
    ("T1", one(para(GOOD), heading="{device} has {res.alm} ALMs"), "holds no fact"),
    ("T1", one(para(GOOD), heading="Top 10 facts about the {device}"), "holds no fact"),
    ("T1", one(para(GOOD), heading="The “fast” {device}"), "holds no fact"),
    ("T1", one(para(FAMILY_GOOD), family_heading="The {device} family"), "no device to name"),
    ("T1", one(para(GOOD), heading=""), "cannot be empty"),
    # basis
    ("T2", one(para(sentence("The {device} has {res.alm} ALMs.", basis="opinion"))), "basis must be"),
    ("T2", one(para(GOOD, sentence("The {device} is small."))), "shows none"),
    ("T2", one(para(GOOD, sentence("It has {res.registers} registers.", basis="editorial"))), "editorial sentence shows no fact"),
    ("T2", one(para(GOOD, sentence("So it is small.", basis="inference"))), "names the facts it follows from"),
    ("T2", one(para(GOOD, sentence("So it is small.", basis="inference", **{"from": ["res.alm"]}))), "has an id"),
    ("T2", one(para(GOOD, sentence("So {res.alm} is small.", basis="inference", id="i", **{"from": ["res.alm"]}))), "shows no value itself"),
    # unknown things
    ("T3", one(para(sentence("The {device} has {res.gates} gates."))), "no device has a fact res.gates"),
    ("T3", one(para(GOOD, sentence("So it is small.", basis="inference", id="i", **{"from": ["res.gates"]}))), "res.gates"),
    ("T3", one(para(sentence("The {colour} {device} has {res.alm} ALMs."))), "{colour}"),
    ("T3", one(para(sentence("The {device} has {res.alm:x} ALMs."))), "unknown style"),
    # nothing typed by hand that looks like a value
    ("T4", one(para(sentence("The {device} has {res.alm} ALMs and 15,200 registers."))), "'15,200' is typed by hand"),
    ("T4", one(para(sentence("The AXBM1 has {res.alm} ALMs."))), "'AXBM1' is typed by hand"),
    ("T4", one(para(sentence("The {device} is “fast” with {res.alm} ALMs."))), "quotation marks are typed"),
    ("T4", one(para(sentence('The {device} is "fast" with {res.alm} ALMs.'))), "quotation marks are typed"),
    ("T4", one(para(sentence("The {device} has two banks and {res.alm} ALMs."))), "written out by hand"),
    ("T4", one(rows({"cells": ["{pkg}", "{res.alm}"], "each": {"pkg": ["P100", "P200"]}})), "'P100' from `each`"),
    ("T4", one(para(sentence("The handbook gives the {device} {res.alm} ALMs."))), "names a document by hand"),
    ("T4", one(rows(["ALMs", "{res.alm}"], caption="The 7 resources of the {device}")), "'7' is typed by hand"),
    # sensitive subjects
    ("T5", one(para(GOOD, sentence("It is a compatible choice for most boards.", basis="editorial"))), "cannot be editorial"),
    ("T5", one(para(GOOD, sentence("It is readily available.", basis="editorial"))), "cannot be editorial"),
    ("T5", one(para(GOOD), heading="{device} substitutes"), "promises something about 'substi'"),
    ("T5", one(para(FAMILY_GOOD), family_heading="Migration paths"), "promises something about 'migrat'"),
    # wording that is never used
    ("T6", one(para(sentence("The {device} is a drop-in part with {res.alm} ALMs."))), "'drop-in'"),
    ("T6", one(para(GOOD), heading="{device}, guaranteed"), "'guaranteed'"),
    # placement
    ("T7", one(para(GOOD, FAMILY_GOOD)), "device-level and family-level facts at once"),
    ("T7", one(para(sentence("Read the row of your package.", basis="editorial"))), "rests on no fact at all"),
    ("T7", one(para(GOOD), para(sentence("So check each bank.", basis="inference", id="i", **{"from": ["res.alm"]}))), "at least one sentence"),
    ("T7", one(para(sentence("The {device} uses {family.core}."))), "family-level facts only"),
    ("T7", one(rows(["ALMs", "{res.alm}"], across="devices")), "names its device"),
    ("T7", one(rows(["{device}", "{res.alm}"], across="devices", caption="Resources of the {device}")), "family page has none"),
    # styles
    ("T8", one(para(sentence("The {device} has {res.blk_kb:n} of memory."))), "without its unit"),
    ("T8", one(rows(["Memory", "{res.blk_kb:n}"])), "without its unit"),
    ("T8", one(para(sentence("The {device} has {pkg.P100.gpio:d} pins."))), "belongs in a table"),
    ("T8", one(para(sentence("See {family.core:doc} for the family."), FAMILY_GOOD)), "without showing that fact"),
    # wording that cannot be right for every device
    ("T9", one(para(sentence("A {device} has {res.alm} ALMs."))), "article before {device}"),
    ("T9", one(para(GOOD), heading="Reading an {device} code"), "article before {device}"),
]


@pytest.mark.parametrize("code, template, message", RULES, ids=[f"{c}-{i}" for i, (c, _, _) in enumerate(RULES)])
def test_a_template_that_breaks_a_rule_is_refused(table, code, template, message):
    problems = found(template, table)
    assert any(p.startswith(code + " ") and message in p for p in problems), problems


ALLOWED = [
    one(para(GOOD, sentence("Read the row of the package you intend to buy.", basis="editorial"))),
    one(rows(["Memory (Kb)", "{res.blk_kb:n}"])),                                   # the unit is printed in the row label
    one(rows(["Memory", "{res.blk_kb:n}"], columns=("Resource", "Kb"))),            # ... or in the header
    one(rows({"cells": ["{pkg}", "{pkg.{pkg}.gpio:d}"], "each": {"pkg": ["P100", "P200"]}})),
    one(para(sentence("The manufacturer says: {family.process} ({family.process:doc})"))),
    one(para(sentence("Its summary lists {family.core:q}."))),
    one(para(sentence("In the P200 package the {device} has {io.P200.bank_1} pins in its first bank."))),   # P200 is printed beside the fact
    one(para(GOOD, sentence("Migrating to another density has to be checked bank by bank.", basis="inference", id="i",
                            **{"from": ["res.alm"]})), heading="Migrating from the {device}"),
    one(para(sentence("On migration the manufacturer says: {family.process}")), family_heading="The process"),
    one(rows(["{device}", "{res.alm}"], ["All devices", "{family.core}"], across="devices")),
]


@pytest.mark.parametrize("template", ALLOWED, ids=range(len(ALLOWED)))
def test_what_the_rules_allow(table, template):
    assert found(template, table) == []


def test_a_fact_kept_out_by_a_check_is_no_template_error(table):
    """The template may name a fact the table read and then refused; nothing is printed for it."""
    table["facts"] = [f for f in table["facts"] if f["key"] != "res.registers"]
    table["refused"].append({"key": "res.registers", "device": "axbm1", "reason": "a relation does not hold"})
    assert found(fx.TEMPLATE, table) == []
    rendered = templates.render(fx.TEMPLATE, table)
    assert not any("registers" in e["text"] for e in rendered["ledger"])
    assert product.check(rendered, table) == []


# ----------------------------------------------------------------------------- rendering

def test_every_page_gets_its_own_values(table):
    rendered = templates.render(fx.TEMPLATE, table)
    want = {"axbm1": ("AXBM1", "10K", "3,800", "15,200"), "axfm1": ("AXFM1", "10K", "3,800", "15,200"),
            "axbm2": ("AXBM2", "20K", "7,600", "30,400"), "axfm2": ("AXFM2", "20K", "7,600", "30,400")}
    for slug, (name, le, alm, reg) in want.items():
        page = rendered["devices"][slug]
        assert page["blocks"][0]["heading"] == f"{name} resources"
        assert page["blocks"][0]["items"][0]["p"] == [f"The {name} has {le} logic elements, {alm} ALMs and {reg} registers.",
                                                      "Read the row of the package you intend to buy."]
        first = entries(rendered, slug, "resources/p1/s1")[0]
        assert [(f["key"], f["device"]) for f in first["facts"]] == [("res.le_k", slug), ("res.alm", slug), ("res.registers", slug)]
        assert first["about"] == slug and first["docs"] == ["OV"] and not first["waiting"]


def test_a_row_is_left_out_when_the_document_says_not_offered_unless_a_dash_is_asked_for(table):
    rendered = templates.render(fx.TEMPLATE, table)
    plain_table, with_dash = [item["table"] for item in rendered["devices"]["axbm2"]["blocks"][1]["items"][:2]]
    assert plain_table["rows"] == [["P200", "200"]]                                  # the M2 devices are not offered in P100
    assert with_dash["rows"] == [["P100", "—", "90"], ["P200", "200", "90"]]
    assert [item["table"]["rows"] for item in rendered["devices"]["axbm1"]["blocks"][1]["items"][:-1]] == [[["P100", "80"], ["P200", "120"]]]
    assert rendered["devices"]["axbm1"]["blocks"][1]["items"][-1] == {"p": ["In its largest package the AXBM1 gives 120 user I/O pins."]}


def test_only_limits_a_row_to_the_devices_it_names(table):
    rendered = templates.render(fx.TEMPLATE, table)
    assert len(rendered["devices"]["axfm2"]["blocks"][1]["items"]) == 3 and len(rendered["devices"]["axfm1"]["blocks"][1]["items"]) == 2


def test_what_waits_for_a_person_is_not_published(table):
    """The controller count rests on an assumption, the ordering code on a figure: neither is confirmed."""
    published = templates.render(fx.TEMPLATE, table)
    assert not any("Hard controllers" in e["text"] for e in published["ledger"])
    assert [b["id"] for b in published["family"]["blocks"]] == ["resources"]
    draft = templates.render(fx.TEMPLATE, table, publish=False)
    row = [e for e in entries(draft, "axfm2") if "Hard controllers" in e["text"]]
    assert len(row) == 1 and row[0]["waiting"] and row[0]["text"].endswith("2")
    assert not any("Hard controllers" in e["text"] for e in entries(draft, "axbm2"))   # option B has no such fact at all
    assert [b["id"] for b in draft["family"]["blocks"]] == ["resources", "ordering"]
    assert all(e["waiting"] for e in entries(draft, "family", "ordering/") if e["kind"] == "row")


def test_a_confirmed_fact_is_published(tmp_path, built):
    digests = {d["id"]: d["digest"] for d in built["documents"]}
    ok = [{"key": "res.ctl", "device": "axfm2", "value": 2, "by": "A. Engineer", "on": "2026-12-20", "digests": digests}]
    table = build(tmp_path, confirmations=ok)
    rendered = templates.render(fx.TEMPLATE, table)
    assert any(e["text"].endswith("Hard controllers \x1f 2") for e in entries(rendered, "axfm2"))
    assert not any("Hard controllers" in e["text"] for e in entries(rendered, "axfm1"))          # confirmed for one device only
    assert product.check(rendered, table) == []


def test_an_inference_is_printed_only_once_a_person_confirmed_this_wording_against_these_documents(table):
    blocks = lambda r: [b["id"] for b in r["devices"]["axbm1"]["blocks"]]
    assert blocks(templates.render(fx.TEMPLATE, table)) == ["resources", "packages"]
    good = inference_ok(table)
    rendered = templates.render(fx.TEMPLATE, table, [good])
    assert blocks(rendered) == ["resources", "packages", "migration"]
    assert rendered["devices"]["axbm1"]["blocks"][2]["items"] == [{"p": [
        "In the P200 package the AXBM1 has 50 pins in its first bank.", "Migrating to another density has to be checked bank by bank."]}]
    assert product.check(rendered, table, confirmed_inferences=[good]) == []
    for bad in (inference_ok(table, by=""), inference_ok(table, text="0" * 16), {**good, "inference": "other"},
                inference_ok(table, digests={**good["digests"], "HB": "0" * 64})):
        assert blocks(templates.render(fx.TEMPLATE, table, [bad])) == ["resources", "packages"]
    reworded = copy.deepcopy(fx.TEMPLATE)
    reworded["blocks"][2]["items"][0]["p"][1]["text"] = "Migrating to another density always works."
    assert blocks(templates.render(reworded, table, [good])) == ["resources", "packages"]      # the confirmation was for other words


def test_a_paragraph_marked_all_is_printed_whole_or_not_at_all(table):
    loose = copy.deepcopy(fx.TEMPLATE)
    del loose["blocks"][2]["items"][0]["all"]
    rendered = templates.render(loose, table)
    assert rendered["devices"]["axbm1"]["blocks"][2]["items"] == [{"p": ["In the P200 package the AXBM1 has 50 pins in its first bank."]}]
    # ... and then the heading promises what the page does not keep: the product check says so
    assert any(p.startswith("P10 axbm1:migration") for p in product.check(rendered, table))
    assert "migration" not in [b["id"] for b in templates.render(fx.TEMPLATE, table)["devices"]["axbm1"]["blocks"]]


def test_the_family_page_gets_family_facts_once_and_a_row_for_every_device(table):
    rendered = templates.render(fx.TEMPLATE, table)
    block = rendered["family"]["blocks"][0]
    assert block["heading"] == "The Alpha X family"
    assert block["items"][0]["p"] == [
        "The manufacturer says: “The Alpha X family is built on a 40-nm process.” (Acme Alpha X Device Overview, revision 2026.01.01)",
        "Its summary lists “1.1 V core voltage”."]
    assert block["items"][1]["table"] == {"caption": "Every device of the family", "columns": ["Device", "ALMs", "Block memory (Kb)"],
                                          "rows": [["AXBM1", "3,800", "1,000"], ["AXBM2", "7,600", "2,000"],
                                                   ["AXFM1", "3,800", "1,000"], ["AXFM2", "7,600", "2,000"]]}
    about = [e["about"] for e in entries(rendered, "family", "resources/t4/r1")]
    assert about == ["axbm1", "axbm2", "axfm1", "axfm2"]
    for slug, page in rendered["devices"].items():                                   # no family sentence on a device page
        assert "40-nm" not in templates.page_text(page) and "Every device" not in templates.page_text(page)


def test_a_page_lists_the_documents_its_facts_were_read_from(table):
    rendered = templates.render(fx.TEMPLATE, table)
    assert [s["id"] for s in rendered["family"]["sources"]] == ["OV"]
    assert [s["id"] for s in rendered["devices"]["axbm1"]["sources"]] == ["OV", "HB"]
    assert rendered["family"]["sources"][0] == {"id": "OV", "title": "Acme Alpha X Device Overview", "revision": "2026.01.01",
                                                "url": "https://docs.acme.example/r/docs/1001/current/x"}
    assert "Sources:" in templates.markdown(rendered["family"], "Alpha X")


def test_rendering_twice_gives_the_same_pages(table):
    assert templates.render(fx.TEMPLATE, table) == templates.render(fx.TEMPLATE, copy.deepcopy(table))


# ----------------------------------------------------------------------------- the product check

def test_what_was_rendered_passes_the_product_check(table):
    assert product.check(templates.render(fx.TEMPLATE, table), table) == []
    draft = product.check(templates.render(fx.TEMPLATE, table, publish=False), table)
    assert codes(draft) == ["P7"] and len(draft) == 7
    everything = confirm_all(table)
    done = templates.render(fx.TEMPLATE, everything, [inference_ok(everything)])
    assert product.check(done, everything, confirmed_inferences=[inference_ok(everything)]) == []
    assert [b["id"] for b in done["devices"]["axfm1"]["blocks"]] == ["resources", "packages", "migration"]


def test_a_value_that_the_documents_no_longer_give_is_found(tmp_path, table):
    """A new revision prints another number: the stored pages are stale."""
    rendered = templates.render(fx.TEMPLATE, table)
    n = fx.numbers(alm={"M2": "7,604"}, reg={"M2": "30,416"})
    fresh = build(tmp_path, ov=fx.overview(n))
    problems = product.check(rendered, table, fresh)
    assert codes(problems) == ["P1"]
    assert {p.split()[1].split(":")[0] for p in problems} == {"axbm2", "axfm2", "family"}
    assert any("res.alm is shown as '7,600', the documents now give '7,604'" in p for p in problems)
    gone = copy.deepcopy(table)
    gone["facts"] = [f for f in gone["facts"] if f["key"] != "res.le_k"]
    assert any("P1" in p and "does not give" in p for p in product.check(rendered, table, gone))


def test_tampering_with_a_page_is_found(table):
    rendered = templates.render(fx.TEMPLATE, table)
    check = lambda r: product.check(r, table)
    # a number that is not the fact's
    assert any(p.startswith("P4 axbm1:resources/p1/s1") and "'3,900'" in p for p in check(edit(rendered, "axbm1", "3,800", "3,900")))
    assert any(p.startswith("P4") for p in check(edit(rendered, "axbm1", "10K", "10K and 12 PLLs")))
    assert any(p.startswith("P4 axbm1:packages/t1/head") for p in check(edit(rendered, "axbm1", "User I/O", "User I/O of 99")))
    # a placeholder left in
    assert any(p.startswith("P3") for p in check(edit(rendered, "axbm1", "3,800 ALMs", "{res.alm} ALMs")))
    # a quotation that is not the manufacturer's
    assert any(p.startswith("P5 family") for p in check(edit(rendered, "family", "a 40-nm process", "a 40-nm low-power process")))
    # another device's name
    assert any(p.startswith("P6 axbm1") and "AXFM2" in p for p in check(edit(rendered, "axbm1", "The AXBM1 has", "Like the AXFM2 it has")))
    assert any(p.startswith("P6 family") and "does not name it" in p for p in check(edit(rendered, "family", "AXBM2", "The second")))
    # a heading with a number
    numbered = copy.deepcopy(rendered)
    numbered["devices"]["axbm1"]["blocks"][0]["heading"] += " (4 of them)"
    assert any(p.startswith("P4 axbm1:resources") and "heading" in p for p in check(numbered))
    # a heading that promises what nothing under it supports
    promised = copy.deepcopy(rendered)
    promised["devices"]["axbm1"]["blocks"][0]["heading"] = "AXBM1 substitutes"
    assert any(p.startswith("P10 axbm1:resources") for p in check(promised))


def test_tampering_with_the_ledger_is_found(table):
    rendered = templates.render(fx.TEMPLATE, table)
    check = lambda r: product.check(r, table)

    def change(fn):
        out = copy.deepcopy(rendered)
        fn(out)
        return check(out)
    first = lambda r, page="axbm1": next(e for e in r["ledger"] if e["page"] == page and e["where"] == "resources/p1/s1")
    # a fact of another device
    assert any(p.startswith("P2") and "another device (axbm2)" in p
               for p in change(lambda r: first(r)["facts"][0].update(device="axbm2", shown="20K")))
    assert any(p.startswith("P2") and "holds a sentence about" in p for p in change(lambda r: first(r).update(about="axbm2")))
    # the value recorded is not the fact's
    assert any(p.startswith("P1") for p in change(lambda r: first(r)["facts"][1].update(shown="3,801")))
    # marked as resting on facts, showing none
    assert any(p.startswith("P8") for p in change(lambda r: first(r).update(facts=[])))
    # page and ledger disagree
    assert any(p.startswith("P9 axbm1") for p in change(lambda r: r["ledger"].remove(first(r))))
    assert any(p.startswith("P9 axbm1") for p in change(lambda r: r["devices"]["axbm1"]["blocks"][0]["items"][0]["p"].pop()))
    assert any(p.startswith("P9 family") for p in change(lambda r: r["family"]["blocks"][0]["items"][1]["table"].update(caption="Devices")))
    # the sources listed are not those of the facts
    assert any(p.startswith("P11 axbm1") for p in change(lambda r: r["devices"]["axbm1"]["sources"].pop()))
    # the ledger says "waiting" where nothing waits
    assert any(p.startswith("P7") and "ledger marks" in p for p in change(lambda r: first(r).update(waiting=True)))


BUGS = {
    "prints the value of the neighbouring device": ("P2", lambda mp: mp.setattr(
        templates.View, "get", lambda self, key, slug: (self.by.get(key) or {}).get(
            {"axbm1": "axbm2", "axbm2": "axbm1"}.get(slug, slug)) or (self.by.get(key) or {}).get(None))),
    "drops the thousands separator's digits": ("P1", lambda mp: mp.setattr(
        templates, "show", lambda fact, style="", real=templates.show: real(fact, style).split(",")[0])),
    "publishes what still waits for a person": ("P7", lambda mp: mp.setattr(templates.facts_mod, "usable", lambda fact: True)),
    "prints an inference nobody confirmed": ("P7", lambda mp: mp.setattr(templates, "inference_holds", lambda *a: True)),
    "leaves a placeholder in": ("P3", lambda mp: mp.setattr(templates, "PARAM", __import__("re").compile(r"\{(devicx)\}"))),
    "puts family sentences on device pages": ("P2", lambda mp: mp.setattr(
        templates, "_level", lambda view, group, real=templates._level: "device" if real(view, group) == "family" else real(view, group))),
}


@pytest.mark.parametrize("bug", BUGS, ids=list(BUGS))
def test_a_faulty_renderer_does_not_get_past_the_product_check(table, monkeypatch, bug):
    """The product check reads pages and ledger with code of its own: break the renderer, it still sees it."""
    code, plant = BUGS[bug]
    plant(monkeypatch)
    try:
        rendered = templates.render(fx.TEMPLATE, table)
    except templates.TemplateError:
        return                                            # the renderer refused outright: also fine
    monkeypatch.undo()
    problems = product.check(rendered, table)
    assert code in codes(problems), problems


# ----------------------------------------------------------------------------- the rollout dry-run

def test_devices_that_the_facts_do_not_tell_apart_stop_the_rollout(table):
    """Options B and F differ in one fact, and that one waits for a person: their pages would be the same."""
    dry = product.rollout(templates.render(fx.TEMPLATE, table), table)
    assert dry["stop"] == ["axbm1 and axfm1: every device-level fact is the same, the two pages would carry the same content",
                           "axbm2 and axfm2: every device-level fact is the same, the two pages would carry the same content"]
    assert dry["pairs"][0]["facts_differing"] == 0 and dry["pairs"][0]["similarity"] == 1.0
    m1_m2 = next(p for p in dry["pairs"] if (p["a"], p["b"]) == ("axbm1", "axbm2"))
    assert m1_m2["facts_differing"] > 5 and m1_m2["similarity"] < 0.5


def test_once_confirmed_the_pair_differs_but_may_still_be_too_alike(table):
    everything = confirm_all(table)
    rendered = templates.render(fx.TEMPLATE, everything, [inference_ok(everything)])
    dry = product.rollout(rendered, everything)
    pair = next(p for p in dry["pairs"] if (p["a"], p["b"]) == ("axbm2", "axfm2"))
    assert pair["facts_differing"] == 1 and pair["examples"] == ["res.ctl"]
    assert any(line.startswith("axbm2 and axfm2: the pages are") and "near-duplicate detector" in line for line in dry["stop"])
    assert product.rollout(rendered, everything, near_duplicate=0.99)["stop"] == []
    # a draft asks: what if everything waiting were confirmed?
    draft = templates.render(fx.TEMPLATE, table, publish=False)
    assert not any("every device-level fact is the same" in s for s in product.rollout(draft, table, include_waiting=True)["stop"])


def test_a_page_that_would_get_nothing_stops_the_rollout(table):
    only_controllers = one(rows(["Hard controllers", "{res.ctl}"]))
    rendered = templates.render(only_controllers, confirm_all(table))
    stop = product.rollout(rendered, confirm_all(table))["stop"]
    assert "axbm1: the page would get 0 blocks" in stop and not any(s.startswith("axfm1: the page") for s in stop)


def words(seed, n=120):
    """A made-up page text of n words, different for every seed."""
    return [f"w{seed}x{i}" for i in range(n)]


def test_the_new_blocks_are_measured_on_copies_of_the_live_pages(table):
    everything = confirm_all(table)
    rendered = templates.render(fx.TEMPLATE, everything, [inference_ok(everything)])
    shared = words("shared", 400)
    # today the four pages are different texts: the new blocks do not make any two of them near-duplicates
    apart = product.against_live(rendered, {slug: shared[:40] + words(slug) for slug in rendered["devices"]})
    assert apart["stop"] == [] and all(p["with_blocks"] < 0.8 for p in apart["pairs"])
    names = {slug: d["base_part"] for slug, d in table["devices"].items()}
    # today two pages are the same text and their new blocks say the same of both devices: the blocks do not tell them apart
    same = templates.render(fx.TEMPLATE, table)
    twins = product.against_live(same, {"axbm1": shared, "axfm1": shared, "axbm2": words("c"), "axfm2": words("d")}, names=names)
    assert len(twins["stop"]) == 1 and twins["stop"][0].startswith("axbm1 and axfm1: 1.00 alike today, 0.")
    assert twins["stop"][0].endswith("the blocks themselves are 1.00 alike") and twins["remaining"] == []
    # today two pages are the same text, the new blocks differ: still near-duplicates, the approver sees it
    long = words("long", 2000)
    better = product.against_live(rendered, {"axbm1": long, "axbm2": long, "axfm1": words("c"), "axfm2": words("d")}, names=names)
    assert better["stop"] == [] and len(better["remaining"]) == 1 and better["remaining"][0].startswith("axbm1 and axbm2: 1.00 alike today, 0.")
    pair = next(p for p in better["pairs"] if (p["a"], p["b"]) == ("axbm1", "axbm2"))
    assert 0.8 <= pair["with_blocks"] < pair["today"] == 1.0 and pair["blocks_alone"] < 0.5
    # the same two pages, were they shorter: the new blocks are enough to end the near-duplicate
    ended = product.against_live(rendered, {"axbm1": shared, "axbm2": shared, "axfm1": words("c"), "axfm2": words("d")}, names=names)
    assert ended["stop"] == [] and ended["remaining"] == []


def test_own_words_are_counted_the_way_the_thin_page_detector_counts_them(table):
    rendered = templates.render(fx.TEMPLATE, table)
    frame = words("frame", 60)                                             # the text every page of the type shares
    live = {slug: frame + words(slug, 20) for slug in rendered["devices"]}
    few = product.against_live(rendered, live)
    assert few["pages"]["axbm1"]["today"] == {"words": 80, "own_words": None, "apart_in_family": 20}   # too few pages for a type template
    assert few["median_own_words"] == {"today": None, "with_blocks": None}
    siblings = [frame + words(f"other{i}", 20) for i in range(30)]
    many = product.against_live(rendered, live, siblings)
    page = many["pages"]["axbm1"]
    assert page["today"] == {"words": 80, "own_words": 20, "apart_in_family": 20}
    # the new blocks are shared by the family (4 of 34 pages), not by the type: they count as own words of the type,
    # while within the family only what differs from the sibling devices counts
    added = page["with_blocks"]["words"] - 80
    assert added > 40 and page["with_blocks"]["own_words"] == 20 + added
    assert 20 < page["with_blocks"]["apart_in_family"] < page["with_blocks"]["own_words"]
    assert many["median_own_words"]["today"] == 20
    assert any("thin-page detector asks for 150" in line for line in many["remaining"])
    assert not any("thin-page" in line for line in product.against_live(rendered, live, siblings, type_floor=30)["remaining"])


# ----------------------------------------------------------------------------- the command

def family_folder(tmp_path, table):
    folder = tmp_path / "acme-alpha-x"
    folder.mkdir()
    (folder / "facts.json").write_text(facts.dumps(table), encoding="utf-8")
    (folder / "templates.json").write_text(json.dumps(fx.TEMPLATE), encoding="utf-8")
    return folder


def test_the_render_command(tmp_path, table, capsys):
    folder = family_folder(tmp_path, table)
    nowhere = ["--registry", str(tmp_path / "none.yaml"), "--snapshots", str(tmp_path / "none")]
    assert cli.main(nowhere + ["render", str(folder), "--out", str(tmp_path / "out")]) == 1     # B and F are not told apart
    out = capsys.readouterr().out
    assert "template: 0 problems" in out and "product check: 0 problems" in out and "rollout dry-run: 2 reasons to stop" in out
    assert "documents not read again" in out
    pages = json.loads((tmp_path / "out" / "pages.json").read_text(encoding="utf-8"))
    assert set(pages["devices"]) == {"axbm1", "axbm2", "axfm1", "axfm2"} and pages["family"]["blocks"][0]["id"] == "resources"
    assert (tmp_path / "out" / "preview" / "axbm1.md").read_text(encoding="utf-8").startswith("# AXBM1\n\n## AXBM1 resources")
    assert len(json.loads((tmp_path / "out" / "ledger.json").read_text(encoding="utf-8"))) == 58
    assert cli.main(nowhere + ["render", str(folder), "--draft"]) == 1
    assert "7 sentences or rows wait for a person" in capsys.readouterr().out
    broken = copy.deepcopy(fx.TEMPLATE)
    broken["blocks"][0]["items"][0]["p"][0]["text"] = "The {device} has 3,800 ALMs."
    (folder / "templates.json").write_text(json.dumps(broken), encoding="utf-8")
    assert cli.main(nowhere + ["render", str(folder)]) == 1
    out = capsys.readouterr().out
    assert "T4 resources/p1/s1" in out and "rendered" not in out                                   # nothing is rendered from a refused template


# ----------------------------------------------------------------------------- the committed family: Cyclone V E

CYCLONE = ROOT / "content" / "families" / "altera-cyclone-v-e"


@pytest.fixture(scope="module")
def cyclone():
    return facts.load(CYCLONE / "facts.json"), json.loads((CYCLONE / "templates.json").read_text(encoding="utf-8"))


def test_cyclone_v_e_template_is_accepted_and_what_it_renders_passes(cyclone):
    table, template = cyclone
    assert found(template, table) == []
    rendered = templates.render(template, table)
    assert product.check(rendered, table) == []
    assert len(rendered["devices"]) == 10 and all(len(p["blocks"]) >= 2 for p in rendered["devices"].values())
    draft = templates.render(template, table, publish=False)
    assert codes(product.check(draft, table)) == ["P7"]
    page = templates.page_text(rendered["devices"]["5ceba5"])
    assert "The 5CEBA5 is the 77K logic element member of its family, with 29,080 adaptive logic modules (ALMs) and 116,320 registers." in page
    assert "U484 | 16 | 32 | 48 | 16 | 32 | — | 48 | 32 | 224" in page
    family = templates.page_text(rendered["family"])
    assert "5CEBA9 | — | — | — | — | 240 | 224 | 336 | 480" in family
    assert "(Cyclone V Device Overview, revision 2026.03.16)" in family


def test_cyclone_v_e_rollout_stops_on_the_pairs_the_confirmed_facts_do_not_tell_apart(cyclone):
    table, template = cyclone
    dry = product.rollout(templates.render(template, table), table)
    assert len(dry["stop"]) == 5 and all("every device-level fact is the same" in s for s in dry["stop"])
    assert {tuple(s.split(":")[0].split(" and ")) for s in dry["stop"]} == {(f"5ceb{m}", f"5cef{m}") for m in ("a2", "a4", "a5", "a7", "a9")}
    # no page shows a value of the four devices whose LVDS receiver counts the two documents disagree on
    rendered = templates.render(template, table, publish=False)
    for slug in ("5ceba2", "5cefa2", "5ceba4", "5cefa4"):
        assert "Receiver channels" not in templates.page_text(rendered["devices"][slug])
        assert "LVDS receiver channels" not in templates.page_text(rendered["devices"][slug])


def test_every_number_on_every_cyclone_page_is_a_fact_of_that_page(cyclone):
    """Independent of the ledger: take each number off the page text and look it up among the device's facts."""
    import re
    table, template = cyclone
    rendered = templates.render(template, table)
    for slug, page in rendered["devices"].items():
        mine = [f for f in table["facts"] if f["device"] in (slug, None)]
        known = {templates.show(f, style) for f in mine for style in ("", "n")} | {str(f["value"]) for f in mine}
        for block in page["blocks"]:
            for item in block["items"]:
                if "table" not in item:
                    continue
                for row in item["table"]["rows"]:
                    for cell in row[1:]:
                        assert cell in known or not re.search(r"\d", cell), (slug, row)
