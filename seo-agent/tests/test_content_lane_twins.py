"""Content lane: two devices a person decided to keep on separate pages (design §10 item 14).

The decision lets such a pair through the rollout dry-run on one condition: each page says how its
device differs from the other and links to the other page. Rules write that comparison, a separate
rule checks it, and a pair that cannot say how it differs stays stopped. Run on the made-up family
(AXBM1/AXFM1 and AXBM2/AXFM2 differ in what the option letter stands for, read from a figure), then
on Cyclone V E."""
import copy
import json
import shutil
from pathlib import Path

import pytest
import yaml

import lanefixtures as fx
from test_content_lane import build
from test_content_lane_review import BLOCKS, REGISTRY, careful, llm, make_desk          # noqa: F401  (llm is a fixture)
from seo_agent.content_lane import facts, product, release, review, tasks, templates, twins
from seo_agent.content_lane.document import Document
from seo_agent.content_lane.sources import Snapshot
from seo_agent.llm import Router

pytestmark = pytest.mark.skipif(shutil.which("pdftotext") is None, reason="pdftotext is not installed")

ROOT = Path(__file__).resolve().parents[1]
CYCLONE = ROOT / "content" / "families" / "altera-cyclone-v-e"
LABEL = "What the option letter stands for"
FIGURE = "Sample Ordering Code for Alpha X Devices"
OPTION = [{"key": "code.this_option", "label": LABEL, "kind": "figure_text", "doc": "OV", "only": {"option": "B"},
           "figure": FIGURE, "lead": ["B", ":"], "text": ["No hard", "controller"]},
          {"key": "code.this_option", "label": LABEL, "kind": "figure_text", "doc": "OV", "only": {"option": "F"},
           "figure": FIGURE, "lead": ["F", ":"], "text": ["Hard controller"]}]
PROPOSAL = {**fx.PROPOSAL, "locators": fx.PROPOSAL["locators"] + OPTION}
WORDING = {"heading": "How the {device} differs from the {twin}",
           "intro": "The {device} and the {twin} have a page each; the table shows where the documents differ.",
           "column": "In the documents"}
PAGE_TYPE = {"name": "fpga_device", "path": "/fpga/{slug}", "blocks": BLOCKS, "twins": WORDING}
PAIRS = [("axbm1", "axfm1"), ("axbm2", "axfm2")]
PLAN = {"pairs": PAIRS, "by": "The owner", "on": "2026-12-16", "wording": WORDING, "path": "/fpga/{slug}"}
DECISION = {"twins": {"decision": "keep_both", "decided_by": "The owner", "decided_on": "2026-12-16", "pairs": [list(p) for p in PAIRS]}}
ROW = [LABEL, "No hard controller", "Hard controller"]


def confirmations(table):
    """A person confirms the two figure labels the comparison rests on."""
    digest = next(d["digest"] for d in table["documents"] if d["id"] == "OV")
    return [{"key": "code.this_option", "value": value, "digests": {"OV": digest}, "by": "A. Engineer", "on": "2026-12-20"}
            for value in ("No hard controller", "Hard controller")]


@pytest.fixture(scope="module")
def tables(tmp_path_factory):
    root = tmp_path_factory.mktemp("twins")
    waiting = build(root / "a", proposal=PROPOSAL)
    return {"waiting": waiting, "confirmed": build(root / "b", proposal=PROPOSAL, confirmations=confirmations(waiting)), "root": root / "b"}


@pytest.fixture
def scene(tables):
    table = copy.deepcopy(tables["confirmed"])
    return {"table": table, "rendered": twins.compose(fx.TEMPLATE, table, (), True, PLAN)}


def twin_block(rendered, slug):
    return next((b for b in rendered["devices"][slug]["blocks"] if b["id"] == "twin"), None)


def problems(scene, plan=PLAN):
    return product.check(scene["rendered"], scene["table"], scene["table"], (), plan)


# ----------------------------------------------------------------------------- what the rule writes

def test_a_kept_pair_says_on_both_pages_how_it_differs_and_links_to_the_other(scene):
    rendered, table = scene["rendered"], scene["table"]
    b, f = twin_block(rendered, "axbm1"), twin_block(rendered, "axfm1")
    assert b == {"id": "twin", "heading": "How the AXBM1 differs from the AXFM1",
                 "items": [{"p": ["The AXBM1 and the AXFM1 have a page each; the table shows where the documents differ."]},
                           {"table": {"caption": "", "columns": ["In the documents", "AXBM1", "AXFM1"], "rows": [ROW]}}],
                 "link": {"href": "/fpga/axfm1", "text": "AXFM1"}}
    assert f["items"][1]["table"] == {"caption": "", "columns": ["In the documents", "AXFM1", "AXBM1"], "rows": [[ROW[0], ROW[2], ROW[1]]]}
    assert f["link"] == {"href": "/fpga/axbm1", "text": "AXBM1"}
    assert all(rendered["devices"][slug]["blocks"][-1]["id"] == "twin" for slug in rendered["devices"])     # last on the page
    assert problems(scene) == []
    assert product.rollout(rendered, table, kept=PLAN)["stop"] == []
    # the ledger says which facts the row shows, of which device
    row = next(e for e in rendered["ledger"] if e["page"] == "axbm1" and e["where"] == "twin/t1/code.this_option")
    assert [(r["device"], r["shown"]) for r in row["facts"]] == [("axbm1", ROW[1]), ("axfm1", ROW[2])] and row["twin"] == "axfm1"
    assert "OV" in {s["id"] for s in rendered["devices"]["axbm1"]["sources"]}
    assert "→ [AXFM1](/fpga/axfm1)" in templates.markdown(rendered["devices"]["axbm1"])
    # nothing was said about what only one of the two has: the hard controller count exists for F alone
    assert not any("res.ctl" in e["where"] for e in rendered["ledger"] if e["where"].startswith("twin/"))


def test_the_pages_passed_in_are_left_alone_and_the_content_number_counts_the_comparison(scene):
    plain = templates.render(fx.TEMPLATE, scene["table"])
    before = copy.deepcopy(plain)
    with_twins = twins.apply(plain, scene["table"], PLAN)
    assert plain == before and with_twins == scene["rendered"]
    assert templates.content_sha(with_twins) != templates.content_sha(plain)
    one_pair = {**PLAN, "pairs": PAIRS[:1]}
    assert templates.content_sha(twins.compose(fx.TEMPLATE, scene["table"], (), True, one_pair)) not in (
        templates.content_sha(with_twins), templates.content_sha(plain))


def test_a_pair_that_cannot_say_how_it_differs_gets_no_block_and_stays_stopped(tables):
    """Nobody confirmed the figure labels: no fact a page may state differs between B and F."""
    table = tables["waiting"]
    rendered = twins.compose(fx.TEMPLATE, table, (), True, PLAN)
    assert rendered == templates.render(fx.TEMPLATE, table)
    assert product.check(rendered, table, table, (), PLAN) == []
    stop = product.rollout(rendered, table, kept=PLAN)["stop"]
    assert len(stop) == 2 and all("kept as two pages by decision, but nothing a page may state differs" in line for line in stop)
    # the draft shows what the pages would say once a person has confirmed, and marks it as waiting
    draft = twins.compose(fx.TEMPLATE, table, (), False, PLAN)
    assert twin_block(draft, "axbm1")["items"][1]["table"]["rows"] == [ROW]
    assert next(e for e in draft["ledger"] if e["where"] == "twin/t1/code.this_option")["waiting"]
    found = product.check(draft, table, table, (), PLAN, include_waiting=True)
    assert found and all(p.startswith("P7 ") for p in found)
    assert product.rollout(draft, table, include_waiting=True, kept=PLAN)["stop"] == []
    # checked as if it were for publication, the draft is refused
    assert any(p.startswith("P12 axbm1: the rows are not the facts that differ") for p in product.check(draft, table, table, (), PLAN))


def test_a_difference_is_stated_only_when_both_sides_of_it_are_confirmed(tmp_path, tables):
    """What the letter B stands for is confirmed, what F stands for is not: neither page may compare the two."""
    for side in (0, 1):
        table = build(tmp_path / str(side), proposal=PROPOSAL, confirmations=confirmations(tables["waiting"])[side:side + 1])
        usable = {f["device"]: facts.usable(f) for f in table["facts"] if f["key"] == "code.this_option"}
        assert sorted(usable.values()) == [False, False, True, True]
        assert twins.rows(table, "axbm1", "axfm1") == [] and twins.rows(table, "axfm1", "axbm1") == []
        rendered = twins.compose(fx.TEMPLATE, table, (), True, PLAN)
        assert twin_block(rendered, "axbm1") is None and twin_block(rendered, "axfm1") is None
        assert len(product.rollout(rendered, table, kept=PLAN)["stop"]) == 2


def test_a_fact_without_a_label_is_not_printed_and_is_reported(tables):
    table = copy.deepcopy(tables["confirmed"])
    for fact in table["facts"]:
        if fact["key"] == "code.this_option":
            fact["label"] = ""
    assert twins.rows(table, "axbm1", "axfm1") == [] and twins.unlabelled(table, "axbm1", "axfm1") == ["code.this_option"]
    assert twin_block(twins.compose(fx.TEMPLATE, table, (), True, PLAN), "axbm1") is None


def test_only_the_decided_pairs_are_let_through(scene):
    """The decision is about the pairs it lists. Any other two devices are judged as before."""
    one = {**PLAN, "pairs": PAIRS[:1]}
    rendered = twins.compose(fx.TEMPLATE, scene["table"], (), True, one)
    assert twin_block(rendered, "axbm2") is None and twin_block(rendered, "axbm1") is not None
    pairs = {(p["a"], p["b"]): p for p in product.rollout(rendered, scene["table"], kept=one)["pairs"]}
    assert pairs[("axbm1", "axfm1")]["kept"] and not pairs[("axbm2", "axfm2")]["kept"]
    undecided = product.rollout(templates.render(fx.TEMPLATE, scene["table"]), scene["table"])
    same = lambda dry: [line for line in dry["stop"] if line.startswith("axbm2 and axfm2")]
    assert same(product.rollout(rendered, scene["table"], kept=one)) == same(undecided) != []


# ----------------------------------------------------------------------------- the check does not take the writer's word

def edit(scene, slug, change):
    """Change the comparison on one page, in the page and in the ledger alike."""
    block = twin_block(scene["rendered"], slug)
    change(block, [e for e in scene["rendered"]["ledger"] if e["page"] == slug and e["where"].startswith("twin/")])


def swap_values(block, entries):
    row = block["items"][1]["table"]["rows"][0]
    row[1], row[2] = row[2], row[1]
    entry = next(e for e in entries if e["kind"] == "row")
    entry["text"] = templates.SEP.join(row)
    entry["facts"][0]["shown"], entry["facts"][1]["shown"] = entry["facts"][1]["shown"], entry["facts"][0]["shown"]


def add_a_row_that_does_not_differ(block, entries):
    block["items"][1]["table"]["rows"].append(["ALM", "3,800", "3,800"])
    entries[0]["text"] = entries[0]["text"]             # the ledger gets the row too
    row = copy.deepcopy(next(e for e in entries if e["kind"] == "row"))
    row.update(where="twin/t1/res.alm", text=templates.SEP.join(["ALM", "3,800", "3,800"]),
               facts=[{"key": "res.alm", "device": "axbm1", "shown": "3,800"}, {"key": "res.alm", "device": "axfm1", "shown": "3,800"}])
    entries.append(row)


def reword(block, entries):
    block["items"][0]["p"][0] = "The AXBM1 can stand in for the AXFM1."
    entries[0]["text"] = "The AXBM1 can stand in for the AXFM1."


TAMPERED = [
    (swap_values, "P1 axbm1:twin/t1/code.this_option"),
    (add_a_row_that_does_not_differ, "P12 axbm1: the rows are not the facts that differ between AXBM1 and AXFM1 (1 do"),
    (reword, "P12 axbm1: the words around the comparison are not the registered ones"),
    (lambda block, entries: block.update(heading="AXBM1 or AXFM1"), "P12 axbm1: the words around the comparison are not the registered ones"),
    (lambda block, entries: block.pop("link"), "P12 axbm1: the comparison does not link to the page of AXFM1"),
    (lambda block, entries: block["link"].update(href="/fpga/axfm2"), "P12 axbm1: the comparison does not link to the page of AXFM1"),
    (lambda block, entries: block["link"].update(href="https://elsewhere.example/axfm1"), "P12 axbm1: the comparison does not link to the page of AXFM1"),
    (lambda block, entries: block["items"][1]["table"].update(caption="Either one will do"), "P12 axbm1: the words around the comparison are not the registered ones"),
]


@pytest.mark.parametrize("change, expected", TAMPERED, ids=[e[:60] for _, e in TAMPERED])
def test_a_comparison_changed_after_the_rule_wrote_it_is_caught(scene, change, expected):
    edit(scene, "axbm1", change)
    found = problems(scene)
    assert any(p.startswith(expected) for p in found), found


def test_a_page_of_a_kept_pair_without_the_comparison_is_caught_and_stopped(scene):
    rendered = scene["rendered"]
    rendered["devices"]["axfm1"]["blocks"].pop()
    rendered["ledger"] = [e for e in rendered["ledger"] if not (e["page"] == "axfm1" and e["where"].startswith("twin/"))]
    assert "P12 axfm1: is kept beside axbm1 by decision and does not say how the two differ" in problems(scene)
    stop = product.rollout(rendered, scene["table"], kept=PLAN)["stop"]
    assert len(stop) == 1 and stop[0].startswith("axbm1 and axfm1: kept as two pages by decision, but")


def test_another_device_may_be_shown_and_named_in_the_comparison_of_a_decided_pair_only(scene):
    rendered = scene["rendered"]
    # the pages as rendered for two pairs, checked against a decision that lists one: the other comparison has no ground
    found = problems(scene, {**PLAN, "pairs": PAIRS[:1]})
    assert "P12 axbm2: compares the device with another one, and no decision keeps the two side by side" in found
    assert any(p.startswith("P2 axbm2:twin/t1/code.this_option: shows a fact of another device (axfm2)") for p in found)
    assert any(p.startswith("P6 axbm2:twin/p1/s1: names the device AXFM2") for p in found)
    assert not any("axbm1" in p or "axfm1" in p for p in found)
    # and with no decision at all, every comparison is refused
    assert sum(p.startswith("P12 ") and "no decision keeps" in p for p in problems(scene, None)) >= 4
    # a sentence elsewhere on the page that calls itself part of the comparison is not let through
    entry = next(e for e in rendered["ledger"] if e["page"] == "axbm1" and e["kind"] == "sentence" and e["facts"] and not e["where"].startswith("twin/"))
    entry["twin"] = "axfm1"
    entry["facts"].append({"key": "res.alm", "device": "axfm1", "shown": "3,800"})
    found = problems(scene)
    assert any(p.startswith(f"P12 axbm1:{entry['where']}: compares the device with axfm1") for p in found)
    assert any(p.startswith(f"P2 axbm1:{entry['where']}: shows a fact of another device (axfm1)") for p in found)


def test_the_comparison_shows_its_own_pair_and_no_third_device(scene):
    row = next(e for e in scene["rendered"]["ledger"] if e["page"] == "axbm1" and e["where"] == "twin/t1/code.this_option")
    row["facts"][1] = {"key": "code.this_option", "device": "axfm2", "shown": "Hard controller"}
    assert any(p.startswith("P2 axbm1:twin/t1/code.this_option: shows a fact of another device (axfm2)") for p in problems(scene))


def test_a_link_anywhere_else_on_a_page_is_refused(scene):
    scene["rendered"]["devices"]["axbm1"]["blocks"][0]["link"] = {"href": "https://elsewhere.example", "text": "here"}
    assert "P12 axbm1: a block other than the comparison of a kept pair carries a link" in problems(scene)


@pytest.mark.parametrize("label", ["Which device can replace the other", "Pin-compatible option", "Guaranteed option"])
def test_a_label_may_not_say_what_only_a_fact_may(tables, label):
    """A row's label comes from the locators, which a model may have proposed: it is held to the rules for typed text."""
    table = copy.deepcopy(tables["confirmed"])
    for fact in table["facts"]:
        if fact["key"] == "code.this_option":
            fact["label"] = label
    rendered = twins.compose(fx.TEMPLATE, table, (), True, PLAN)
    assert any(p.startswith(f"P12 axbm1: the label {label!r} speaks of something only a fact") for p in product.check(rendered, table, table, (), PLAN))


# ----------------------------------------------------------------------------- the record of the decision and the wording

def decide(folder, record):
    folder.mkdir(exist_ok=True)
    (folder / "decisions.yaml").write_text(record if isinstance(record, str) else yaml.safe_dump(record), encoding="utf-8")
    return folder


def test_the_decision_is_read_as_a_person_wrote_it(tmp_path):
    assert twins.load(tmp_path) is None                                                        # nobody decided anything
    assert twins.load(decide(tmp_path, {"other": 1})) is None
    record = copy.deepcopy(DECISION)
    record["twins"]["pairs"] = [["axfm2", "axbm2"], ["axfm1", "axbm1"]]                       # any order
    assert twins.load(decide(tmp_path, record)) == {"pairs": PAIRS, "by": "The owner", "on": "2026-12-16"}


BAD_DECISIONS = [
    ({"decision": "merge"}, "the only decision the rules know is keep_both"),
    ({"decided_by": " "}, "it names no person"),
    ({"decided_on": "soon"}, "it has no date"),
    ({"pairs": []}, "it lists no pairs"),
    ({"pairs": [["axbm1"]]}, "is not a pair of two devices"),
    ({"pairs": [["axbm1", "axbm1"]]}, "is not a pair of two devices"),
    ({"pairs": [["axbm1", "axfm1"], ["axbm1", "axfm2"]]}, "axbm1 is in more than one pair"),
]


@pytest.mark.parametrize("change, why", BAD_DECISIONS, ids=[w for _, w in BAD_DECISIONS])
def test_a_decision_that_cannot_be_used_is_refused_whole(tmp_path, change, why):
    with pytest.raises(twins.DecisionError) as err:
        twins.load(decide(tmp_path, {"twins": {**DECISION["twins"], **change}}))
    assert why in str(err.value)


def test_a_decision_file_that_is_not_yaml_or_not_a_record_is_refused(tmp_path):
    for text in ("twins: [", "twins: keep_both\n"):
        with pytest.raises(twins.DecisionError):
            twins.load(decide(tmp_path, text))


def test_the_plan_needs_devices_of_the_family_registered_wording_and_a_path(tmp_path, tables):
    table = tables["confirmed"]
    folder = decide(tmp_path, DECISION)
    assert twins.plan(folder, PAGE_TYPE, table) == PLAN
    assert twins.plan(tmp_path / "nothing-decided", None, table) is None
    for page_type, why in ((None, "registers no wording"), ({**PAGE_TYPE, "twins": None}, "registers no wording"),
                           ({k: v for k, v in PAGE_TYPE.items() if k != "path"}, "registers no `path`"),
                           ({**PAGE_TYPE, "blocks": BLOCKS + [{"id": "twin", "title": "x"}]}, "has a content block called 'twin'")):
        with pytest.raises(twins.DecisionError) as err:
            twins.plan(folder, page_type, table)
        assert why in str(err.value)
    stranger = copy.deepcopy(DECISION)
    stranger["twins"]["pairs"][1] = ["axbm2", "beta1"]
    with pytest.raises(twins.DecisionError) as err:
        twins.plan(decide(tmp_path, stranger), PAGE_TYPE, table)
    assert "beta1 is not a device of this family" in str(err.value)


BAD_WORDING = [
    ({"heading": "The 2 options of the {device}"}, "`heading` holds a digit"),
    ({"heading": "{device} and {family}"}, "`heading` may hold {device} and {twin} and no other placeholder"),
    ({"heading": "{device} and {twin"}, "`heading` may hold {device} and {twin} and no other placeholder"),
    ({"heading": "What can replace the {device}"}, "`heading` speaks of 'replac'"),
    ({"intro": "The {device} is equivalent to the {twin}."}, "`intro` uses wording that is never used ('equivalent')"),
    ({"intro": "The {device} is “the same” as the {twin}."}, "`intro` holds a quotation mark"),
    ({"intro": "The {device} has a page."}, "`intro` has to name both devices"),
    ({"column": ""}, "`column` is missing"),
]


@pytest.mark.parametrize("change, why", BAD_WORDING, ids=[w[:50] for _, w in BAD_WORDING])
def test_the_registered_wording_is_held_to_the_rules_for_typed_text(change, why):
    assert any(p.startswith(why) for p in twins.wording_problems({**WORDING, **change})), twins.wording_problems({**WORDING, **change})


def test_the_wording_registered_for_the_site_is_accepted():
    registry = yaml.safe_load((ROOT / "content" / "registry" / "page_types.yaml").read_text(encoding="utf-8"))
    page_type = next(p for p in registry["page_types"] if p["name"] == "fpga_device")
    assert twins.wording_problems(page_type["twins"]) == [] and page_type["path"] == "/fpga/{slug}"


# ----------------------------------------------------------------------------- the review reads the comparison too

@pytest.fixture
def reviewed(tables, scene):
    root = tables["root"]
    docs = {doc_id: Document(doc_id, Snapshot(root / "sources" / doc_id / pub), title, "")
            for doc_id, pub, title in (("OV", "1001", "Acme Alpha X Device Overview"), ("HB", "2002", "Acme Alpha X Device Handbook"))}
    for fact in scene["table"]["facts"]:                              # everything else confirmed as well, as in the review tests
        if fact["needs_confirmation"] and not fact["confirmed_by"]:
            fact["confirmed_by"] = {"by": "A. Engineer", "on": "2026-12-20"}
    rendered = twins.compose(fx.TEMPLATE, scene["table"], (), True, PLAN)
    return {"table": scene["table"], "docs": docs, "rendered": rendered, "pack": review.source_pack(scene["table"], docs)}


def test_the_comparison_is_put_to_the_reviewers_as_statements(reviewed):
    stated = review.statements(reviewed["rendered"])
    row = next(st for st in stated if st["where"] == "twin/t1/code.this_option")
    assert row["text"] in (f"In the documents: {LABEL}; AXBM1: No hard controller; AXFM1: Hard controller",
                           f"In the documents: {LABEL}; AXFM1: Hard controller; AXBM1: No hard controller",
                           f"In the documents: {LABEL}; AXBM2: No hard controller; AXFM2: Hard controller",
                           f"In the documents: {LABEL}; AXFM2: Hard controller; AXBM2: No hard controller")
    assert any(st["where"] == "twin/p1/s1" for st in stated)
    for seed in ("a", "b", "c"):
        packets = review.packets(reviewed["rendered"], reviewed["table"], REGISTRY, seed)
        assert {x["kind"] for p in packets for x in p["planted"].values()} == set(review.KINDS)


def test_a_veto_about_the_comparison_is_nothing_a_rewrite_can_answer(cfg, conn, llm, reviewed):
    """The comparison is written by rule. When the reviews object to it and to nothing the writer wrote,
    the writer is not called: a person takes over."""
    object_to = lambda a, st: ({**a, "verdict": "wrong", "severity": "major", "note": "the figure says otherwise"}
                               if "Hard controller" in st["text"] and "In the documents" in st["text"] and a["verdict"] == "supported" else a)
    llm.replies["flagship"] = [careful(reviewed), careful(reviewed, object_to)]
    done = tasks.review_and_revise(Router(cfg, conn, run_id=1), cfg, fx.TEMPLATE, reviewed["table"], reviewed["docs"], REGISTRY, "s", BLOCKS,
                                   kept=PLAN)
    assert done["decision"] == "vetoed" and not done["revised"] and len(done["rounds"]) == 1
    assert "text the rules wrote" in done["note"] and "twin/t1/code.this_option" in done["note"]
    assert [r["model"] for r in llm.requests] == ["flagship", "flagship"]                   # two reviews; the writer was never asked
    assert done["rounds"][0]["content"] == templates.content_sha(reviewed["rendered"])


# ----------------------------------------------------------------------------- at the gate and on the command line

@pytest.fixture
def desk(tmp_path, cfg, llm):
    """The four-device family on disk, with the figure labels in the locators and the page type's wording."""
    desk = make_desk(tmp_path, cfg)
    family = desk["family"]
    (family / "locators.json").write_text(json.dumps(PROPOSAL), encoding="utf-8")
    page_types = tmp_path / "page_types.yaml"
    page_types.write_text(yaml.safe_dump({"page_types": [PAGE_TYPE]}), encoding="utf-8")
    run = desk["run"]
    desk.update(page_types=page_types, run=lambda *args: run("--page-types", str(page_types), *args))

    def rebuild(confirm=True):
        table = facts.build_family(family, desk["registry"], desk["devices"], desk["sources"])
        if confirm:
            (family / "confirmations.yaml").write_text(yaml.safe_dump({"confirmed": confirmations(table)}), encoding="utf-8")
            table = facts.build_family(family, desk["registry"], desk["devices"], desk["sources"])
        (family / "facts.json").write_text(facts.dumps(table), encoding="utf-8")
        return table
    desk["rebuild"] = rebuild
    return desk


def live(slugs):
    return {"family": {slug: [f"w{slug}x{i}" for i in range(120)] for slug in slugs}, "siblings": []}


def standing(desk):
    return release.standing(desk["family"], desk["registry"], desk["devices"], desk["sources"], live, None, page_type=PAGE_TYPE)


def test_at_the_gate_a_decided_pair_passes_once_it_can_say_how_it_differs(desk):
    desk["rebuild"](confirm=False)
    undecided = standing(desk)
    assert [b[:2] for b in undecided["blockers"]] == ["G5", "G5", "G6", "G7"]
    assert all("every device-level fact is the same" in b for b in undecided["blockers"][:2])
    # the decision alone does not open the gate: nothing confirmed differs yet
    decide(desk["family"], DECISION)
    decided = standing(desk)
    assert [b[:2] for b in decided["blockers"]] == ["G5", "G5", "G6", "G7"]
    assert all("kept as two pages by decision, but nothing a page may state differs" in b for b in decided["blockers"][:2])
    assert decided["content"] == undecided["content"]                    # and the pages are the same pages
    # a person confirms the figure labels: both pages can say it, the pairs pass
    desk["rebuild"](confirm=True)
    passed = standing(desk)
    assert [b[:2] for b in passed["blockers"]] == ["G6", "G7"]
    assert passed["content"] != decided["content"]
    assert "axbm1 and axfm1 are kept as two pages (decision of The owner, 2026-12-16): each page states 1 differences and links to the other" in passed["notes"]
    assert twin_block(passed["rendered"], "axfm2")["link"] == {"href": "/fpga/axbm2", "text": "AXBM2"}


def test_a_review_and_an_approval_do_not_outlive_a_change_of_the_decision(desk, tmp_path):
    decide(desk["family"], DECISION)
    desk["rebuild"]()
    content = standing(desk)["content"]
    (desk["family"] / "review.json").write_text(json.dumps({"decision": "clear", "content": content, "note": "", "by": {}}), encoding="utf-8")
    (desk["family"] / "approval.yaml").write_text(f"content: {content}\napproved_by: A. Engineer\napproved_on: 2026-12-20\n", encoding="utf-8")
    state = standing(desk)
    assert state["blockers"] == []
    data = json.loads(release.export(state, PAGE_TYPE, tmp_path / "out").read_text(encoding="utf-8"))
    assert data["pages"]["/fpga/axbm1"]["blocks"][-1]["link"] == {"href": "/fpga/axfm1", "text": "AXFM1"}
    # one pair is taken out of the decision: other content, both records void, and the pair is stopped again
    fewer = copy.deepcopy(DECISION)
    fewer["twins"]["pairs"].pop()
    decide(desk["family"], fewer)
    state = standing(desk)
    assert sorted(b[:2] for b in state["blockers"]) == ["G5", "G6", "G7"] and state["content"] != content


def test_a_decision_that_cannot_be_used_is_named_and_lets_nothing_through(desk):
    desk["rebuild"]()
    decide(desk["family"], {"twins": {**DECISION["twins"], "decision": "merge"}})
    state = standing(desk)
    assert state["blockers"][0].startswith("G5 the decision on device pairs cannot be used: decisions.yaml, twins: the only decision")
    assert sum(b.startswith("G5 axb") for b in state["blockers"]) == 2 and twin_block(state["rendered"], "axbm1") is None


def test_the_commands_act_on_the_decision(desk, llm, capsys):
    decide(desk["family"], DECISION)
    desk["rebuild"]()
    assert desk["run"]("render", str(desk["family"]), "--out", str(desk["family"] / "out")) == 0
    out = capsys.readouterr().out
    assert "rollout dry-run: 0 reasons to stop" in out and "kept as two pages by decision of The owner on 2026-12-16: 2 pairs" in out
    assert "axbm1 / axfm1: each page states 1 differences and links to the other" in out
    assert "→ [AXFM1](/fpga/axfm1)" in (desk["family"] / "out" / "preview" / "axbm1.md").read_text(encoding="utf-8")
    # the review reads the same pages the gate numbers
    pages = twins.compose(fx.TEMPLATE, facts.load(desk["family"] / "facts.json"), (), True, PLAN)
    table = facts.load(desk["family"] / "facts.json")
    docs = {doc_id: Document(doc_id, Snapshot(desk["sources"] / doc_id / pub), title, "")
            for doc_id, pub, title in (("OV", "1001", "Acme Alpha X Device Overview"), ("HB", "2002", "Acme Alpha X Device Handbook"))}
    world = {"rendered": pages, "table": table, "pack": review.source_pack(table, docs)}
    llm.replies["flagship"] = [careful(world)] * 2
    return_code = desk["run"]("review", str(desk["family"]))
    out = capsys.readouterr().out
    assert return_code == 0 and "decision: clear" in out, out
    record = json.loads((desk["family"] / "review.json").read_text(encoding="utf-8"))
    assert record["content"] == standing(desk)["content"] == templates.content_sha(pages)
    # a decision that cannot be used stops both commands and says why
    decide(desk["family"], {"twins": {**DECISION["twins"], "decided_by": ""}})
    assert desk["run"]("render", str(desk["family"])) == 1
    assert "the decision on device pairs cannot be used: decisions.yaml, twins: it names no person" in capsys.readouterr().out
    assert desk["run"]("review", str(desk["family"])) == 1
    assert "stopped: DecisionError" in capsys.readouterr().out


# ----------------------------------------------------------------------------- the committed family: Cyclone V E

def test_cyclone_v_e_is_decided_and_waits_for_the_confirmation_that_tells_the_pairs_apart():
    table = facts.load(CYCLONE / "facts.json")
    template = json.loads((CYCLONE / "templates.json").read_text(encoding="utf-8"))
    registry = yaml.safe_load((ROOT / "content" / "registry" / "page_types.yaml").read_text(encoding="utf-8"))
    plan = twins.plan(CYCLONE, next(p for p in registry["page_types"] if p["name"] == "fpga_device"), table)
    assert plan["pairs"] == [(f"5ceba{m}", f"5cefa{m}") for m in "24579"] and plan["on"] == "2026-12-16"
    # as it would be published today: nothing confirmed differs, so the five pairs stay stopped
    rendered = twins.compose(template, table, (), True, plan)
    assert product.check(rendered, table, table, (), plan) == []
    stop = product.rollout(rendered, table, kept=plan)["stop"]
    assert len(stop) == 5 and all("kept as two pages by decision, but" in line for line in stop)
    # once the ordering-code figure is confirmed: every pair states the one difference the documents print for both
    draft = twins.compose(template, table, (), False, plan)
    assert product.rollout(draft, table, include_waiting=True, kept=plan)["stop"] == []
    for a, b in plan["pairs"]:
        rows = twin_block(draft, a)["items"][1]["table"]["rows"]
        assert rows == [["What the option letter in the ordering code stands for", "No hard PCIe or hard memory controller",
                         "No hard PCIe and maximum 2 hard memory controllers"]]
        assert twin_block(draft, b)["link"]["href"] == f"/fpga/{a}"
    found = product.check(draft, table, table, (), plan, include_waiting=True)
    assert found and all(p.startswith("P7 ") for p in found)
