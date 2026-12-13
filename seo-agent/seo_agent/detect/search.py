"""Opportunities and problems visible in Search Console data. No LLM involved.
Measured numbers (clicks, impressions, index status) are facts; the click gains are
estimates and are labelled as such."""
from collections import Counter, defaultdict

from .. import db as dbm
from ..config import url_key
from . import Finding, wilson

# Rough organic CTR by position, used only until the site has enough data for its own curve.
GENERIC_CTR = {1: .28, 2: .15, 3: .10, 4: .07, 5: .05, 6: .04, 7: .03, 8: .025, 9: .02, 10: .018}


def ctr_curve(rows, brand="", min_impressions=1000):
    """Expected CTR per position, measured on this site where there is enough data.
    Brand queries are left out: people searching for the site by name click far more."""
    clicks, impressions = Counter(), Counter()
    for r in rows:
        bucket = round(r["position"])
        if 1 <= bucket <= 10 and not (brand and brand in r["query"].replace(" ", "").lower()):
            clicks[bucket] += r["clicks"]
            impressions[bucket] += r["impressions"]
    curve = dict(GENERIC_CTR)
    curve["measured"] = set()               # positions whose benchmark comes from this site's own data
    for bucket, n in impressions.items():
        if n >= min_impressions:
            curve[bucket] = clicks[bucket] / n
            curve["measured"].add(bucket)
    return curve


def expected_ctr(curve, position):
    return curve.get(min(max(round(position), 1), 10), 0.0) if position <= 10.5 else 0.01


def striking_distance(cfg, rows, curve):
    c = cfg["gsc"]["striking"]
    by_page = defaultdict(list)
    for r in rows:
        if c["min_position"] <= r["position"] <= c["max_position"] and r["impressions"] >= c["min_impressions"]:
            gain = r["impressions"] * max(curve[5] - r["clicks"] / r["impressions"], 0)
            by_page[r["page"]].append((gain, r))
    out = []
    for page, items in by_page.items():
        items.sort(key=lambda x: -x[0])
        out.append(Finding(
            detector="striking_distance", kind="search", basis="fact", scope="page", severity="high", lane="content",
            page_type=cfg.page_type(page), url=page, title="排名在第 2 页附近,推一把就能进前 5",
            hint="针对这些查询强化标题与正文覆盖,并增加指向该页的内链",
            impact=round(sum(g for g, _ in items), 1),
            evidence={"gain_assumes": "排名升到第 5 位时的点击率", "queries": [
                {"query": r["query"], "position": round(r["position"], 1),
                 "impressions": r["impressions"], "clicks": r["clicks"]} for _, r in items[:5]]}))
    return out


def low_ctr(cfg, rows, curve):
    """Pages that earn far fewer clicks than their rankings predict. The expectation is
    built query by query (a page's average position hides a mix of rankings)."""
    c = cfg["gsc"]["low_ctr"]
    by_page = defaultdict(list)
    for r in rows:
        if r["position"] <= c["max_position"]:
            by_page[r["page"]].append(r)
    out = []
    for page, items in by_page.items():
        impressions = sum(r["impressions"] for r in items)
        clicks = sum(r["clicks"] for r in items)
        expected = sum(r["impressions"] * expected_ctr(curve, r["position"]) for r in items)
        if impressions >= c["min_impressions"] and clicks < expected * c["ratio"]:
            items.sort(key=lambda r: -r["impressions"])
            # Against the site's own click-through rates this is a measured shortfall; against
            # the generic industry curve it is only a hint (this site's queries may behave differently).
            own = all(min(max(round(r["position"]), 1), 10) in curve["measured"] for r in items)
            out.append(Finding(
                detector="low_ctr", kind="search", basis="fact" if own else "heuristic", scope="page",
                severity="high" if own else "medium", lane="data",
                page_type=cfg.page_type(page), url=page, title="排名靠前但点击明显少于预期",
                hint="重写 title 和 meta description,让搜索结果更贴合查询意图",
                impact=round(expected - clicks, 1),
                evidence={"impressions": impressions, "clicks": clicks, "expected_clicks": round(expected, 1),
                          "benchmark": "本站实测点击率" if own else "行业通用点击率(本站数据不足,仅供参考)",
                          "queries": [{"query": r["query"], "position": round(r["position"], 1),
                                       "impressions": r["impressions"], "clicks": r["clicks"]} for r in items[:5]]}))
    return out


def decaying(cfg, cur, prev):
    """Pages that lost clicks beyond what the whole site lost. Comparing against the
    site-wide trend keeps a seasonal dip from flagging every page at once."""
    c = cfg["gsc"]["decay"]
    now = {p["page"]: p for p in cur}
    before_total, now_total = sum(p["clicks"] for p in prev), sum(p["clicks"] for p in cur)
    trend = now_total / before_total if before_total >= c["min_site_clicks"] else 1.0
    out = []
    for p in prev:
        clicks = now.get(p["page"], {"clicks": 0})["clicks"]
        expected = p["clicks"] * trend
        if p["clicks"] >= c["min_prev_clicks"] and clicks <= expected * (1 - c["drop"]):
            out.append(Finding(
                detector="decaying", kind="search", basis="fact", scope="page", severity="high", lane="content",
                page_type=cfg.page_type(p["page"]), url=p["page"], title="点击下滑幅度明显超过全站走势",
                hint="检查排名、索引状态和页面是否有改动;内容过时则更新",
                impact=round(expected - clicks, 1),
                evidence={"clicks_prev": p["clicks"], "clicks_now": clicks, "site_trend": round(trend, 2),
                          "position_prev": round(p["position"], 1),
                          "position_now": round(now[p["page"]]["position"], 1) if p["page"] in now else None}))
    return out


def cannibalization(cfg, rows):
    c = cfg["gsc"]["cannibal"]
    by_query = defaultdict(list)
    for r in rows:
        by_query[r["query"]].append(r)
    out = []
    for query, items in by_query.items():
        total = sum(r["impressions"] for r in items)
        rivals = [r for r in items if r["impressions"] >= total * c["min_share"]]
        if total >= c["min_impressions"] and len(rivals) >= 2:
            rivals.sort(key=lambda r: -r["impressions"])
            out.append(Finding(
                detector="cannibalization", kind="search", basis="heuristic", scope="site", severity="medium",
                lane="content", url=query, title=f"多个页面在争同一个查询:{query}",
                hint="先确认这些页面是否本该各自排名;若不是,确定一个主页面,其余内链指向它",
                affected=len(rivals), impact=round(total * 0.01, 1),
                evidence={"impressions": total, "pages": [
                    {"page": r["page"], "position": round(r["position"], 1), "impressions": r["impressions"]}
                    for r in rivals[:5]]}))
    return out


def index_coverage(conn, run_id):
    """Share of sitemap URLs that Google has not indexed, per page type, from the random
    inspection sample. `verdict` PASS means indexed; everything else is broken down by
    Google's own reason."""
    live = dbm.get_meta(conn, "sitemap_run")
    totals = dict(conn.execute("SELECT type, COUNT(*) FROM urls WHERE last_seen=? GROUP BY type", (live,)).fetchall())
    by_type = defaultdict(Counter)
    for r in conn.execute(
            """SELECT u.type, i.verdict, i.coverage_state FROM inspections i JOIN urls u ON u.url = i.url
               WHERE i.run_id=?""", (run_id,)):
        by_type[r["type"]]["indexed" if r["verdict"] == "PASS" else (r["coverage_state"] or "unknown")] += 1
    out = []
    for ptype, states in by_type.items():
        n = sum(states.values())
        missing = n - states["indexed"]
        if n < 5 or not missing:
            continue
        total = max(totals.get(ptype, n), n)
        low, high = wilson(missing, n)
        out.append(Finding(
            detector="not_indexed", kind="search", basis="fact", scope="sample",
            severity="critical" if missing / n >= 0.2 else "medium", lane="content", page_type=ptype,
            title=f"[{ptype}] 部分页面未被 Google 索引",
            hint="“已抓取未索引”多为内容价值不足;“已发现未抓取”多为抓取预算或内链不足",
            affected=round(missing / n * total), impact=float(round(missing / n * total)),
            evidence={"inspected": n, "not_indexed": missing, "share": round(missing / n, 4), "population": total,
                      "estimated": n < total, "low": round(low * total), "high": round(high * total),
                      "reasons": {k: v for k, v in states.most_common() if k != "indexed"}}))
    for r in conn.execute("SELECT url, google_canonical FROM inspections WHERE run_id=? AND google_canonical IS NOT NULL",
                          (run_id,)):
        if url_key(r["google_canonical"]) != url_key(r["url"]):
            out.append(Finding(
                detector="google_canonical_differs", kind="search", basis="fact", scope="page", severity="high",
                lane="content", url=r["url"], title="Google 选择了另一个页面作为规范网址",
                hint="说明 Google 认为两页重复:做内容差异化,或接受合并", impact=1.0,
                evidence={"google_canonical": r["google_canonical"]}))
    return out


def detect(cfg, conn):
    run_id = dbm.latest_run(conn, "gsc_page")
    if not run_id:
        return []
    cur = [dict(r) for r in conn.execute("SELECT * FROM gsc_page WHERE run_id=? AND window='cur'", (run_id,))]
    prev = [dict(r) for r in conn.execute("SELECT * FROM gsc_page WHERE run_id=? AND window='prev'", (run_id,))]
    rows = [dict(r) for r in conn.execute("SELECT * FROM gsc_page_query WHERE run_id=?", (run_id,))]
    curve = ctr_curve(rows, brand=cfg["site"]["brand"].lower())
    return (striking_distance(cfg, rows, curve) + low_ctr(cfg, rows, curve) + decaying(cfg, cur, prev)
            + cannibalization(cfg, rows) + index_coverage(conn, run_id))
