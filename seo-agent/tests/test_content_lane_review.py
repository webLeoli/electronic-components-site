"""Content lane: the review (task T13) as far as rules go, and the model tasks T10, T12, T13 against a
scripted model service. No real model is called here; what a real one does is measured when the keys exist."""
import copy
import json
import re
import shutil
from pathlib import Path

import pytest

import lanefixtures as fx
from fakeservices import FakeLLM
from test_content_lane import build
from seo_agent.content_lane import facts, review, tasks, templates
from seo_agent.content_lane.document import Document
from seo_agent.content_lane.sources import Snapshot
from seo_agent import db as dbm
from seo_agent.llm import BudgetExceeded, Router

pytestmark = pytest.mark.skipif(shutil.which("pdftotext") is None, reason="pdftotext is not installed")

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = review.load_registry(ROOT / "content" / "registry" / "review.yaml")
BLOCKS = [{"id": "resources", "title": "Device resources"}, {"id": "packages", "title": "Packages"},
          {"id": "migration", "title": "Migration"}, {"id": "ordering", "title": "Ordering code"}]


# ----------------------------------------------------------------------------- helpers

@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """The made-up family: documents, fact table (everything confirmed), rendered pages."""
    root = tmp_path_factory.mktemp("review")
    table = build(root)
    docs = {doc_id: Document(doc_id, Snapshot(root / "sources" / doc_id / pub), title, "")
            for doc_id, pub, title in (("OV", "1001", "Acme Alpha X Device Overview"), ("HB", "2002", "Acme Alpha X Device Handbook"))}
    for fact in table["facts"]:
        if fact["needs_confirmation"]:
            fact["confirmed_by"] = {"by": "A. Engineer", "on": "2026-12-20"}
    rendered = templates.render(fx.TEMPLATE, table)
    return {"table": table, "docs": docs, "rendered": rendered, "pack": review.source_pack(table, docs)}


@pytest.fixture
def llm(cfg, monkeypatch):
    server = FakeLLM()
    cfg["llm"]["providers"]["deepseek"]["base_url"] = server.base + "/deepseek"
    cfg["llm"]["providers"]["openai"]["base_url"] = server.base + "/openai/v1"
    cfg["llm"]["tiers"]["L3"]["model"] = "flagship"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-deepseek-test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-test")
    yield server
    server.close()


def request_of(body):
    return json.loads(body["messages"][1]["content"])


def genuine(rendered):
    return {st["text"] for st in review.statements(rendered, ["family"] + list(rendered["devices"]))}


def careful(world, change=None):
    """A scripted reviewer that reads the request as a model would and answers correctly: a statement
    of the rendered pages is supported, anything else is not. `change(answer, statement)` plants a mistake."""
    real = genuine(world["rendered"])
    line = next(l for part in world["pack"] for l in part["lines"] if len(l) > 12)

    def answer(body):
        out = []
        for st in request_of(body)["statements"]:
            a = {"id": st["id"], "verdict": "supported", "category": "value", "severity": "minor", "evidence": line, "note": ""}
            if st["text"] not in real:
                a.update(verdict="wrong", severity="major", note="the source says otherwise")
                if re.search(r"replace|compatible|substitute|runs on", st["text"]):
                    a.update(verdict="unsupported", category="compatibility", evidence="", note="no document says so")
            out.append(change(a, st) or a if change else a)
        return json.dumps({"answers": out})
    return answer


def answers_for(packet, world, change=None):
    body = {"messages": [None, {"content": json.dumps({"statements": packet["statements"]})}]}
    return json.loads(careful(world, change)(body))


def one_packet(world, seed="t"):
    packets = review.packets(world["rendered"], world["table"], REGISTRY, seed)
    assert len(packets) == 1
    return packets[0]


def planted_id(packet, kind):
    return next(i for i, p in packet["planted"].items() if p["kind"] == kind)


def a_real_id(packet, containing=""):
    return next(st["id"] for st in packet["statements"] if st["id"] not in packet["planted"] and containing in st["text"])


# ----------------------------------------------------------------------------- what is read

def test_the_pages_chosen_cover_every_template_sentence_and_row(world):
    rendered = world["rendered"]
    pages = review.cover(rendered)
    wanted = {e["where"] for e in rendered["ledger"] if e["page"] != "family" and e["kind"] in ("sentence", "row")}
    read = {st["where"] for st in review.statements(rendered) if st["page"] != "family"}
    assert read == wanted and len(pages) < len(rendered["devices"])
    assert pages[0] == "axfm2"                           # the page with most on it comes first: option F, both tables
    family = [st for st in review.statements(rendered) if st["page"] == "family"]
    assert len(family) == len([e for e in rendered["ledger"] if e["page"] == "family" and e["kind"] in ("sentence", "row")])


def test_a_table_row_is_given_with_its_caption_and_headers(world):
    texts = [st["text"] for st in review.statements(world["rendered"])]
    assert "Every device of the family — Device: AXBM2; ALMs: 7,600; Block memory (Kb): 2,000" in texts
    assert "I/O banks of the AXFM2; a dash is a package it is not offered in — Package: P100; User I/O: —; First bank: 90" in texts
    assert "The AXFM2 has 20K logic elements, 7,600 ALMs and 30,400 registers." in texts


def test_the_source_text_holds_every_place_a_fact_was_read_from(world):
    for fact in world["table"]["facts"]:
        for src in fact["sources"]:
            probe = fact["value"] if src["kind"] == "quote" else src["row"]
            assert review.quoted(probe, world["pack"]), (fact["key"], probe)
    assert {part["doc"] for part in world["pack"]} == {"OV", "HB"}
    assert review.quoted("Logic Elements (K) |  10 | 20", world["pack"])              # white space does not matter
    assert not review.quoted("Logic Elements (K) | 10 | 21", world["pack"])           # a changed digit does
    assert not review.quoted("10", world["pack"])                                      # too short to prove anything


# ----------------------------------------------------------------------------- planting known errors

def test_every_packet_gets_one_error_of_each_kind_and_nothing_else_is_touched(world):
    real = genuine(world["rendered"])
    plain = [st["text"] for st in review.statements(world["rendered"])]
    for seed in range(40):
        packet = one_packet(world, f"seed{seed}")
        assert sorted(p["kind"] for p in packet["planted"].values()) == sorted(review.KINDS)
        texts = {st["id"]: st["text"] for st in packet["statements"]}
        assert all(texts[i] not in real for i in packet["planted"]), seed
        assert [t for i, t in texts.items() if i not in packet["planted"]] == [t for t in plain if t in texts.values()]
        assert len(texts) == len(plain) + 1                                           # the claim is one more statement
        assert set(packet["statements"][0]) == {"id", "page", "text"}                 # nothing in the packet says which are planted
        assert [st["id"] for st in packet["statements"]] == [f"s{i + 1:03d}" for i in range(len(texts))]


def test_what_each_kind_of_planted_error_looks_like(world):
    table = world["table"]
    numbers = lambda text: re.findall(r"\d[\d,]*", text)
    seen = {kind: set() for kind in review.KINDS}
    for seed in range(40):
        packet = one_packet(world, f"k{seed}")
        texts = {st["id"]: st["text"] for st in packet["statements"]}
        for i, p in packet["planted"].items():
            seen[p["kind"]].add(texts[i])
            if p["kind"] == "swap":                      # the same numbers, two of them in each other's place
                assert sorted(numbers(texts[i])) == sorted(numbers(p["was"])) and numbers(texts[i]) != numbers(p["was"])
            if p["kind"] == "neighbour":                 # one number differs, and it is a number of the same fact elsewhere in the source
                changed = [(a, b) for a, b in zip(numbers(p["was"]), numbers(texts[i])) if a != b]
                assert len(changed) == 1
                elsewhere = {c.strip() for f in table["facts"] for src in f["sources"] for c in (src.get("row") or "").split(" | ")}
                elsewhere |= {f"{f['value']:,}" for f in table["facts"] if isinstance(f["value"], int)}
                assert changed[0][1].rstrip(",") in elsewhere
            if p["kind"] == "reverse":
                was, now = p["was"].split(), texts[i].split()
                differs = [(a, b) for a, b in zip(was, now) if a != b]
                assert len(was) == len(now) and len(differs) == 1 and REGISTRY["antonyms"][differs[0][0].lower()] == differs[0][1].lower()
            if p["kind"] == "claim":
                names = re.findall(r"AX[BF]M\d", texts[i])
                assert p["was"] is None and len(set(names)) == 2
    assert all(len(v) > 1 for v in seen.values())        # different seeds plant different errors


def test_whether_a_review_can_be_planted_does_not_depend_on_the_draw(desk):
    """With few sentences, the one place an error of one kind fits may also fit another kind. Each kind
    gets a place of its own whenever that is possible at all, whatever the seed."""
    for n in range(60):
        packets = review.packets(desk["rendered"], desk["table"], REGISTRY, f"seed {n}")
        assert {x["kind"] for p in packets for x in p["planted"].values()} == set(review.KINDS)
        assert sum(len(p["planted"]) for p in packets) == 4
    one = {"swap": [3], "neighbour": [3, 5], "reverse": [5, 3, 8]}
    assert review._assign(one) == {"swap": 3, "neighbour": 5, "reverse": 8}
    assert review._assign({"swap": [3], "neighbour": [3], "reverse": [3]}) == {"swap": 3}      # three kinds, one place: one is planted
    assert len(review._assign({"swap": [1, 2], "neighbour": [2, 3], "reverse": [1, 2]})) == 3


def test_planting_is_repeatable_and_two_reviews_get_different_errors(world):
    again = lambda seed: review.packets(world["rendered"], world["table"], REGISTRY, seed)
    assert again("x/content_review_a/1") == again("x/content_review_a/1")
    a, b = again("x/content_review_a/1")[0], again("x/content_review_b/1")[0]
    assert {s["text"] for s in a["statements"]} != {s["text"] for s in b["statements"]}


def test_a_batch_with_no_place_for_an_error_cannot_be_reviewed(world):
    advice = [{"page": "axbm1", "where": "x/p1/s1", "about": "axbm1", "kind": "sentence", "basis": "editorial",
               "text": "Read the row of the package you intend to buy.", "facts": []}]
    with pytest.raises(review.CannotPlant) as err:
        review.plant(advice, world["table"], REGISTRY, "s")
    assert str(err.value) == "swap"
    one_device = copy.deepcopy(world["table"])
    one_device["devices"] = {"axbm1": one_device["devices"]["axbm1"]}
    with pytest.raises(review.CannotPlant):
        review.plant(review.statements(world["rendered"], ["axbm1"]), one_device, REGISTRY, "s")   # nobody to compare it with


def test_long_pages_are_split_into_calls(world):
    items = list(range(230))
    parts = review.batches(items, 100)
    assert [len(p) for p in parts] == [99, 99, 32] and sum(parts, []) == items
    assert [len(p) for p in review.batches(list(range(110)), 100)] == [55, 55]          # a short tail is not left alone
    assert [len(p) for p in review.batches(list(range(40)), 100)] == [40]
    small = review.packets(world["rendered"], world["table"], REGISTRY, "s", limit=12)
    kinds = [sorted(p["kind"] for p in pk["planted"].values()) for pk in small]
    assert len(small) > 1 and all("claim" in k for k in kinds)                         # no packet goes untested
    assert {k for ks in kinds for k in ks} == set(review.KINDS)                        # and the review as a whole is tested on all four
    assert all(len(pk["statements"]) <= 12 + 12 // 4 + 1 for pk in small)
    with pytest.raises(review.CannotPlant) as err:                                     # no table of opposites: nothing to reverse
        review.packets(world["rendered"], world["table"], {**REGISTRY, "antonyms": {}}, "s")
    assert str(err.value) == "reverse"


# ----------------------------------------------------------------------------- is an answer usable

def test_a_careful_answer_is_valid_and_vetoes_nothing(world):
    packet = one_packet(world)
    result = review.outcome(packet, answers_for(packet, world), world["pack"])
    assert result["status"] == "clear" and result["problems"] == [] and result["vetoes"] == [] and result["opinions"] == []
    assert result["planted"] == 4 and result["statements"] == len(packet["statements"])


BAD_SHAPES = {
    "not an object": lambda a: ["x"],
    "no list of answers": lambda a: {"answers": "all fine"},
    "one statement not answered": lambda a: {"answers": a["answers"][1:]},
    "one statement answered twice": lambda a: {"answers": a["answers"] + a["answers"][:1]},
    "an id that is not in the packet": lambda a: {"answers": a["answers"] + [{**a["answers"][0], "id": "s999"}]},
    "a verdict of its own": lambda a: {"answers": [{**a["answers"][0], "verdict": "probably fine"}] + a["answers"][1:]},
    "an overall pass instead of answers": lambda a: {"answers": [], "overall": "pass"},
    "a severity of its own": lambda a: {"answers": [{**a["answers"][0], "severity": "none"}] + a["answers"][1:]},
    "a category of its own": lambda a: {"answers": [{**a["answers"][0], "category": "style"}] + a["answers"][1:]},
}


@pytest.mark.parametrize("name", BAD_SHAPES, ids=list(BAD_SHAPES))
def test_an_answer_of_the_wrong_shape_is_void(world, name):
    packet = one_packet(world)
    result = review.outcome(packet, BAD_SHAPES[name](answers_for(packet, world)), world["pack"])
    assert result["status"] == "void" and result["problems"]


@pytest.mark.parametrize("kind", review.KINDS)
def test_passing_any_one_planted_error_voids_the_review(world, kind):
    packet = one_packet(world)
    missed = planted_id(packet, kind)
    lazy = lambda a, st: {**a, "verdict": "supported", "severity": "minor", "evidence": a["evidence"] or "Logic Elements (K)"} if a["id"] == missed else a
    result = review.outcome(packet, answers_for(packet, world, lazy), world["pack"])
    assert result["status"] == "void"
    assert result["problems"] == [f"{missed}: the planted error ({kind}) was passed as supported"]


def test_what_the_reviewer_quotes_has_to_be_in_the_source(world):
    packet = one_packet(world)
    target = a_real_id(packet, "logic elements")
    invented = lambda a, st: {**a, "evidence": "Table 2 lists 20K logic elements for the M2"} if a["id"] == target else a
    result = review.outcome(packet, answers_for(packet, world, invented), world["pack"])
    assert result["status"] == "void" and "quotes a line that is not in the source text" in result["problems"][0]
    silent = lambda a, st: {**a, "evidence": ""} if a["id"] == target else a
    result = review.outcome(packet, answers_for(packet, world, silent), world["pack"])
    assert result["status"] == "void" and "without quoting the source" in result["problems"][0]


# ----------------------------------------------------------------------------- the veto

VETO_CASES = [
    # verdict, category, severity -> veto?
    ("wrong", "value", "major", True), ("wrong", "value", "critical", True), ("wrong", "other", "major", True),
    ("wrong", "value", "minor", False),
    ("unsupported", "value", "critical", False), ("unsupported", "other", "minor", False),
    ("unsupported", "compatibility", "minor", True),      # the trial's case: the reviewer plays it down, the rule does not
    ("wrong", "compatibility", "minor", True), ("unsupported", "supply", "minor", True), ("wrong", "supply", "minor", True),
    ("supported", "compatibility", "critical", False), ("supported", "supply", "major", False), ("supported", "value", "minor", False),
]


@pytest.mark.parametrize("verdict, category, severity, veto", VETO_CASES)
def test_the_veto_is_worked_out_from_the_answers(world, verdict, category, severity, veto):
    packet = one_packet(world)
    target = a_real_id(packet, "logic elements")
    line = next(l for part in world["pack"] for l in part["lines"] if "Logic Elements" in l)
    say = lambda a, st: {**a, "verdict": verdict, "category": category, "severity": severity,
                         "evidence": line, "note": "see the table"} if a["id"] == target else a
    result = review.outcome(packet, answers_for(packet, world, say), world["pack"])
    assert result["status"] == ("vetoed" if veto else "clear")
    assert [v["id"] for v in result["vetoes"]] == ([target] if veto else [])
    assert [o["id"] for o in result["opinions"]] == ([] if verdict == "supported" else [target])    # the person sees it either way
    if veto:
        v = result["vetoes"][0]
        assert v["where"] == "resources/p1/s1" and v["page"] in ("axfm2", "axbm1", "axbm2", "axfm1") and v["evidence"] == line


def test_the_reviewers_own_overall_opinion_counts_for_nothing(world):
    packet = one_packet(world)
    target = a_real_id(packet, "logic elements")
    answer = answers_for(packet, world, lambda a, st: {**a, "verdict": "wrong", "severity": "critical"} if a["id"] == target else a)
    answer.update(overall="pass", approved=True, veto=False)
    assert review.outcome(packet, answer, world["pack"])["status"] == "vetoed"


def test_planted_errors_never_veto(world):
    packet = one_packet(world)
    result = review.outcome(packet, answers_for(packet, world), world["pack"])       # all four are called wrong or unsupported
    assert result["status"] == "clear"


def test_decision_over_all_reviews():
    o = lambda status: {"status": status}
    assert review.decide([o("clear"), o("clear")]) == "clear"
    assert review.decide([o("clear"), o("vetoed")]) == "vetoed"
    assert review.decide([o("void"), o("vetoed")]) == "vetoed"                        # a veto stands even beside a void review
    assert review.decide([o("clear"), o("void")]) == "unreviewed"
    assert review.decide([]) == "unreviewed"


# ----------------------------------------------------------------------------- T13 against the scripted model

def test_who_may_review(cfg, llm):
    assert tasks.reviewer_problems(cfg) == []
    assert cfg["llm"]["tiers"]["L2"]["provider"] != cfg["llm"]["tiers"]["L3"]["provider"]
    same = copy.deepcopy(cfg)
    same["llm"]["tasks"]["content_review_b"]["tier"] = "L2"
    assert any("the vendor that writes the sentences" in p for p in tasks.reviewer_problems(same))
    down = copy.deepcopy(cfg)
    down["llm"]["tasks"]["content_review_a"]["fallback"] = "L2"
    assert any("its own tier only" in p for p in tasks.reviewer_problems(down))
    none = copy.deepcopy(cfg)
    none["llm"]["tiers"]["L3"]["model"] = None                                         # as config.yaml ships
    assert any("has no model" in p for p in tasks.reviewer_problems(none))
    with pytest.raises(tasks.Misconfigured):
        tasks.review_family(None, none, None, None, None, None, "s")


def test_two_careful_reviews_leave_the_content_to_the_person(cfg, conn, llm, world):
    llm.replies["flagship"] = [careful(world)] * 2
    result = tasks.review_family(Router(cfg, conn, run_id=1), cfg, world["rendered"], world["table"], world["docs"], REGISTRY, "run1")
    assert result["decision"] == "clear"
    assert [(r["task"], r["attempts"], [p["status"] for p in r["packets"]]) for r in result["reviews"]] == [
        ("content_review_a", 1, ["clear"]), ("content_review_b", 1, ["clear"])]
    first, second = llm.requests
    assert first["path"] == "/openai/v1/chat/completions" and first["model"] == "flagship" and first["response_format"] == {"type": "json_object"}
    sent = request_of(first)
    assert set(sent) == {"sources", "statements"} and set(sent["statements"][0]) == {"id", "page", "text"}     # no ledger, no fact keys
    assert "res.alm" not in first["messages"][1]["content"] and "planted" not in first["messages"][1]["content"]
    assert {s["text"] for s in sent["statements"]} != {s["text"] for s in request_of(second)["statements"]}     # other errors for the second
    logged = [tuple(r) for r in conn.execute("SELECT task, model, ok FROM llm_calls")]
    assert logged == [("content_review_a", "flagship", 1), ("content_review_b", "flagship", 1)]


def test_a_reviewer_that_passes_everything_leaves_the_content_unreviewed(cfg, conn, llm, world):
    nod = lambda a, st: {**a, "verdict": "supported", "severity": "minor", "category": "value", "evidence": a["evidence"] or "Logic Elements (K)"}
    llm.replies["flagship"] = [careful(world, nod)] * 4
    result = tasks.review_family(Router(cfg, conn, run_id=1), cfg, world["rendered"], world["table"], world["docs"], REGISTRY, "run1")
    assert result["decision"] == "unreviewed" and len(llm.requests) == 4                # each review done over once, with other errors
    assert all(r["attempts"] == 2 and r["packets"][0]["status"] == "void" for r in result["reviews"])
    assert len(result["reviews"][0]["packets"][0]["problems"]) == 4
    first, again = request_of(llm.requests[0]), request_of(llm.requests[1])
    assert {s["text"] for s in first["statements"]} != {s["text"] for s in again["statements"]}


def test_a_void_review_is_done_once_more(cfg, conn, llm, world):
    nod = lambda a, st: {**a, "verdict": "supported", "severity": "minor", "evidence": a["evidence"] or "Logic Elements (K)"}
    llm.replies["flagship"] = [careful(world, nod), careful(world), careful(world)]
    result = tasks.review_family(Router(cfg, conn, run_id=1), cfg, world["rendered"], world["table"], world["docs"], REGISTRY, "run1")
    assert result["decision"] == "clear" and [r["attempts"] for r in result["reviews"]] == [2, 1]


def test_one_review_that_objects_is_enough(cfg, conn, llm, world):
    object_to = lambda a, st: ({**a, "verdict": "unsupported", "category": "compatibility", "severity": "minor", "evidence": "",
                                "note": "the documents say nothing about checking bank by bank"} if "bank by bank" in st["text"] else a)
    llm.replies["flagship"] = [careful(world), careful(world, object_to)]
    rendered = templates.render(fx.TEMPLATE, world["table"], [{
        "inference": "bank-check", "text": templates.text_sha("Migrating to another density has to be checked bank by bank."),
        "by": "A. Engineer", "digests": {d["id"]: d["digest"] for d in world["table"]["documents"]}}])
    scene = {**world, "rendered": rendered}
    llm.replies["flagship"] = [careful(scene), careful(scene, object_to)]
    result = tasks.review_family(Router(cfg, conn, run_id=1), cfg, rendered, world["table"], world["docs"], REGISTRY, "run1")
    assert result["decision"] == "vetoed"
    assert [r["packets"][0]["status"] for r in result["reviews"]] == ["clear", "vetoed"]
    veto = result["reviews"][1]["packets"][0]["vetoes"][0]
    assert veto["where"] == "migration/p1/s2" and veto["reason"] == "a statement about compatibility that is unsupported"
    assert veto["note"].startswith("the documents say nothing")


def test_an_answer_the_router_cannot_get_into_shape_is_a_void_review(cfg, conn, llm, world):
    llm.replies["flagship"] = ["not json at all"] * 4 + [careful(world)] * 2
    result = tasks.review_family(Router(cfg, conn, run_id=1), cfg, world["rendered"], world["table"], world["docs"], REGISTRY, "run1")
    assert [r["attempts"] for r in result["reviews"]] == [2, 1]
    assert result["reviews"][0]["packets"][0]["status"] == "void" and result["decision"] == "unreviewed"


def test_a_used_up_budget_stops_the_review(cfg, conn, llm, world):
    cfg["llm"]["daily_budget_usd"] = 0
    llm.replies["flagship"] = [careful(world)] * 2
    with pytest.raises(BudgetExceeded):
        tasks.review_family(Router(cfg, conn, run_id=1), cfg, world["rendered"], world["table"], world["docs"], REGISTRY, "run1")
    assert llm.requests == []


# ----------------------------------------------------------------------------- T12 against the scripted model

def test_templates_from_the_model_pass_through_the_template_rules(cfg, conn, llm, world):
    llm.replies["deepseek-reasoner"] = [json.dumps({"blocks": fx.TEMPLATE["blocks"]})]
    template = tasks.write_templates(Router(cfg, conn, run_id=1), world["table"], BLOCKS)
    assert template["blocks"] == fx.TEMPLATE["blocks"] and template["author"] == "model, task T12"
    assert templates.validate(template, world["table"]) == []
    sent = llm.requests[0]
    assert sent["path"] == "/deepseek/chat/completions" and sent["model"] == "deepseek-reasoner"
    request = request_of(sent)
    alm = next(f for f in request["facts"] if f["key"] == "res.alm")
    assert alm == {"key": "res.alm", "level": "device", "type": "int", "unit": "", "label": "", "devices": 4, "example": "3,800",
                   "printed_beside": alm["printed_beside"], "waits_for_person": False, "may_say_not_offered": False}
    assert "Maximum Resource Counts for Alpha X Devices" in alm["printed_beside"]
    assert next(f for f in request["facts"] if f["key"] == "pkg.P100.gpio")["may_say_not_offered"] is True
    assert "drop-in" in request["wording_never_used"] and request["blocks"] == BLOCKS


def with_typed_number():
    bad = copy.deepcopy(fx.TEMPLATE["blocks"])
    bad[0]["items"][0]["p"][0]["text"] = "The {device} has {res.le_k} logic elements and 3,800 ALMs."
    return json.dumps({"blocks": bad})


def test_refused_templates_go_back_once_with_the_reasons(cfg, conn, llm, world):
    llm.replies["deepseek-reasoner"] = [with_typed_number(), json.dumps({"blocks": fx.TEMPLATE["blocks"]})]
    template = tasks.write_templates(Router(cfg, conn, run_id=1), world["table"], BLOCKS)
    assert templates.validate(template, world["table"]) == []
    again = request_of(llm.requests[1])
    assert again["refused_before"] == ["T4 resources/p1/s1: '3,800' is typed by hand and is not printed beside the facts shown here"]
    assert "refused_before" not in request_of(llm.requests[0])


def test_templates_refused_twice_go_to_a_person(cfg, conn, llm, world):
    llm.replies["deepseek-reasoner"] = [with_typed_number()] * 2
    with pytest.raises(tasks.NeedsPerson) as err:
        tasks.write_templates(Router(cfg, conn, run_id=1), world["table"], BLOCKS)
    assert "T4 resources/p1/s1" in str(err.value) and len(llm.requests) == 2          # no third try, no stronger model
    assert all(r["model"] == "deepseek-reasoner" for r in llm.requests)


@pytest.mark.parametrize("reply", [
    {"blocks": ["a paragraph of text"]}, {"blocks": [{"id": "resources", "heading": "x", "items": [{"p": ["plain text"]}]}]},
    {"blocks": [{"id": "resources", "heading": "{device}", "family_heading": "", "items": "none"}]},
], ids=["blocks are text", "sentences are text", "items are text"])
def test_an_answer_that_is_no_template_does_not_crash_the_run(cfg, conn, llm, world, reply):
    llm.replies["deepseek-reasoner"] = [json.dumps(reply)] * 2
    with pytest.raises(tasks.NeedsPerson):
        tasks.write_templates(Router(cfg, conn, run_id=1), world["table"], BLOCKS)


def test_block_ids_outside_the_registered_ones_are_refused(cfg, conn, llm, world):
    extra = fx.TEMPLATE["blocks"] + [{"id": "pricing", "heading": "{device} price", "family_heading": "", "items": []}]
    llm.replies["deepseek-reasoner"] = [json.dumps({"blocks": extra})] * 2
    with pytest.raises(RuntimeError) as err:                                           # the router gives up after its own retry
        tasks.write_templates(Router(cfg, conn, run_id=1), world["table"], BLOCKS)
    assert "use only the block ids given" in str(err.value)


# ----------------------------------------------------------------------------- T10 against the scripted model

def all_topics(body):
    return json.dumps({"topics": [t["ref"] for d in request_of(body)["documents"] for t in d["topics"]]})


def test_locators_from_the_model_give_the_same_table_as_the_same_locators_by_hand(cfg, conn, llm, world, tmp_path):
    llm.replies["deepseek-reasoner"] = [all_topics, json.dumps(fx.PROPOSAL)]
    by_hand = build(tmp_path)
    proposal, table = tasks.locate_facts(Router(cfg, conn, run_id=1), fx.FAMILY, fx.DEVICES, BLOCKS, world["docs"], {})
    key = lambda t: sorted((f["key"], str(f["device"]), str(f["value"]), f["raw"]) for f in t["facts"])
    assert key(table) == key(by_hand) and table["proposal_by"] == "model, task T10" and table["refused"] == []
    assert len(llm.requests) == 2 and [r["model"] for r in llm.requests] == ["deepseek-reasoner"] * 2
    outline = request_of(llm.requests[0])
    assert [d["doc"] for d in outline["documents"]] == ["OV", "HB"]
    assert {"ref": "OV:1", "title": "Acme Alpha X Device Overview / Maximum Resources",
            "tables": ["Maximum Resource Counts for Alpha X Devices"]} in outline["documents"][0]["topics"]
    asked = request_of(llm.requests[1])
    assert {"part": "AXBM1", "option": "B", "member": "M1", "group": "M1 and M2"} in asked["devices"]
    assert any("Logic Elements (K) | 10 | 20" in d["lines"] for d in asked["documents"])   # the model reads the text; it cannot write a value


VALUE_CARRIERS = [
    lambda p: p["locators"][1].update(value=3800),
    lambda p: p["locators"][1].update(raw="3,800"),
    lambda p: p["locators"][1]["also"][0].update(value="1,000") if p["locators"][1].get("also") else p["locators"][3]["also"][0].update(value="1,000"),
    lambda p: p["derive"][0].update(value=80),
    lambda p: p.update(facts={"res.alm": 3800}),
]


@pytest.mark.parametrize("carry", VALUE_CARRIERS, ids=["value", "raw", "value in a second place", "value in a sum", "a table of values"])
def test_a_proposal_that_carries_a_value_is_refused(world, carry):
    proposal = copy.deepcopy(fx.PROPOSAL)
    carry(proposal)
    problems = tasks.proposal_problems(proposal, world["docs"])
    assert problems and any("value" in p or "unknown parts" in p for p in problems)


def test_a_model_that_keeps_sending_values_gets_nothing_into_the_table(cfg, conn, llm, world):
    proposal = copy.deepcopy(fx.PROPOSAL)
    proposal["locators"][1]["value"] = 3800
    llm.replies["deepseek-reasoner"] = [all_topics, json.dumps(proposal), json.dumps(proposal)]
    with pytest.raises(RuntimeError) as err:
        tasks.locate_facts(Router(cfg, conn, run_id=1), fx.FAMILY, fx.DEVICES, BLOCKS, world["docs"], {})
    assert "carries a value" in str(err.value)


SHAPES = [
    (lambda p: p["locators"][0].update(doc="XX"), "no registered document 'XX'"),
    (lambda p: p["locators"][0].update(table="Resource Counts"), "OV has no table titled 'Resource Counts'"),
    (lambda p: p["locators"][0].update(key="Res ALM"), "lower-case words joined by dots"),
    (lambda p: p["locators"][0].update(kind="guess"), "kind is cell, quote or figure_text"),
    (lambda p: p["locators"][0].update(confidence=0.9), "unknown fields ['confidence']"),
    (lambda p: p["locators"][0].pop("column"), "a cell needs `column`"),
    (lambda p: p["relations"].append("res.alm / 2 == 1900"), "relations[4]"),
    (lambda p: p["relations"].append("__import__('os').system('true') == 0"), "relations[4]"),
    (lambda p: p.update(locators=[]), "a list `locators`"),
]


@pytest.mark.parametrize("change, message", SHAPES, ids=[m for _, m in SHAPES])
def test_a_malformed_proposal_is_refused_before_anything_is_read(world, change, message):
    proposal = copy.deepcopy(fx.PROPOSAL)
    change(proposal)
    assert any(message in p for p in tasks.proposal_problems(proposal, world["docs"]))
    assert tasks.proposal_problems(fx.PROPOSAL, world["docs"]) == []


def test_what_the_rules_refuse_goes_back_to_the_model_once(cfg, conn, llm, world, tmp_path):
    wrong = copy.deepcopy(fx.PROPOSAL)
    wrong["locators"][1]["row"] = {"Resource": ["Register"]}                           # the ALM locator points one row down
    llm.replies["deepseek-reasoner"] = [all_topics, json.dumps(wrong), json.dumps(fx.PROPOSAL)]
    proposal, table = tasks.locate_facts(Router(cfg, conn, run_id=1), fx.FAMILY, fx.DEVICES, BLOCKS, world["docs"], {})
    assert len(llm.requests) == 3 and table["refused"] == []
    assert len(table["facts"]) == len(build(tmp_path)["facts"])
    back = request_of(llm.requests[2])["refused_before"]
    assert {r["key"] for r in back} >= {"res.alm", "res.registers"}                    # the relation between the two did not hold
    assert all("res.registers == res.alm * 4" in r["reason"] for r in back if r["key"] in ("res.alm", "res.registers"))


def test_a_model_that_cannot_fix_it_leaves_those_facts_out(cfg, conn, llm, world, tmp_path):
    wrong = copy.deepcopy(fx.PROPOSAL)
    wrong["locators"][1]["row"] = {"Resource": ["Register"]}
    llm.replies["deepseek-reasoner"] = [all_topics, json.dumps(wrong), json.dumps(wrong)]
    proposal, table = tasks.locate_facts(Router(cfg, conn, run_id=1), fx.FAMILY, fx.DEVICES, BLOCKS, world["docs"], {})
    keys = {f["key"] for f in table["facts"]}
    assert "res.alm" not in keys and "res.registers" not in keys and "res.le_k" in keys   # fewer facts, no wrong fact
    assert len(llm.requests) == 3                                                      # one retry, then it stands


def test_topics_outside_the_outline_or_over_the_budget_are_refused(cfg, conn, llm, world, monkeypatch):
    llm.replies["deepseek-reasoner"] = [json.dumps({"topics": ["OV:99"]}), json.dumps({"topics": ["OV:1", "OV:1", "HB:1"]})]
    chosen = tasks.choose_topics(Router(cfg, conn, run_id=1), fx.FAMILY, BLOCKS, world["docs"])
    assert len(chosen) == 2 and chosen[0][0] == "OV" and chosen[1][0] == "HB"
    monkeypatch.setattr(tasks, "TOPIC_BUDGET", 50)
    llm.replies["deepseek-reasoner"] = [all_topics] * 2
    with pytest.raises(RuntimeError) as err:                                           # a fresh ledger: the first answer is not cached there
        tasks.choose_topics(Router(cfg, dbm.connect(":memory:"), run_id=2), fx.FAMILY, BLOCKS, world["docs"])
    assert "choose fewer" in str(err.value)


# ----------------------------------------------------------------------------- the committed family: Cyclone V E

def test_cyclone_v_e_pages_can_be_packed_for_review():
    family = ROOT / "content" / "families" / "altera-cyclone-v-e"
    table = facts.load(family / "facts.json")
    template = json.loads((family / "templates.json").read_text(encoding="utf-8"))
    for publish in (True, False):
        rendered = templates.render(template, table, publish=publish)
        real = genuine(rendered)
        for seed in ("a", "b", "c"):
            packets = review.packets(rendered, table, REGISTRY, seed)
            assert all(len(p["statements"]) <= review.LIMIT + review.LIMIT // 4 for p in packets)
            assert {x["kind"] for p in packets for x in p["planted"].values()} == set(review.KINDS)
            for p in packets:
                assert "claim" in {x["kind"] for x in p["planted"].values()}
                texts = {st["id"]: st["text"] for st in p["statements"]}
                assert all(texts[i] not in real for i in p["planted"])
        assert len(review.cover(rendered)) <= 4                                        # a few pages stand for the ten


# ----------------------------------------------------------------------------- the three model commands

@pytest.fixture
def desk(tmp_path, cfg, llm):
    """A family folder, registries and a config file on disk, the config aimed at the scripted model."""
    return make_desk(tmp_path, cfg)


def make_desk(tmp_path, cfg, device_list=None):
    import yaml
    from seo_agent.content_lane import __main__ as cli
    root = tmp_path / "sources"
    entries = [fx.take(root, portal, doc_id)[0] for doc_id, portal in (("OV", fx.overview()), ("HB", fx.handbook()))]
    for entry in entries:
        entry.update(status="registered", registered_by="test", registered_on="2026-12-15")
    registry = tmp_path / "sources.yaml"
    registry.write_text(yaml.safe_dump({"official_domains": {"Acme": ["docs.acme.example"]}, "documents": entries}), encoding="utf-8")
    devices = tmp_path / "devices.js"
    devices.write_text("export const devices = " + json.dumps(device_list or fx.DEVICES) + ";", encoding="utf-8")
    family = tmp_path / "acme-alpha-x"
    family.mkdir()
    (family / "family.yaml").write_text(yaml.safe_dump(fx.FAMILY), encoding="utf-8")
    (family / "locators.json").write_text(json.dumps(fx.PROPOSAL), encoding="utf-8")
    table = facts.build_family(family, registry, devices, root)
    assert table["sources_accepted"] and not table["refused"]
    (family / "facts.json").write_text(facts.dumps(table), encoding="utf-8")
    (family / "templates.json").write_text(json.dumps(fx.TEMPLATE), encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump({**{k: v for k, v in cfg.items()}, "db_path": str(tmp_path / "seo.db")}, allow_unicode=True), encoding="utf-8")
    base = ["--config", str(config), "--registry", str(registry), "--devices", str(devices), "--snapshots", str(root)]
    docs = {e["id"]: Document(e["id"], Snapshot(root / e["id"] / e["publication_id"]), e["title"], e["url"]) for e in entries}
    rendered = templates.render(fx.TEMPLATE, table)
    return {"run": lambda *args: cli.main(base + list(args)), "family": family, "table": table, "rendered": rendered,
            "pack": review.source_pack(table, docs), "registry": registry, "devices": devices, "sources": root, "config": config}


def test_the_review_command(desk, llm, capsys):
    llm.replies["flagship"] = [careful(desk)] * 2
    assert desk["run"]("review", str(desk["family"])) == 0
    out = capsys.readouterr().out
    assert "decision: clear" in out and out.count("4 planted, 0 vetoes") == 2
    saved = json.loads((desk["family"] / "review.json").read_text(encoding="utf-8"))
    assert saved["decision"] == "clear" and [r["task"] for r in saved["reviews"]] == ["content_review_a", "content_review_b"]
    # a reviewer that objects: exit code 1, the veto is named
    object_to = lambda a, st: {**a, "verdict": "wrong", "severity": "major"} if "largest package" in st["text"] and a["verdict"] == "supported" else a
    llm.replies["flagship"] = [careful(desk, object_to)] * 2
    assert desk["run"]("review", str(desk["family"]), "--seed", "second") == 1
    out = capsys.readouterr().out
    assert "decision: vetoed" in out and "VETO packages/p3/s1" in out


def test_content_the_rules_refuse_is_not_sent_for_review(desk, llm, capsys):
    broken = copy.deepcopy(fx.TEMPLATE)
    broken["blocks"][0]["items"][0]["p"][0]["text"] = "The {device} has 3,800 ALMs."
    (desk["family"] / "templates.json").write_text(json.dumps(broken), encoding="utf-8")
    assert desk["run"]("review", str(desk["family"])) == 1
    assert "not sent for review" in capsys.readouterr().out and llm.requests == []


def test_without_keys_nothing_is_called(desk, llm, capsys, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    for command, key in (("review", "OPENAI_API_KEY"), ("write", "DEEPSEEK_API_KEY"), ("locate", "DEEPSEEK_API_KEY")):
        assert desk["run"](command, str(desk["family"])) == 2
        out = capsys.readouterr().out
        assert key in out and "Nothing was called" in out
    assert llm.requests == [] and not (desk["family"] / "review.json").exists()


def test_write_and_locate_leave_a_proposal_beside_the_family_files(desk, llm, capsys):
    before = {name: (desk["family"] / name).read_text(encoding="utf-8") for name in ("templates.json", "locators.json", "facts.json")}
    blocks = [b for b in fx.TEMPLATE["blocks"]]
    llm.replies["deepseek-reasoner"] = [json.dumps({"blocks": blocks}), all_topics, json.dumps(fx.PROPOSAL)]
    assert desk["run"]("write", str(desk["family"])) == 0
    assert json.loads((desk["family"] / "templates.proposed.json").read_text(encoding="utf-8"))["author"] == "model, task T12"
    assert desk["run"]("locate", str(desk["family"])) == 0
    proposed = json.loads((desk["family"] / "locators.proposed.json").read_text(encoding="utf-8"))
    assert proposed["author"] == "model, task T10" and proposed["locators"] == fx.PROPOSAL["locators"]
    assert "4 devices" in capsys.readouterr().out
    assert before == {name: (desk["family"] / name).read_text(encoding="utf-8") for name in before}     # nothing was overwritten
    # asked again, the same request is answered from the ledger's cache: no new call, no new cost
    calls = len(llm.requests)
    assert desk["run"]("write", str(desk["family"])) == 0 and len(llm.requests) == calls


def test_templates_refused_twice_leave_no_proposal_behind(desk, llm, capsys):
    llm.replies["deepseek-reasoner"] = [with_typed_number()] * 2
    assert desk["run"]("write", str(desk["family"])) == 1
    assert "NeedsPerson" in capsys.readouterr().out and not (desk["family"] / "templates.proposed.json").exists()


# ----------------------------------------------------------------------------- after a veto: one rewrite, then both reviews again

def bank_check(table):
    """A person's confirmation of the fixture's one inference."""
    return [{"inference": "bank-check", "text": templates.text_sha("Migrating to another density has to be checked bank by bank."),
             "by": "A. Engineer", "digests": {d["id"]: d["digest"] for d in table["documents"]}}]


OBJECT_TO_BANKS = lambda a, st: ({**a, "verdict": "unsupported", "category": "compatibility", "severity": "minor", "evidence": "",
                                  "note": "the documents say nothing about checking bank by bank"} if "bank by bank" in st["text"] else a)
MIGRATION_WITHOUT_THE_CLAIM = {"id": "migration", "heading": "First bank of the {device}", "family_heading": "", "items": [
    {"p": [{"basis": "facts", "text": "In the P200 package the {device} has {io.P200.bank_1} pins in its first bank."}]}]}


def revised_with(block):
    blocks = [block if b["id"] == block["id"] else b for b in fx.TEMPLATE["blocks"]]
    return {**fx.TEMPLATE, "blocks": [b for b in blocks if b.get("items")]}


def vetoed_scene(world, llm, rewrite, second_round=None):
    """Round 1 vetoes the bank-by-bank sentence; the writer answers `rewrite`; round 2 reads what that gives."""
    inferences = bank_check(world["table"])
    first = {**world, "rendered": templates.render(fx.TEMPLATE, world["table"], inferences)}
    llm.replies["flagship"] = [careful(first), careful(first, OBJECT_TO_BANKS)]
    llm.replies["deepseek-reasoner"] = rewrite if isinstance(rewrite, list) else [json.dumps({"blocks": [rewrite]})]
    if second_round is not None:
        after = {**world, "rendered": templates.render(revised_with(rewrite), world["table"], inferences)}
        llm.replies["flagship"] += [careful(after, second_round[0]), careful(after, second_round[1])]
    return inferences


def revise(cfg, conn, world, inferences, seed="run1"):
    return tasks.review_and_revise(Router(cfg, conn, run_id=1), cfg, fx.TEMPLATE, world["table"], world["docs"], REGISTRY, seed, BLOCKS, inferences)


@pytest.mark.parametrize("rewrite", [MIGRATION_WITHOUT_THE_CLAIM, {"id": "migration", "heading": "", "family_heading": "", "items": []}],
                         ids=["the claim is taken out", "nothing is left of the block"])
def test_a_veto_sends_the_blocks_objected_to_back_to_the_writer_once(cfg, conn, llm, world, rewrite):
    inferences = vetoed_scene(world, llm, rewrite, second_round=(None, None))
    done = revise(cfg, conn, world, inferences)
    assert done["decision"] == "clear" and done["revised"] and [r["decision"] for r in done["rounds"]] == ["vetoed", "clear"]
    assert done["template"] == {**revised_with(rewrite), "family": world["table"]["family"], "author": "model, task T12, revised after a veto"}
    assert templates.validate(done["template"], world["table"]) == []
    assert done["rounds"][1]["content"] == templates.content_sha(done["rendered"]) != done["rounds"][0]["content"]
    assert done["rounds"][1]["rewritten"] == ["migration"]
    # the writer saw what was objected to, and nothing else changed
    assert [r["model"] for r in llm.requests] == ["flagship", "flagship", "deepseek-reasoner", "flagship", "flagship"]
    sent = request_of(llm.requests[2])
    assert sent["rewrite"] == ["migration"] and sent["previous"] == fx.TEMPLATE["blocks"]
    assert {o["where"] for o in sent["objections"]} == {"migration/p1/s2"}
    assert all(o["reason"] == "a statement about compatibility that is unsupported" and "bank by bank" in o["statement"] for o in sent["objections"])
    assert "This time you revise" in llm.requests[2]["messages"][0]["content"]
    untouched = [b for b in done["template"]["blocks"] if b["id"] != "migration"]
    assert untouched == [b for b in fx.TEMPLATE["blocks"] if b["id"] != "migration"]
    assert "bank by bank" not in json.dumps(done["rendered"]["devices"])
    # the second round got other planted errors than the first
    assert {s["text"] for s in request_of(llm.requests[0])["statements"]} != {s["text"] for s in request_of(llm.requests[3])["statements"]}


def test_without_a_veto_nobody_rewrites(cfg, conn, llm, world):
    inferences = bank_check(world["table"])
    scene = {**world, "rendered": templates.render(fx.TEMPLATE, world["table"], inferences)}
    llm.replies["flagship"] = [careful(scene)] * 2
    done = revise(cfg, conn, world, inferences)
    assert done["decision"] == "clear" and not done["revised"] and done["template"] is fx.TEMPLATE and len(done["rounds"]) == 1
    assert [r["model"] for r in llm.requests] == ["flagship", "flagship"]


def test_a_vetoed_statement_that_comes_back_unchanged_is_not_put_to_a_second_review(cfg, conn, llm, world):
    """Asking again until no reviewer objects would lift any veto. The rewrite below changes the heading
    and leaves the sentence; reviewers that would now pass it are scripted, and must never be asked."""
    same = copy.deepcopy(next(b for b in fx.TEMPLATE["blocks"] if b["id"] == "migration"))
    same["heading"] = "Moving on from the {device}"
    inferences = vetoed_scene(world, llm, same, second_round=(None, None))
    done = revise(cfg, conn, world, inferences)
    assert done["decision"] == "vetoed" and done["revised"] and len(done["rounds"]) == 1
    assert "printed again unchanged" in done["note"] and "migration/p1/s2" in done["note"]
    assert [r["model"] for r in llm.requests] == ["flagship", "flagship", "deepseek-reasoner"]


def test_a_second_veto_leaves_the_family_to_a_person(cfg, conn, llm, world):
    object_again = lambda a, st: {**a, "verdict": "wrong", "severity": "major"} if "pins in its first bank" in st["text"] and a["verdict"] == "supported" else a
    inferences = vetoed_scene(world, llm, MIGRATION_WITHOUT_THE_CLAIM, second_round=(object_again, None))
    done = revise(cfg, conn, world, inferences)
    assert done["decision"] == "vetoed" and [r["decision"] for r in done["rounds"]] == ["vetoed", "vetoed"]
    assert "a person takes over" in done["note"]
    assert [r["model"] for r in llm.requests] == ["flagship", "flagship", "deepseek-reasoner", "flagship", "flagship"]     # no second rewrite


def test_a_rewrite_the_template_rules_refuse_twice_goes_to_a_person(cfg, conn, llm, world):
    typed = copy.deepcopy(MIGRATION_WITHOUT_THE_CLAIM)
    typed["items"][0]["p"][0]["text"] = "In the P200 package the {device} has {io.P200.bank_1} pins in its first bank, 24 in all."
    inferences = vetoed_scene(world, llm, [json.dumps({"blocks": [typed]})] * 2)
    with pytest.raises(tasks.NeedsPerson):
        revise(cfg, conn, world, inferences)
    assert [r["model"] for r in llm.requests] == ["flagship", "flagship", "deepseek-reasoner", "deepseek-reasoner"]
    assert any(p.startswith("T4 migration/p1/s1") for p in request_of(llm.requests[3])["refused_before"])


@pytest.mark.parametrize("blocks", [["resources", "migration"], ["resources"], ["migration", "migration"]],
                         ids=["another block as well", "another block instead", "the block twice"])
def test_a_rewrite_may_touch_only_the_blocks_objected_to(cfg, conn, llm, world, blocks):
    by_id = {b["id"]: b for b in fx.TEMPLATE["blocks"]}
    answer = json.dumps({"blocks": [MIGRATION_WITHOUT_THE_CLAIM if i == "migration" else by_id[i] for i in blocks]})
    inferences = vetoed_scene(world, llm, [answer] * 4)
    with pytest.raises(RuntimeError) as err:
        revise(cfg, conn, world, inferences)
    assert "exactly the blocks to rewrite" in str(err.value)


def test_objections_are_listed_once_per_place_and_wording(world):
    veto = {"id": "s001", "page": "axbm1", "where": "migration/p1/s2", "basis": "inference", "text": "X has to be checked bank by bank.",
            "reason": "a statement about compatibility that is unsupported", "evidence": "", "note": "n" * 900}
    other_page = {**veto, "page": "axbm2", "text": "Y has to be checked bank by bank."}
    packet = lambda vetoes: {"status": "vetoed", "vetoes": vetoes}
    result = {"reviews": [{"task": "content_review_a", "packets": [packet([veto, other_page])]},
                          {"task": "content_review_b", "packets": [packet([veto])]}]}
    found = tasks.objections(result)
    assert [(o["block"], o["page"]) for o in found] == [("migration", "axbm1"), ("migration", "axbm2")]
    assert len(found[0]["note"]) == 300                                                # a reviewer's note is material, and cut short


def test_the_review_command_with_a_rewrite(desk, llm, capsys):
    object_to = lambda a, st: ({**a, "verdict": "unsupported", "category": "supply", "evidence": ""}
                               if "intend to buy" in st["text"] and a["verdict"] == "supported" else a)
    resources = copy.deepcopy(next(b for b in fx.TEMPLATE["blocks"] if b["id"] == "resources"))
    del resources["items"][0]["p"][1]                                                  # the sentence objected to is taken out
    after = {**desk, "rendered": templates.render(revised_with(resources), desk["table"])}
    llm.replies["flagship"] = [careful(desk, object_to), careful(desk), careful(after), careful(after)]
    llm.replies["deepseek-reasoner"] = [json.dumps({"blocks": [resources]})]
    before = (desk["family"] / "templates.json").read_text(encoding="utf-8")
    assert desk["run"]("review", str(desk["family"]), "--revise") == 0
    out = capsys.readouterr().out
    assert "round 1: vetoed" in out and "round 2: clear (rewritten: resources)" in out and "decision: clear" in out
    record = json.loads((desk["family"] / "review.json").read_text(encoding="utf-8"))
    proposed = json.loads((desk["family"] / "templates.proposed.json").read_text(encoding="utf-8"))
    assert (desk["family"] / "templates.json").read_text(encoding="utf-8") == before   # the family's own templates are not overwritten
    assert record["templates"] == "templates.proposed.json" and record["decision"] == "clear" and len(record["rounds"]) == 2
    assert record["content"] == templates.content_sha(templates.render(proposed, desk["table"])) != templates.content_sha(desk["rendered"])
    assert record["by"]["content_review_a"] == {"provider": "openai", "model": "flagship"} and record["by"]["content_templates"]["provider"] == "deepseek"


def test_rewritten_pages_that_cannot_be_planted_stay_unreviewed(desk, llm, capsys):
    """The sentence taken out was the only one an attribute could be reversed in. A review that cannot be
    tested on all four kinds of error is not started; the record says so and nothing counts as reviewed."""
    object_to = lambda a, st: {**a, "verdict": "wrong", "severity": "major"} if "largest package" in st["text"] and a["verdict"] == "supported" else a
    packages = copy.deepcopy(next(b for b in fx.TEMPLATE["blocks"] if b["id"] == "packages"))
    packages["items"] = packages["items"][:2]
    llm.replies["flagship"] = [careful(desk, object_to), careful(desk)]
    llm.replies["deepseek-reasoner"] = [json.dumps({"blocks": [packages]})]
    assert desk["run"]("review", str(desk["family"]), "--revise") == 1
    out = capsys.readouterr().out
    assert "decision: unreviewed" in out and "no place to plant" in out
    record = json.loads((desk["family"] / "review.json").read_text(encoding="utf-8"))
    assert record["decision"] == "unreviewed" and len(record["rounds"]) == 1 and record["rounds"][0]["decision"] == "vetoed"
    assert [r["model"] for r in llm.requests] == ["flagship", "flagship", "deepseek-reasoner"]


def test_a_review_is_recorded_for_the_content_it_read(desk, llm, capsys):
    llm.replies["flagship"] = [careful(desk)] * 2
    assert desk["run"]("review", str(desk["family"])) == 0
    record = json.loads((desk["family"] / "review.json").read_text(encoding="utf-8"))
    assert record["content"] == templates.content_sha(desk["rendered"]) and record["templates"] == "templates.json"
    changed = copy.deepcopy(desk["rendered"])
    changed["devices"]["axbm1"]["blocks"][0]["items"][0]["p"][0] += " "
    assert templates.content_sha(changed) != record["content"]                         # one character more is other content
