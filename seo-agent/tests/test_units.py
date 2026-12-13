import json
from types import SimpleNamespace

import pytest

from seo_agent import tasks
from seo_agent.config import url_key
from seo_agent.content import jaccard, own_word_counts, shingles
from seo_agent.detect import search
from seo_agent.detect.technical import _noindex
from seo_agent.llm import BudgetExceeded, Router
from seo_agent.parse import parse, similarity, sketch

BASE = "https://fpgacenter.com"


# ---------- URL identity ----------

@pytest.mark.parametrize("a, b", [
    (BASE, BASE + "/"),                                                    # root slash
    ("HTTPS://FPGAcenter.com:443/x", BASE + "/x"),                          # case, default port
    (BASE + "/product/ti/REG101NA-2.5%2f250", BASE + "/product/ti/REG101NA-2.5%2F250"),
    (BASE + "/product/nxp/74HCT221DB,118", BASE + "/product/nxp/74HCT221DB%2C118"),
    (BASE + "/product/micron/MT61%20N:C", BASE + "/product/micron/MT61%20N%3AC"),
    (BASE + "/product/x/V3021+", BASE + "/product/x/V3021%2B"),
    (BASE + "/x#section", BASE + "/x"),
    (BASE + "/%7Euser", BASE + "/~user"),
])
def test_same_page_spelled_two_ways(a, b):
    assert url_key(a) == url_key(b)


@pytest.mark.parametrize("a, b", [
    (BASE + "/product/ti/A%2FB", BASE + "/product/ti/A/B"),                # an escaped slash is not a path separator
    (BASE + "/x", BASE + "/x/"),
    (BASE + "/x", BASE + "/X"),
    (BASE + "/x", BASE + "/x?page=2"),
    (BASE + "/x", "http://fpgacenter.com/x"),
    (BASE + "/x", "https://www.fpgacenter.com/x"),
])
def test_different_pages_stay_different(a, b):
    assert url_key(a) != url_key(b)


def test_url_key_is_stable_on_every_sitemap_spelling():
    for url in [BASE + "/product/nxp-semiconductors/74LVCH32374AEC%2FG%3B5", BASE + "/product/prolabs/MEM-594-12GB%3D-C",
                BASE + "/product/winbond-electronics/W25X20VSNIG%20T%26R", BASE + "/product/linear-technology/LTC2844CG%23PBF"]:
        assert url_key(url) == url and url_key(url_key(url)) == url


# ---------- parsing ----------

def test_parse_extracts_signals():
    html = """<html><head><title> Part  X </title><meta name="description" content="Desc">
      <link rel="canonical" href="https://fpgacenter.com/p"><meta name="robots" content="max-snippet:-1">
      <meta name="googlebot" content="noindex">
      <script type="application/ld+json">{"@graph":[{"@type":"WebPage","mainEntity":{"@type":["Table","Thing"]}}]}</script>
      <script type="application/ld+json">{broken</script>
      </head><body><nav>menu words here</nav><main><h1>Part
        X</h1><svg><title>icon</title></svg><img src="a.png"><img src="b.png" alt="b">
      <a href="/a">a</a><a href="https://fpgacenter.com/b#x">b</a><a href="https://other.com/c">c</a>
      <p>one two three four five six</p><script>ignored()</script></main></body></html>"""
    p = parse(html, BASE + "/p")
    assert (p["title"], p["description"], p["robots"]) == ("Part X", "Desc", "max-snippet:-1, noindex")
    assert (p["canonical"], p["canonical_count"], p["canonical_in_body"]) == (BASE + "/p", 1, 0)
    assert p["h1"] == ["Part X"] and p["jsonld"] == ["Table", "Thing", "WebPage"] and p["jsonld_errors"] == 1
    assert (p["internal_links"], p["images"], p["images_no_alt"]) == (2, 2, 1)
    assert p["word_count"] == 11 and p["text"] == "part x a b c one two three four five six"


@pytest.mark.parametrize("robots, blocked", [
    ("noindex", True), ("NOINDEX, follow", True), ("none", True), ("index, follow", False), (None, False),
    ("max-image-preview:large", False), ("googlebot: noindex", True), ("nonexistent-directive", False),
])
def test_noindex_directive(robots, blocked):
    assert _noindex({"robots": robots}) is blocked


def test_sketch_estimates_true_overlap():
    base = [f"w{i}" for i in range(2000)]
    for changed in (0, 100, 400, 1000):
        other = base[:2000 - changed] + [f"x{i}" for i in range(changed)]
        exact = jaccard(shingles(base), shingles(other))
        assert abs(similarity(set(sketch(base)), set(sketch(other))) - exact) < 0.1
    assert similarity(set(sketch(base)), set(sketch([f"y{i}" for i in range(2000)]))) == 0.0


def test_own_words_subtracts_the_shared_template():
    template = [f"tpl{i}" for i in range(50)]
    pages = {f"u{n}": [f"p{n}w{i}" for i in range(100 + n)] + template for n in range(30)}
    own = own_word_counts(pages, min_pages=20, share=0.3)
    assert own == {f"u{n}": 100 + n for n in range(30)}
    few = dict(list(pages.items())[:5])
    assert own_word_counts(few, min_pages=20, share=0.3) == {u: len(w) for u, w in few.items()}   # too few to tell


# ---------- search detectors ----------

def gsc_rows(conn, pages=(), queries=()):
    # a real pull always stores page rows alongside the page x query rows
    conn.executemany("INSERT INTO gsc_page VALUES (1,?,?,?,?,?)", list(pages) or [("cur", BASE + "/", 0, 1, 1.0)])
    conn.executemany("INSERT INTO gsc_page_query VALUES (1,?,?,?,?,?)", queries)
    return {}


def by_detector(findings):
    out = {}
    for f in findings:
        out.setdefault(f.detector, []).append(f)
    return out


def test_decay_is_judged_against_the_site_trend(cfg, conn):
    # the whole site halved (say, a holiday week); only /drop fell much further than that
    gsc_rows(conn, pages=[("prev", BASE + f"/blog/p{i}", 100, 2000, 4.0) for i in range(10)]
             + [("cur", BASE + f"/blog/p{i}", 50, 1000, 4.0) for i in range(10)]
             + [("prev", BASE + "/blog/drop", 100, 2000, 4.0), ("cur", BASE + "/blog/drop", 10, 400, 9.0)])
    found = by_detector(search.detect(cfg, conn))
    assert [f.url for f in found["decaying"]] == [BASE + "/blog/drop"]
    e = found["decaying"][0].evidence
    assert e["site_trend"] == pytest.approx(510 / 1100, abs=0.01) and found["decaying"][0].impact == pytest.approx(36.4, abs=0.1)


def test_low_ctr_expectation_is_built_per_query(cfg, conn):
    gsc_rows(conn, queries=[
        (BASE + "/a", "q1", 2, 600, 2.0),                                   # 2nd place, expected ~90 clicks, got 2
        (BASE + "/b", "q2", 90, 300, 1.0), (BASE + "/b", "q3", 0, 5000, 45.0),   # fine on q2; q3 is on page five
        (BASE + "/c", "q4", 1, 100, 3.0)])                                  # too few impressions to judge
    found = by_detector(search.detect(cfg, conn))
    assert [f.url for f in found["low_ctr"]] == [BASE + "/a"]
    assert found["low_ctr"][0].impact == pytest.approx(600 * 0.15 - 2)
    # judged against generic click-through rates, so it is a hint rather than a measured fact
    assert found["low_ctr"][0].basis == "heuristic" and "通用" in found["low_ctr"][0].evidence["benchmark"]


def test_low_ctr_is_a_fact_once_the_site_has_its_own_benchmark(cfg, conn):
    typical = [(BASE + f"/p{i}", f"query {i}", 20, 100, 2.0) for i in range(30)]       # this site: 20% at position 2
    gsc_rows(conn, queries=typical + [(BASE + "/a", "q1", 2, 600, 2.0)])
    low = by_detector(search.detect(cfg, conn))["low_ctr"]
    assert [(f.url, f.basis, f.severity) for f in low] == [(BASE + "/a", "fact", "high")]
    assert low[0].evidence["expected_clicks"] == pytest.approx(600 * (602 / 3600), abs=0.1)


def test_striking_distance_and_cannibalization(cfg, conn):
    gsc_rows(conn, queries=[
        (BASE + "/blog/near", "spartan 6 obsolete", 1, 400, 11.2), (BASE + "/blog/near", "few impressions", 0, 10, 12.0),
        (BASE + "/blog/a", "fifo memory", 20, 300, 6.0), (BASE + "/blog/b", "fifo memory", 15, 200, 7.0),
        (BASE + "/blog/c", "fifo memory", 0, 20, 30.0)])
    found = by_detector(search.detect(cfg, conn))
    assert [(f.url, f.impact) for f in found["striking_distance"]] == [(BASE + "/blog/near", pytest.approx(400 * 0.05 - 1))]
    assert [(f.url, f.affected) for f in found["cannibalization"]] == [("fifo memory", 2)]


def test_ctr_curve_uses_site_data_and_ignores_brand_queries():
    rows = [{"query": "fpgacenter", "position": 1.0, "clicks": 900, "impressions": 1000},
            {"query": "epm1270", "position": 1.2, "clicks": 100, "impressions": 2000},
            {"query": "rare", "position": 3.0, "clicks": 50, "impressions": 100}]
    curve = search.ctr_curve(rows, brand="fpgacenter")
    assert curve[1] == 0.05                    # measured on this site, brand query excluded
    assert curve[3] == search.GENERIC_CTR[3]   # too little data at position 3: generic value kept


# ---------- model router ----------

class FakeProvider:
    """Stands in for the SDK client; replies are popped from a per-model queue."""

    def __init__(self, replies, calls):
        self.replies, self.calls = replies, calls
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, model, messages, **kwargs):
        self.calls.append((model, kwargs))
        reply = self.replies[model].pop(0)
        if isinstance(reply, Exception):
            raise reply
        usage = SimpleNamespace(prompt_tokens=1000, completion_tokens=100, prompt_cache_hit_tokens=400)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))], usage=usage)


@pytest.fixture
def router(cfg, conn, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    cfg["llm"]["tiers"]["L3"]["model"] = "flagship"
    cfg["llm"]["prices"] = {"deepseek-chat": {"in": 1.0, "cached_in": 0.1, "out": 2.0}}
    replies, calls = {}, []
    r = Router(cfg, conn, run_id=1, client_factory=lambda base_url, key: FakeProvider(replies, calls))
    r.replies, r.calls = replies, calls
    return r


def test_router_uses_cheap_tier_and_never_pays_twice_for_the_same_input(router, conn):
    router.replies["deepseek-chat"] = ['{"a": 1}']
    assert router.call("query_intent", "sys", "user") == {"a": 1}
    assert router.call("query_intent", "sys", "user") == {"a": 1}
    assert len(router.calls) == 1
    rows = [tuple(r) for r in conn.execute("SELECT cache_hit, cost_usd FROM llm_calls ORDER BY rowid")]
    assert rows == [(0, pytest.approx((600 * 1.0 + 400 * 0.1 + 100 * 2.0) / 1e6)), (1, 0.0)]


def test_router_escalates_after_failed_validation(router):
    router.replies["deepseek-chat"] = ["not json", '{"ok": false}']
    router.replies["deepseek-reasoner"] = ['{"ok": true}']
    assert router.call("query_intent", "sys", "user", lambda r: None if r["ok"] else "rejected") == {"ok": True}
    assert [c[0] for c in router.calls] == ["deepseek-chat", "deepseek-chat", "deepseek-reasoner"]


def test_router_skips_tiers_without_a_key_or_model(router, monkeypatch):
    router.replies["deepseek-reasoner"] = ["brief"]
    monkeypatch.delenv("OPENAI_API_KEY")
    assert router.call("weekly_brief", "sys", "user") == "brief"
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    assert not router.available("weekly_brief")
    with pytest.raises(RuntimeError):
        router.call("weekly_brief", "sys", "another input")


def test_router_stops_at_the_daily_budget(router):
    router.cfg["daily_budget_usd"] = 0.0008
    router.replies["deepseek-chat"] = ['{"n": 1}', '{"n": 2}']
    router.call("query_intent", "sys", "first")                           # costs $0.00084
    with pytest.raises(BudgetExceeded):
        router.call("query_intent", "sys", "second")
    assert len(router.calls) == 1


def test_router_token_cap_applies_when_prices_are_not_configured(router):
    router.cfg["prices"], router.cfg["daily_token_cap"] = {}, 1000
    router.replies["deepseek-chat"] = ['{"n": 1}', '{"n": 2}']
    router.call("query_intent", "sys", "first")                           # 1,100 tokens, cost unknown
    with pytest.raises(BudgetExceeded):
        router.call("query_intent", "sys", "second")


# ---------- model tasks ----------

@pytest.mark.parametrize("query, is_part", [
    ("epm1270gt144c4", True), ("epm1270gt144c4 datasheet", True), ("xc7z020", True), ("buy xc7z020 fpga", True),
    ("rs485 transceiver", False), ("aec-q100 grade 1", False), ("stm32", False), ("what is a cpld", False),
    ("xc7", False), ("fpga 2024 price", False),
])
def test_part_number_rule(query, is_part):
    parts = sorted(["epm1270gt144c4", "xc7z020-1clg400c", "rs-485x", "stm32g474vet6tr"])
    assert (tasks._is_part_number(query, parts) or any(tasks._is_part_number(t, parts) for t in query.split())) is is_part


def test_urls_are_extracted_cleanly_from_chinese_text():
    text = f"先看 {BASE}/blog/a:排名第 11 位;再看({BASE}/product/x/A%2FB)。另见 {BASE}/c."
    assert tasks._urls(text) == [BASE + "/blog/a", BASE + "/product/x/A%2FB", BASE + "/c"]


def test_brief_must_not_mention_pages_that_are_not_in_the_findings(conn, router):
    conn.execute("INSERT INTO findings VALUES (1,'f','title_missing','technical','fact','page','blog',?,'high','缺少 title','','data',1,30,'{}')",
                 (BASE + "/blog/bad",))
    router.replies["flagship"] = [f"先修 {BASE}/blog/invented。", f"先修 {BASE}/blog/bad。"]
    assert tasks.weekly_brief(conn, router, 1) == f"先修 {BASE}/blog/bad。"
    assert len(router.calls) == 2
