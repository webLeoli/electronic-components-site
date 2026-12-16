"""Content lane: the last rule step before a person publishes. What stands between a family and
publication, and the data file for the site once nothing does. Run on a made-up family of two devices
that differ (and on the four-device one, whose twin pages stop the rollout), then on Cyclone V E."""
import copy
import datetime
import json
import shutil
from pathlib import Path

import pytest
import yaml

import lanefixtures as fx
from test_content_lane_review import careful, llm, make_desk          # noqa: F401  (llm is a fixture)
from seo_agent.content_lane import __main__ as cli
from seo_agent.content_lane import facts, release, templates

pytestmark = pytest.mark.skipif(shutil.which("pdftotext") is None, reason="pdftotext is not installed")

ROOT = Path(__file__).resolve().parents[1]
TWO = [d for d in fx.DEVICES if d["slug"] in ("axfm1", "axfm2")]         # two devices the documents tell apart
                                                                          # (the B twins of each are left out)
OTHER = "0" * 64


def words(seed, n=120):
    return [f"w{seed}x{i}" for i in range(n)]


def live(slugs):
    """Live pages that are different texts today."""
    return {"family": {slug: words(slug) for slug in slugs}, "siblings": []}


@pytest.fixture
def shop(tmp_path, cfg, llm):
    return make_desk(tmp_path, cfg, TWO)


def standing(shop, read_live=live, **rules):
    return release.standing(shop["family"], shop["registry"], shop["devices"], shop["sources"], read_live, rules or None)


def codes(state):
    return sorted({b[:2] for b in state["blockers"]})


def record(shop, content, decision="clear", **more):
    (shop["family"] / "review.json").write_text(json.dumps({"decision": decision, "content": content, "note": "",
                                                            "by": {"content_templates": {"provider": "deepseek", "model": "w"},
                                                                   "content_review_a": {"provider": "openai", "model": "r"},
                                                                   "content_review_b": {"provider": "openai", "model": "r"}}, **more}), encoding="utf-8")


def approve(shop, content, by="A. Engineer", on="2026-12-20"):
    lines = {"content": content, "approved_by": by, "approved_on": on}
    (shop["family"] / "approval.yaml").write_text("".join(f"{k}: {v}\n" for k, v in lines.items() if v is not None), encoding="utf-8")


@pytest.fixture
def ready(shop):
    """Every step done: reviewed and approved for the content as it is."""
    content = standing(shop)["content"]
    record(shop, content)
    approve(shop, content)
    return shop


# ----------------------------------------------------------------------------- the steps, one by one

def test_a_family_nobody_reviewed_or_approved_is_not_ready(shop):
    state = standing(shop)
    assert state["blockers"] == ["G6 no review on record",
                                 "G7 no person has approved this content: approval.yaml with content, approved_by and approved_on"]
    assert state["content"] == templates.content_sha(shop["rendered"])
    with pytest.raises(ValueError):
        release.export(state, {"path": "/fpga/{slug}"}, shop["family"] / "out")
    assert not (shop["family"] / "out").exists()


def test_when_every_step_is_done_nothing_stands_in_the_way(ready, tmp_path):
    state = standing(ready)
    assert state["blockers"] == []
    target = release.export(state, {"path": "/fpga/{slug}"}, tmp_path / "out", today=datetime.date(2026, 12, 21))
    data = json.loads(target.read_text(encoding="utf-8"))
    assert target.name == "acme-alpha-x.json" and list(data["pages"]) == ["/fpga/axfm1", "/fpga/axfm2"]
    assert data["pages"]["/fpga/axfm1"] == ready["rendered"]["devices"]["axfm1"]            # the pages as rendered, nothing added
    assert data["content"] == state["content"] and data["approved_by"] == "A. Engineer" and data["approved_on"] == "2026-12-20"
    assert data["exported_on"] == "2026-12-21" and set(data["reviewed_by"]) == {"content_review_a", "content_review_b"}
    assert [d["id"] for d in data["documents"]] == ["OV", "HB"] and all(len(d["digest"]) == 64 for d in data["documents"])
    # the family has no page of its own: what is family-level stays out, and the approver is told
    assert any("family-level content" in n and "not exported" in n for n in state["notes"])
    assert any("left out until a person confirms" in n for n in state["notes"])


def test_the_family_page_is_exported_once_the_family_has_one(ready, tmp_path):
    path = ready["family"] / "family.yaml"
    path.write_text(yaml.safe_dump({**fx.FAMILY, "family_page": "/series/acme-alpha-x"}), encoding="utf-8")
    state = standing(ready)
    assert state["blockers"] == [] and not any("family-level content" in n for n in state["notes"])
    data = json.loads(release.export(state, {"path": "/fpga/{slug}"}, tmp_path / "out").read_text(encoding="utf-8"))
    assert data["pages"]["/series/acme-alpha-x"] == ready["rendered"]["family"] and len(data["pages"]) == 3


def unregister(shop):
    reg = yaml.safe_load(shop["registry"].read_text(encoding="utf-8"))
    reg["documents"][0]["status"] = "proposed"
    shop["registry"].write_text(yaml.safe_dump(reg), encoding="utf-8")


def tamper_with_a_snapshot(shop):
    topic = next(p for p in sorted(shop["sources"].rglob("*.html")) if "3,800" in p.read_text(encoding="utf-8"))
    topic.write_text(topic.read_text(encoding="utf-8").replace("3,800", "3,900"), encoding="utf-8")


def edit_the_stored_table(shop):
    path = shop["family"] / "facts.json"
    table = facts.load(path)
    fact = next(f for f in table["facts"] if f["key"] == "res.alm" and f["device"] == "axfm1")
    fact["value"] += 100
    path.write_text(facts.dumps(table), encoding="utf-8")


def type_a_number(shop):
    template = copy.deepcopy(fx.TEMPLATE)
    template["blocks"][0]["items"][0]["p"][0]["text"] = "The {device} has {res.le_k} logic elements and 3,800 ALMs."
    (shop["family"] / "templates.json").write_text(json.dumps(template), encoding="utf-8")


STEPS = [
    (unregister, "G1 OV: a person has not registered this document yet"),
    (tamper_with_a_snapshot, "G1 OV: topic 'Maximum Resources' does not match its checksum"),
    (edit_the_stored_table, "G2 facts.json is not what the documents and confirmations give now (1 facts differ): write it again"),
    (lambda shop: (shop["family"] / "facts.json").unlink(), "G2 facts.json is missing: write the fact table"),
    (type_a_number, "G3 T4 resources/p1/s1: '3,800' is typed by hand and is not printed beside the facts shown here"),
    (lambda shop: (shop["family"] / "templates.json").unlink(), "G3 templates.json is missing"),
    (lambda shop: (shop["family"] / "review.json").unlink(), "G6 no review on record"),
    (lambda shop: record(shop, OTHER), "G6 the review on record is about other content"),
    (lambda shop: (shop["family"] / "review.json").write_text("{", encoding="utf-8"), "G6 review.json cannot be read as the record of a review"),
    (lambda shop: (shop["family"] / "approval.yaml").unlink(), "G7 no person has approved this content"),
    (lambda shop: approve(shop, OTHER), "G7 the approval on record is for other content"),
    (lambda shop: (shop["family"] / "approval.yaml").write_text("approved: yes\n", encoding="utf-8"), "G7 approval.yaml cannot be read as an approval"),
]


@pytest.mark.parametrize("undo, blocker", STEPS, ids=[b[:44].strip() for _, b in STEPS])
def test_one_step_undone_is_named_and_nothing_else(ready, undo, blocker):
    undo(ready)
    state = standing(ready)
    assert len(state["blockers"]) == 1 and state["blockers"][0].startswith(blocker), state["blockers"]


def test_a_list_cut_short_says_which_steps_were_not_reached(ready):
    """A document that cannot be read, or templates the rules refuse, end the list early: the records
    of the review and the approval are not looked at, and the reader is told so."""
    (ready["family"] / "review.json").unlink()
    (ready["family"] / "approval.yaml").unlink()
    type_a_number(ready)
    state = standing(ready)
    assert codes(state) == ["G3"] and state["content"] is None
    assert "G4 to G7 were not worked out: templates the rules refuse are not rendered" in state["notes"]
    tamper_with_a_snapshot(ready)
    state = standing(ready)
    assert codes(state) == ["G1"] and state["notes"] == ["G2 to G7 were not worked out: OV could not be read"]


@pytest.mark.parametrize("decision", ["vetoed", "unreviewed", None])
def test_only_a_clear_review_counts(ready, decision):
    record(ready, standing(ready)["content"], decision, note="vetoed again after the one rewrite the design allows")
    assert standing(ready)["blockers"] == [f"G6 the review on record ended as {decision!r}: vetoed again after the one rewrite the design allows"]


@pytest.mark.parametrize("by, on, blocker", [(None, "2026-12-20", "G7 the approval names no person"), ("  ", "2026-12-20", "G7 the approval names no person"),
                                             ("A. Engineer", None, "G7 the approval has no date (approved_on: YYYY-MM-DD)"),
                                             ("A. Engineer", "soon", "G7 the approval has no date (approved_on: YYYY-MM-DD)")])
def test_an_approval_names_a_person_and_a_day(ready, by, on, blocker):
    approve(ready, standing(ready)["content"], by, on)
    assert standing(ready)["blockers"] == [blocker]


# ----------------------------------------------------------------------------- a record counts for the exact content only

def test_one_word_changed_voids_the_review_and_the_approval(ready):
    template = copy.deepcopy(fx.TEMPLATE)
    template["blocks"][0]["items"][0]["p"][1]["text"] = "Read the row of the package you want to buy."         # 'intend' became 'want'
    (ready["family"] / "templates.json").write_text(json.dumps(template), encoding="utf-8")
    state = standing(ready)
    assert state["blockers"] == ["G6 the review on record is about other content: templates, facts or documents changed since, "
                                 "or it read templates.proposed.json", "G7 the approval on record is for other content"]


def test_a_review_of_proposed_templates_counts_once_they_are_in_place(ready):
    """The rewrite after a veto is reviewed as templates.proposed.json. Its review says nothing about templates.json."""
    proposed = copy.deepcopy(fx.TEMPLATE)
    del proposed["blocks"][0]["items"][0]["p"][1]
    after = templates.content_sha(templates.render(proposed, ready["table"]))
    record(ready, after, templates="templates.proposed.json")
    approve(ready, after)
    assert codes(standing(ready)) == ["G6", "G7"]
    (ready["family"] / "templates.json").write_text(json.dumps(proposed), encoding="utf-8")
    assert standing(ready)["blockers"] == []


def test_a_renderer_that_goes_wrong_is_caught_at_the_gate(ready, monkeypatch):
    real = templates.render

    def faulty(template, table, *args, **kwargs):
        out = real(template, table, *args, **kwargs)
        block = out["devices"]["axfm1"]["blocks"][0]
        block["items"][0]["p"][0] = block["items"][0]["p"][0].replace("3,800", "3,900")
        return out
    monkeypatch.setattr(templates, "render", faulty)
    state = standing(ready)
    assert any(b.startswith("G4 P9") or b.startswith("G4 P4") for b in state["blockers"]), state["blockers"]
    assert {"G6", "G7"} <= set(codes(state))                     # and what was reviewed and approved is not what would go out


# ----------------------------------------------------------------------------- the rollout dry-run at the gate

def test_twin_pages_stop_the_family_at_the_gate(tmp_path, cfg):
    desk = make_desk(tmp_path, cfg)                              # four devices; B and F differ in one fact nobody confirmed
    content = standing(desk)["content"]
    record(desk, content)
    approve(desk, content)
    assert standing(desk)["blockers"] == [
        "G5 axbm1 and axfm1: every device-level fact is the same, the two pages would carry the same content",
        "G5 axbm2 and axfm2: every device-level fact is the same, the two pages would carry the same content"]


def test_the_blocks_have_to_be_measured_on_the_live_pages(ready):
    assert standing(ready, read_live=None)["blockers"] == ["G5 the new blocks have not been measured on the live pages"]
    one_missing = lambda slugs: {"family": {"axfm1": words("a")}, "siblings": []}
    assert standing(ready, read_live=one_missing)["blockers"] == ["G5 the live page of axfm2 could not be read, so the blocks were not measured on it"]
    same_today = lambda slugs: {"family": {slug: words("same", 2000) for slug in slugs}, "siblings": []}
    state = standing(ready, read_live=same_today)
    assert state["blockers"] == [] and len(state["notes"]) >= 1
    assert any(n.startswith("on the live pages: axfm1 and axfm2: 1.00 alike today") for n in state["notes"])    # the approver sees it


def test_the_threshold_of_the_dry_run_is_the_configured_one(ready):
    assert standing(ready, near_duplicate_similarity=0.0)["blockers"][0].startswith("G5 axfm1 and axfm2: the pages are")


# ----------------------------------------------------------------------------- the commands

def test_status_review_approval_export(shop, llm, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "live_words", lambda slugs, config: ({slug: words(slug) for slug in slugs}, None))
    assert shop["run"]("status", str(shop["family"])) == 1
    out = capsys.readouterr().out
    assert "stands in the way: 3" in out and "G5 the new blocks have not been measured" in out and "G6 no review" in out and "G7 no person" in out
    assert shop["run"]("export", str(shop["family"]), "--out", str(tmp_path / "out")) == 1
    assert "nothing was exported" in capsys.readouterr().out and not (tmp_path / "out").exists()
    # the two reviews (scripted), then a person's approval for the number the status prints
    llm.replies["flagship"] = [careful(shop)] * 2
    assert shop["run"]("review", str(shop["family"])) == 0
    assert shop["run"]("status", str(shop["family"]), "--live") == 1
    out = capsys.readouterr().out
    content = next(line.split()[1] for line in out.splitlines() if line.startswith("content "))
    assert "stands in the way: 1" in out and content == templates.content_sha(shop["rendered"])
    approve(shop, content)
    assert shop["run"]("status", str(shop["family"]), "--live") == 0
    assert shop["run"]("export", str(shop["family"]), "--out", str(tmp_path / "out")) == 0
    out = capsys.readouterr().out
    assert "2 pages" in out and "a person's step" in out
    data = json.loads((tmp_path / "out" / "acme-alpha-x.json").read_text(encoding="utf-8"))
    assert list(data["pages"]) == ["/fpga/axfm1", "/fpga/axfm2"] and data["reviewed_by"]["content_review_a"]["provider"] == "openai"


# ----------------------------------------------------------------------------- the committed family: Cyclone V E

@pytest.mark.skipif(not (ROOT / "data" / "sources" / "CV-51001").exists(), reason="the manufacturer's documents are not in the repository")
def test_cyclone_v_e_is_held_back_by_exactly_what_is_known_to_be_open():
    page_types = yaml.safe_load((ROOT / "content" / "registry" / "page_types.yaml").read_text(encoding="utf-8"))["page_types"]
    state = release.standing(ROOT / "content" / "families" / "altera-cyclone-v-e", ROOT / "content" / "registry" / "sources.yaml",
                             ROOT.parent / "src" / "data" / "fpga-base-devices.js", ROOT / "data" / "sources",
                             page_type=next(p for p in page_types if p["name"] == "fpga_device"))
    kinds = [b.split(":")[0] if b.startswith("G1") else b[:2] for b in state["blockers"]]
    assert kinds == ["G1 CV-51001", "G1 CV-5V2"] + ["G5"] * 6 + ["G6", "G7"]
    # the five B/F pairs are kept as two pages by decision (decisions.yaml), and stay stopped until a
    # person has confirmed the one thing the documents print about both that differs
    assert sum("kept as two pages by decision, but nothing a page may state differs" in b for b in state["blockers"]) == 5
    with pytest.raises(ValueError):
        release.export(state, {"path": "/fpga/{slug}"}, ROOT / "data" / "never")
    assert not (ROOT / "data" / "never").exists()
