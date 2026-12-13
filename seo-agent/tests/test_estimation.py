"""The sampling arithmetic: do the stated intervals hold what they promise?"""
import random

from seo_agent import crawl, db as dbm
from seo_agent.detect import undetectable_share, wilson


def test_wilson_matches_published_values():
    # reference values from the Wilson score formula (Newcombe 1998, method 3)
    for hits, n, low, high in [(0, 10, 0.0, 0.2775), (1, 10, 0.0179, 0.4042), (81, 263, 0.2553, 0.3662),
                               (15, 148, 0.0624, 0.1605), (0, 300, 0.0, 0.0126), (300, 300, 0.9874, 1.0)]:
        got = wilson(hits, n)
        assert abs(got[0] - low) < 0.0005 and abs(got[1] - high) < 0.0005, (hits, n, got)


def test_intervals_from_the_real_sampler_cover_the_truth(cfg):
    """Draw the sample exactly as the crawler does, from populations with a known number of
    defective pages, and count how often the 95% interval contains the truth."""
    rng = random.Random(20261213)
    cfg["crawl"]["sample"] = {"product": {"panel": 100, "fresh": 100}}
    for prevalence in (0.01, 0.1, 0.5):
        covered, trials = 0, 300
        for t in range(trials):
            conn = dbm.connect(":memory:")
            urls = [f"https://s{t}.example/product/{i}" for i in range(2000)]
            conn.executemany("INSERT INTO urls VALUES (?, ?, 'product', NULL, 'sm', 1, 1)", [(u, u) for u in urls])
            dbm.set_meta(conn, "sitemap_run", 1)
            bad = {u for u in urls if rng.random() < prevalence}
            sample = [u for u, _ in crawl.pick(conn, cfg, salt=f"week{t}")]
            assert len(sample) == len(set(sample)) == 200
            low, high = wilson(len(bad & set(sample)), 200)
            covered += low * 2000 <= len(bad) <= high * 2000
        assert covered / trials >= 0.93, (prevalence, covered / trials)


def test_panel_is_stable_and_fresh_half_rotates(cfg, conn):
    cfg["crawl"]["sample"] = {"product": {"panel": 30, "fresh": 30}}
    urls = [f"https://x.example/product/{i}" for i in range(1000)]
    conn.executemany("INSERT INTO urls VALUES (?, ?, 'product', NULL, 'sm', 1, 1)", [(u, u) for u in urls])
    dbm.set_meta(conn, "sitemap_run", 1)
    week1 = [u for u, _ in crawl.pick(conn, cfg, "2026-W50")]
    week2 = [u for u, _ in crawl.pick(conn, cfg, "2026-W51")]
    assert week1 == [u for u, _ in crawl.pick(conn, cfg, "2026-W50")]        # deterministic
    assert week1[:30] == week2[:30]                                           # panel: same pages every week
    assert len(set(week1[30:]) & set(week2[30:])) < 10                        # fresh: mostly new pages
    # adding URLs to the site must not reshuffle the whole panel
    conn.executemany("INSERT INTO urls VALUES (?, ?, 'product', NULL, 'sm', 1, 1)",
                     [(f"https://x.example/product/new{i}",) * 2 for i in range(100)])
    assert len(set(week1[:30]) & {u for u, _ in crawl.pick(conn, cfg, "2026-W50")[:30]}) >= 24


def test_what_nothing_found_can_claim():
    # with 300 pages sampled and zero hits, a problem on up to ~1% of pages can still be hiding
    assert abs(undetectable_share(300) - 0.00994) < 0.0001
    assert abs((1 - undetectable_share(300)) ** 300 - 0.05) < 1e-9
