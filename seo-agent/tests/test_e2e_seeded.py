"""Full pipeline runs against a site whose defects are known in advance."""
import json

import pytest

from fakesite import FakeSite, body_words, seeded_site
from conftest import found, point_at, run
from seo_agent import db as dbm
from seo_agent.detect import wilson


@pytest.fixture
def site():
    s = seeded_site()
    yield s
    s.close()


def test_finds_every_planted_defect_and_nothing_else(cfg, site, no_sleep):
    conn, run_id = run(point_at(cfg, site, slow_ttfb_ms=150), "sitemap,crawl,detect,report")
    got = found(conn, run_id, site.base)
    assert got - site.expected == set(), "reported something that is not a defect"
    assert site.expected - got == set(), "missed a planted defect"

    basis = dict(conn.execute("SELECT detector, basis FROM findings WHERE run_id=?", (run_id,)).fetchall())
    assert {d for d, b in basis.items() if b == "heuristic"} == {
        "title_too_long", "title_too_short", "description_too_long", "description_too_short",
        "slow_ttfb", "thin_outlier", "near_duplicate"}

    urls = conn.execute("SELECT COUNT(*), COUNT(DISTINCT key) FROM urls").fetchone()
    assert urls[0] == urls[1] == sum(len(set(v)) for v in site.sitemaps.values())      # gzip + index + duplicate entry
    throttled = [r[0] for r in conn.execute("SELECT url FROM pages WHERE error='throttled'")]
    assert throttled == [site.base + "/product/acme/throttle-always"]
    twins = json.loads(conn.execute("SELECT evidence FROM findings WHERE detector='near_duplicate'").fetchone()[0])
    assert [u.rsplit("/", 1)[-1] for u in twins["urls"]] == ["twin-a", "twin-b"] and twins["text_overlap"] >= 0.8
    report = (cfg.path("report_dir") / "latest.md").read_text(encoding="utf-8")
    assert "## 确定的问题" in report and "## 待验证的假设" in report and "未接入" in report


def test_second_run_reports_what_changed(cfg, site, no_sleep):
    cfg = point_at(cfg, site, slow_ttfb_ms=150)
    run(cfg, "sitemap,crawl,detect")
    P = "/product/acme/"
    site.page(P + "P5", sitemap=None, robots="noindex")                        # was indexable
    site.page(P + "P6", sitemap=None, title="A brand new title for this widget | FakeSite")
    removed, site.sitemaps["a"] = site.sitemaps["a"][30:40], site.sitemaps["a"][:30] + site.sitemaps["a"][40:]
    conn, run_id = run(cfg, "sitemap,crawl,detect,report")

    new = found(conn, run_id, site.base) - site.expected
    assert new == {("changed_since_last_run", P + "P5"), ("noindex_in_sitemap", P + "P5"),
                   ("changed_since_last_run", P + "P6"), ("sitemap_churn", "/")}
    severity = dict(conn.execute("SELECT url, severity FROM findings WHERE run_id=? AND detector='changed_since_last_run'", (run_id,)))
    assert severity == {site.base + P + "P5": "critical", site.base + P + "P6": "medium"}
    churn = json.loads(conn.execute("SELECT evidence FROM findings WHERE run_id=? AND detector='sitemap_churn'", (run_id,)).fetchone()[0])
    assert (churn["added"], churn["removed"]) == (0, len(removed))
    crawled = {r[0] for r in conn.execute("SELECT url FROM pages WHERE run_id=?", (run_id,))}
    assert not crawled & {site.base + p for p in removed}                      # pages no longer listed are not crawled
    report = (cfg.path("report_dir") / "latest.md").read_text(encoding="utf-8")
    assert report.count("🆕") == 4


def test_broken_sitemap_does_not_corrupt_the_url_list(cfg, site, no_sleep):
    cfg = point_at(cfg, site)
    conn, _ = run(cfg, "sitemap,crawl,detect")
    before = conn.execute("SELECT url, first_seen, last_seen FROM urls ORDER BY url").fetchall()
    live = dbm.get_meta(conn, "sitemap_run")
    site.route("/sm-b.xml", lambda n: (500, {}, "boom", 0))                    # second child sitemap fails
    conn, run_id = run(cfg, "sitemap,crawl,detect")
    assert conn.execute("SELECT url, first_seen, last_seen FROM urls ORDER BY url").fetchall() == before
    assert dbm.get_meta(conn, "sitemap_run") == live
    assert not conn.execute("SELECT 1 FROM findings WHERE run_id=? AND detector='sitemap_churn'", (run_id,)).fetchone()
    assert conn.execute("SELECT COUNT(*) FROM pages WHERE run_id=?", (run_id,)).fetchone()[0] == len(before)


def test_sampled_types_report_estimates_with_intervals(cfg, no_sleep):
    """3,000 products of which exactly 300 lack a description, and 2,000 family pages of
    which exactly 1,000 lack an H1; only a sample of each is crawled."""
    s = FakeSite()
    try:
        for i in range(3000):
            s.page(f"/product/bulk/{i}", description=None if i % 10 == 3 else ..., body=body_words(f"b{i}", 40))
        for i in range(2000):
            s.page(f"/fpga/{i}", sitemap="b", h1=[] if i % 2 else ..., body=body_words(f"f{i}", 40))
        cfg = point_at(cfg, s)
        cfg["page_types"].insert(0, {"name": "family", "pattern": "^/fpga/"})
        cfg["crawl"]["sample"] = {"product": {"panel": 100, "fresh": 100}, "family": {"panel": 50, "fresh": 50}}
        cfg.compile()
        conn, run_id = run(cfg, "sitemap,crawl,detect,report")
        rows = {r["detector"]: r for r in conn.execute(
            "SELECT * FROM findings WHERE run_id=? AND detector IN ('description_missing', 'h1_missing')", (run_id,))}

        rare, e = rows["description_missing"], json.loads(rows["description_missing"]["evidence"])
        assert (rare["scope"], e["crawled"], e["population"], e["estimated"]) == ("sample", 200, 3000, True)
        # the reported numbers are exactly what the crawled sample supports (whether the
        # interval covers the truth 95% of the time is tested in test_estimation.py)
        crawled = [int(r[0].rsplit("/", 1)[-1]) for r in conn.execute("SELECT url FROM pages WHERE type='product'")]
        hits = sum(1 for i in crawled if i % 10 == 3)
        low, high = wilson(hits, 200)
        assert (e["hit"], e["low"], e["high"]) == (hits, max(hits, round(low * 3000)), round(high * 3000))
        assert rare["affected"] == round(hits / 200 * 3000) and 5 <= hits <= 40
        assert all(ex["url"].rsplit("/", 1)[-1].endswith("3") for ex in e["examples"])

        common, e = rows["h1_missing"], json.loads(rows["h1_missing"]["evidence"])
        assert (common["scope"], e["crawled"], e["population"]) == ("template", 100, 2000)
        assert e["low"] < common["affected"] < e["high"] and 600 <= common["affected"] <= 1400
        report = (cfg.path("report_dir") / "latest.md").read_text(encoding="utf-8")
        assert "95% 置信区间" in report and "> 45 页的问题" in report            # 3,000 x (1 - 0.05^(1/200))

        first = [r[0] for r in conn.execute("SELECT url FROM pages WHERE run_id=? AND type='product'", (run_id,))]
        conn2, run2 = run(cfg, "crawl")                                         # same week: identical sample
        assert sorted(first) == sorted(r[0] for r in conn2.execute(
            "SELECT url FROM pages WHERE run_id=(SELECT MAX(run_id) FROM pages) AND type='product'"))
    finally:
        s.close()
