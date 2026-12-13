"""Search Console and model calls through the real client libraries, against local servers."""
import json

import pytest

from conftest import found, point_at, run
from fakeservices import FakeGoogle, FakeLLM, discovery_method
from fakesite import FakeSite
from seo_agent import db as dbm, gsc
from seo_agent.llm import Router

PROPERTY = "sc-domain:fakesite.test"


def test_the_endpoints_we_call_exist_in_googles_api_description():
    assert discovery_method("POST", "/webmasters/v3/sites/sc-domain%3Ax.com/searchAnalytics/query")["id"] == "webmasters.searchanalytics.query"
    assert discovery_method("POST", "/v1/urlInspection/index:inspect")["id"] == "searchconsole.urlInspection.index.inspect"
    assert discovery_method("POST", "/webmasters/v3/sites/x/searchAnalytics") is None
    scopes = discovery_method("POST", "/v1/urlInspection/index:inspect")["scopes"]
    assert gsc.SCOPE in scopes                                             # read-only scope is enough for both calls
    assert gsc.SCOPE in discovery_method("POST", "/webmasters/v3/sites/x/searchAnalytics/query")["scopes"]


@pytest.fixture
def site():
    """40 products (some with awkward characters in the URL), a few blog posts."""
    s = FakeSite()
    for i in range(38):
        s.page(f"/product/acme/P{i}")
    s.page("/product/acme/X%2CY")
    s.page("/product/acme/A%2FB")
    for i in range(6):
        s.page(f"/blog/post{i}", sitemap="b", jsonld=("BreadcrumbList", "TechArticle"))
    yield s
    s.close()


def google_for(site):
    b = site.base
    cur, prev = (str(d[0]) for d in gsc.windows().values())

    def rows(dimensions, start):
        if dimensions == ("page",):
            if start == cur:
                # Search Console spells this URL with a bare comma; the sitemap escapes it
                return [((b + "/product/acme/X,Y",), 40, 1000, 3.0), ((b + "/blog/post0",), 5, 100, 6.0),
                        ((b + "/blog/post1",), 30, 900, 4.0)]
            return [((b + "/blog/post0",), 60, 900, 4.0), ((b + "/blog/post1",), 30, 900, 4.0)]
        if dimensions == ("page", "query"):
            return [((b + "/product/acme/X,Y", "x,y datasheet"), 2, 600, 2.0),          # ranks 2nd, almost no clicks
                    ((b + "/blog/post2", "obsolete widget sourcing"), 1, 400, 11.0),    # page two
                    ((b + "/blog/post3", "widget guide"), 12, 300, 5.0), ((b + "/blog/post4", "widget guide"), 6, 250, 7.0),
                    ((b + "/blog/post1", "fakesite"), 28, 60, 1.0)]
        return [((), 100, 5000, 5.0)]                                                   # site totals

    def status(url):
        number = url.rsplit("P", 1)[-1]
        if "/blog/" in url:
            return {"verdict": "PASS", "coverageState": "Submitted and indexed", "googleCanonical": url, "userCanonical": url}
        if url.endswith("X%2CY"):                       # indexed; Google reports the canonical with a bare comma
            return {"verdict": "PASS", "coverageState": "Submitted and indexed", "googleCanonical": b + "/product/acme/X,Y"}
        if url.endswith("A%2FB"):                       # indexed, but folded into another page
            return {"verdict": "PASS", "coverageState": "Submitted and indexed", "googleCanonical": b + "/product/acme/P1"}
        if number.isdigit() and int(number) % 4 == 0:
            return {"verdict": "NEUTRAL", "coverageState": "Crawled - currently not indexed", "pageFetchState": "SUCCESSFUL"}
        if number.isdigit() and int(number) % 4 == 1:
            return {"verdict": "NEUTRAL", "coverageState": "Duplicate without user-selected canonical"}
        return {"verdict": "PASS", "coverageState": "Submitted and indexed", "googleCanonical": url, "userCanonical": url}

    return FakeGoogle(PROPERTY, rows, status)


def aim(cfg, site, google, tmp_path, monkeypatch):
    cfg = point_at(cfg, site)
    cfg["gsc"].update(api_base=google.base, property=PROPERTY, inspect_per_run=200)
    monkeypatch.setenv("GSC_SERVICE_ACCOUNT_JSON", str(google.service_account_file(tmp_path)))
    return cfg


def test_search_console_end_to_end_with_real_google_auth(cfg, site, tmp_path, monkeypatch, no_sleep):
    google = google_for(site)
    try:
        conn, run_id = run(aim(cfg, site, google, tmp_path, monkeypatch), "sitemap,crawl,gsc,detect,report")
    finally:
        google.close()

    # authentication: a signed service-account assertion asking for the read-only scope
    assert len(google.token_requests) == 1
    token = google.token_requests[0]
    assert token["grant_type"] == "urn:ietf:params:oauth:grant-type:jwt-bearer"
    assert (token["iss"], token["scope"]) == ("seo-agent@test.iam.gserviceaccount.com", gsc.SCOPE)

    # requests: page totals for both windows, page x query, site totals, then inspections
    analytics = [r[2] for r in google.requests if r[0] == "webmasters.searchanalytics.query"]
    assert [tuple(a["dimensions"]) for a in analytics] == [("page",), ("page",), ("page", "query"), ()]
    assert all(a["rowLimit"] == 25000 and a["startRow"] == 0 for a in analytics)
    inspected = [r[2]["inspectionUrl"] for r in google.requests if r[0] == "searchconsole.urlInspection.index.inspect"]
    assert sorted(inspected) == sorted(site.base + p for paths in site.sitemaps.values() for p in paths)

    f = {r["detector"]: r for r in conn.execute("SELECT * FROM findings WHERE run_id=? AND kind='search'", (run_id,))}
    got = {(r["detector"], r["url"].replace(site.base, "") or "/") for r in conn.execute(
        "SELECT detector, url FROM findings WHERE run_id=? AND kind='search'", (run_id,))}
    assert got == {("low_ctr", "/product/acme/X%2CY"), ("striking_distance", "/blog/post2"), ("decaying", "/blog/post0"),
                   ("cannibalization", "widget guide"), ("not_indexed", "/"), ("google_canonical_differs", "/product/acme/A%2FB")}
    assert conn.execute("SELECT COUNT(*) FROM findings WHERE run_id=? AND kind='search'", (run_id,)).fetchone()[0] == 6

    # the comma-spelled URL from Search Console was matched to the escaped sitemap URL
    assert f["low_ctr"]["page_type"] == "product"
    e = json.loads(f["not_indexed"]["evidence"])
    assert (f["not_indexed"]["page_type"], e["inspected"], e["not_indexed"], e["estimated"]) == ("product", 40, 20, False)
    assert e["reasons"] == {"Crawled - currently not indexed": 10, "Duplicate without user-selected canonical": 10}
    decay = json.loads(f["decaying"]["evidence"])
    assert (decay["clicks_prev"], decay["clicks_now"]) == (60, 5)
    assert dbm.get_meta(conn, "gsc_click_coverage") == 0.75 and dbm.get_meta(conn, "gsc_truncated") == []
    report = (cfg.path("report_dir") / "latest.md").read_text(encoding="utf-8")
    assert "已接入" in report and "覆盖了全站点击的 75%" in report and "随机抽查 40 页,20 页未索引" in report


def test_pagination_and_row_cap_are_reported(cfg, conn):
    import requests
    many = [((f"https://x.example/p/{i}",), 1, 10, 5.0) for i in range(60000)]
    google = FakeGoogle(PROPERTY, lambda dims, start: many if dims == ("page",) else [((), 60000, 1, 1.0)], lambda u: {})
    sess = requests.Session()
    sess.headers["Authorization"] = f"Bearer {google.token}"
    cfg["gsc"].update(api_base=google.base, property=PROPERTY)
    try:
        rows, cut = gsc.query(sess, cfg, "2026-11-01", "2026-11-28", ["page"])
        assert (len(rows), cut) == (60000, False)
        assert [r[2]["startRow"] for r in google.requests] == [0, 25000, 50000]
        cfg["gsc"]["max_rows"] = 30000
        rows, cut = gsc.query(sess, cfg, "2026-11-01", "2026-11-28", ["page"])
        assert (len(rows), cut) == (30000, True)                       # hit the cap: the caller is told
        cfg["gsc"]["property"] = "sc-domain:someone-else.test"
        with pytest.raises(requests.HTTPError):
            gsc.query(sess, cfg, "2026-11-01", "2026-11-28", ["page"])  # no permission is an error, not "no data"
    finally:
        google.close()


def test_inspection_stops_cleanly_when_quota_runs_out(cfg, site, tmp_path, monkeypatch, no_sleep):
    google = google_for(site)
    google.inspect_quota = 5
    try:
        conn, run_id = run(aim(cfg, site, google, tmp_path, monkeypatch), "sitemap,gsc,detect")
    finally:
        google.close()
    assert conn.execute("SELECT COUNT(*) FROM inspections").fetchone()[0] == 5


# ---------------------------------------------------------------------------------------------

@pytest.fixture
def llm(cfg, monkeypatch):
    server = FakeLLM()
    cfg["llm"]["providers"]["deepseek"]["base_url"] = server.base + "/deepseek"
    cfg["llm"]["providers"]["openai"]["base_url"] = server.base + "/openai/v1"
    cfg["llm"]["tiers"]["L3"]["model"] = "flagship"
    cfg["llm"]["prices"] = {"deepseek-chat": {"in": 1.0, "cached_in": 0.1, "out": 2.0},
                            "flagship": {"in": 10.0, "cached_in": 1.0, "out": 30.0}}
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-deepseek-test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-test")
    yield server
    server.close()


def test_real_sdk_talks_to_both_vendors_correctly(cfg, conn, llm):
    router = Router(cfg, conn, run_id=1)
    llm.replies["deepseek-chat"] = ['{"results": {"q": "informational"}}']
    llm.replies["flagship"] = ["本周要点"]
    assert router.call("query_intent", "system text", "user text") == {"results": {"q": "informational"}}
    assert router.call("weekly_brief", "system text", "user text") == "本周要点"

    cheap, strong = llm.requests
    assert (cheap["path"], cheap["auth"], cheap["model"]) == ("/deepseek/chat/completions", "Bearer sk-deepseek-test", "deepseek-chat")
    assert cheap["response_format"] == {"type": "json_object"} and cheap["max_tokens"] == 4000
    assert [m["role"] for m in cheap["messages"]] == ["system", "user"]
    assert (strong["path"], strong["auth"], strong["model"]) == ("/openai/v1/chat/completions", "Bearer sk-openai-test", "flagship")
    assert strong["max_completion_tokens"] == 2000 and "max_tokens" not in strong and "response_format" not in strong

    ledger = [tuple(r) for r in conn.execute("SELECT model, prompt_tokens, cached_tokens, completion_tokens, cost_usd FROM llm_calls")]
    assert ledger[0] == ("deepseek-chat", 1200, 1000, 150, pytest.approx((200 * 1.0 + 1000 * 0.1 + 150 * 2.0) / 1e6))
    assert ledger[1] == ("flagship", 1200, 1024, 150, pytest.approx((176 * 10.0 + 1024 * 1.0 + 150 * 30.0) / 1e6))


def test_vendor_errors_fall_through_to_the_next_tier(cfg, conn, llm):
    router = Router(cfg, conn, run_id=1)
    llm.replies["flagship"] = [400]                                    # e.g. a model id the account cannot use
    llm.replies["deepseek-reasoner"] = ["来自备用模型的要点"]
    assert router.call("weekly_brief", "system", "user") == "来自备用模型的要点"
    assert [r["model"] for r in llm.requests] == ["flagship", "deepseek-reasoner"]
    assert [tuple(r) for r in conn.execute("SELECT model, ok FROM llm_calls")] == [("flagship", 0), ("deepseek-reasoner", 1)]


def test_whole_pipeline_with_site_search_console_and_models(cfg, site, llm, tmp_path, monkeypatch, no_sleep):
    google = google_for(site)
    llm.replies["deepseek-chat"] = [json.dumps({"results": {
        "obsolete widget sourcing": "commercial", "widget guide": "informational"}})]
    llm.replies["flagship"] = [f"先处理 {site.base}/blog/post-that-does-not-exist",        # invents a URL: rejected
                               f"本周最重要的是 {site.base}/blog/post2:排名第 11 位,有 400 次曝光。"]
    try:
        conn, run_id = run(aim(cfg, site, google, tmp_path, monkeypatch), "sitemap,crawl,gsc,detect,llm,report")
    finally:
        google.close()
    intents = {r["query"]: (r["intent"], r["source"]) for r in conn.execute("SELECT * FROM query_intent")}
    # "x,y" is a part number in the catalogue and "fakesite" is the brand: neither costs a token
    assert intents == {"fakesite": ("navigational", "rule"), "x,y datasheet": ("part_number", "rule"),
                       "obsolete widget sourcing": ("commercial", "llm"), "widget guide": ("informational", "llm")}
    assert [r["model"] for r in llm.requests] == ["deepseek-chat", "flagship", "flagship"]
    sent = json.loads(llm.requests[1]["messages"][1]["content"])
    assert {f["title"] for f in sent} >= {"排名在第 2 页附近,推一把就能进前 5"} and all("evidence" in f for f in sent)
    report = (cfg.path("report_dir") / "latest.md").read_text(encoding="utf-8")
    assert "本周最重要的是" in report and "post-that-does-not-exist" not in report
    assert "曝光按查询意图分布" in report and "| weekly_brief | flagship | 2 |" in report
