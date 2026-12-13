import json
import time

from . import db as dbm
from .content import median
from .crawl import load_texts
from .detect import undetectable_share
from .detect.technical import _load_pages, measure_content

SEV = {"critical": "严重", "high": "高", "medium": "中", "low": "低"}
SEARCH_TITLES = {
    "striking_distance": "差一步进前 5 的页面", "low_ctr": "排名靠前但点击偏少", "decaying": "流量下滑的页面",
    "cannibalization": "关键词内耗", "not_indexed": "索引覆盖", "google_canonical_differs": "Google 改选了规范网址",
}
PAGE_LIMIT = 10


def _path(cfg, url):
    return url.replace(cfg["site"]["base_url"], "") or "/"


def _brief(evidence, limit=140):
    text = json.dumps(evidence, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "…"


def _basis_line(e):
    """Spell out how a count was arrived at: exact, or estimated with its interval."""
    if "hit" not in e:
        return None
    line = f"抓取 {e['crawled']} 页,命中 {e['hit']} 页({e['share']:.1%})"
    if e.get("estimated"):
        return line + f";按抽样推算全部 {e['population']:,} 页中约有 {e['low']:,}–{e['high']:,} 页(95% 置信区间)"
    return line + (f";该类型共 {e['population']:,} 页,已全部抓取" if e.get("population") == e["crawled"] else "")


def _overview(cfg, conn, crawl_run):
    live = dbm.get_meta(conn, "sitemap_run")
    pages = _load_pages(conn, crawl_run) if crawl_run else []
    ok = [p for p in pages if p["status"] == 200 and not p["error"]]
    measure_content(ok, load_texts(conn, crawl_run) if crawl_run else {}, cfg["rules"])
    lines = ["| 页面类型 | sitemap 中 | 本次抓取 | 正常返回 | TTFB 中位数 | 总词数中位数 | 自有正文中位数 | “未发现”能排除的规模 |",
             "|---|--:|--:|--:|--:|--:|--:|--:|"]
    totals = conn.execute("SELECT type, COUNT(*) n FROM urls WHERE last_seen=? GROUP BY type ORDER BY n DESC", (live,))
    for row in totals.fetchall():
        mine = [p for p in pages if p["type"] == row["type"]]
        good = [p for p in ok if p["type"] == row["type"]]
        if not good:
            lines.append(f"| {row['type']} | {row['n']:,} | {len(mine)} | 0 | – | – | – | – |")
            continue
        if len(mine) >= row["n"]:
            power = "全部抓取"
        else:
            power = f"> {undetectable_share(len(mine)) * row['n']:,.0f} 页的问题"
        lines.append(f"| {row['type']} | {row['n']:,} | {len(mine)} | {len(good)} | "
                     f"{median(p['ttfb_ms'] for p in good):.0f} ms | {median(p['word_count'] for p in good):.0f} | "
                     f"{median(p['own_words'] for p in good):.0f} | {power} |")
    throttled = conn.execute("SELECT COUNT(*) FROM pages WHERE run_id=? AND error='throttled'", (crawl_run,)).fetchone()[0]
    notes = ["",
             "- **自有正文**:去掉同类页面共用的模板文字后,页面自己独有的词数。同类页面少于 "
             f"{cfg['rules']['thin']['min_pages']} 个时无法区分模板,此时等于总词数。",
             "- **“未发现”能排除的规模**:抽样时,影响页面数少于这个规模的问题可能一页都没抽到。"
             "所以“本次没发现某问题”只说明该问题的规模不超过这个数,不代表不存在。"]
    if throttled:
        notes.append(f"- 有 {throttled} 个页面被站点限流(429),未计入以上统计。")
    return lines + notes


def _render_group(cfg, r, out):
    e = r["evidence"]
    count = f"约 {r['affected']:,} 个(推算)" if e.get("estimated") else f"{r['affected']:,} 个"
    out += [f"### {r['title']}{r['new']}", "", f"- 严重度:{SEV[r['severity']]} · 影响页面:{count}"]
    basis = _basis_line(e)
    if basis:
        out.append(f"- 依据:{basis}")
    out.append(f"- 建议:{r['hint']}")
    extra = {k: v for k, v in e.items() if k not in ("crawled", "hit", "share", "population", "estimated", "low",
                                                     "high", "examples", "note")}
    if extra:
        out.append(f"- 数据:{_brief(extra, 300)}")
    if e.get("note"):
        out.append(f"- 说明:{e['note']}")
    for ex in e.get("examples", [])[:3]:
        if isinstance(ex, dict):
            detail = {k: v for k, v in ex.items() if k != "url"}
            out.append(f"  - `{_path(cfg, ex['url'])}`" + (f" {_brief(detail)}" if detail else ""))
        elif isinstance(ex, list):
            out.append("  - " + " ≈ ".join(f"`{_path(cfg, u)}`" for u in ex[:3]))
        else:
            out.append(f"  - `{_path(cfg, ex)}`")
    out.append("")


def _render_technical(cfg, rows, out):
    if not rows:
        out += ["本期没有发现。", ""]
        return
    for r in [r for r in rows if r["scope"] != "page"]:
        _render_group(cfg, r, out)
    groups = {}
    for r in [r for r in rows if r["scope"] == "page"]:
        groups.setdefault(r["detector"], []).append(r)
    for items in sorted(groups.values(), key=lambda g: -sum(r["impact"] for r in g)):
        head = items[0]
        out += [f"### {head['title']}:{len(items)} 条", "", f"- 严重度:{SEV[head['severity']]} · 建议:{head['hint']}"]
        for r in items[:PAGE_LIMIT]:
            out.append(f"  - `{_path(cfg, r['url'])}`{r['new']} {_brief(r['evidence'])}")
        if len(items) > PAGE_LIMIT:
            out.append(f"  - ……另有 {len(items) - PAGE_LIMIT} 个,见 findings.json")
        out.append("")


def build(cfg, conn, run_id, brief=None):
    crawl_run = dbm.latest_run(conn, "pages")
    gsc_run = dbm.latest_run(conn, "gsc_page")
    has_history = bool(dbm.latest_run(conn, "findings", before=run_id))
    rows = [dict(r) for r in conn.execute("SELECT * FROM findings WHERE run_id=? ORDER BY impact DESC", (run_id,))]
    for r in rows:
        r["evidence"] = json.loads(r["evidence"])
        first = conn.execute("SELECT first_run FROM finding_state WHERE fingerprint=?", (r["fingerprint"],)).fetchone()
        r["new"] = " 🆕" if has_history and first and first[0] == run_id else ""
    facts = [r for r in rows if r["kind"] == "technical" and r["basis"] == "fact"]
    guesses = [r for r in rows if r["kind"] == "technical" and r["basis"] == "heuristic"]
    search = [r for r in rows if r["kind"] == "search"]

    out = [f"# SEO 周报 · {time.strftime('%Y-%m-%d')}", "",
           f"站点:{cfg['site']['base_url']} · 运行编号 {run_id} · 只读阶段(未对站点做任何修改)", "",
           f"本期:确定的问题 {len(facts)} 条,待验证的假设 {len(guesses)} 条,搜索侧发现 {len(search)} 条。", ""]

    out += ["## 本期结论的可信范围", ""]
    if gsc_run:
        coverage = dbm.get_meta(conn, "gsc_click_coverage")
        truncated = dbm.get_meta(conn, "gsc_truncated", [])
        out.append("- Search Console:已接入。"
                   + (f"页面级数据覆盖了全站点击的 {coverage:.0%}。" if coverage is not None else "")
                   + (f"以下查询达到行数上限,长尾不完整:{', '.join(truncated)}。" if truncated else ""))
    else:
        out.append("- Search Console:**未接入**。本期无法判断哪些页面被收录、哪些有流量;"
                   "“待验证的假设”一节里的内容都还没有搜索数据佐证。")
    out += ["- 抓取:看的是服务器返回的 HTML,不执行 JavaScript。",
            "- 抽样的页面类型只能给出估计值,估计范围见各条发现;各类型的检出能力见文末概览表。", ""]
    if brief:
        out += ["## 本周要点(模型生成,数据来自下方清单)", "", brief.strip(), ""]

    out += ["## 确定的问题", "", "客观可核对的事实:页面打不开、被禁止收录、缺少必要标签等。", ""]
    _render_technical(cfg, facts, out)
    out += ["## 待验证的假设", "",
            "基于经验阈值的判断(偏长、偏薄、偏慢、相似)。阈值本身不是事实,这些问题是否真的影响排名和收录,"
            "要用 Search Console 数据确认后再动手。", ""]
    _render_technical(cfg, guesses, out)

    if gsc_run:
        out += ["## 搜索侧发现(Search Console,近 28 天)", ""]
        if not search:
            out += ["本期没有发现。", ""]
        by_detector = {}
        for r in search:
            by_detector.setdefault(r["detector"], []).append(r)
        for detector, items in by_detector.items():
            if detector == "not_indexed":
                out += [f"### {SEARCH_TITLES[detector]}", ""]
                for r in items:
                    e = r["evidence"]
                    span = f",推算全部 {e['population']:,} 页中约 {e['low']:,}–{e['high']:,} 页未索引" if e["estimated"] else ""
                    out.append(f"- **{r['page_type']}**{r['new']}:随机抽查 {e['inspected']} 页,{e['not_indexed']} 页未索引"
                               f"({e['share']:.0%}){span}。原因分布:{_brief(e['reasons'], 200)}")
                out.append("")
                continue
            total = sum(r["impact"] for r in items)
            out += [f"### {SEARCH_TITLES.get(detector, detector)}:{len(items)} 条,合计预估 {total:,.0f} 次点击/28 天", "",
                    f"- 建议:{items[0]['hint']}"]
            for r in items[:PAGE_LIMIT]:
                out.append(f"  - `{_path(cfg, r['url']) or r['title']}`{r['new']} 预估 +{r['impact']:,.0f} · {_brief(r['evidence'], 220)}")
            out.append("")
        intents = conn.execute(
            """SELECT i.intent, SUM(q.impressions) n FROM gsc_page_query q JOIN query_intent i ON i.query = q.query
               WHERE q.run_id=? GROUP BY i.intent ORDER BY n DESC""", (gsc_run,)).fetchall()
        if intents:
            total = sum(r["n"] for r in intents)
            out += ["### 曝光按查询意图分布", ""] + [f"- {r['intent']}:{r['n'] / total:.0%}" for r in intents] + [""]

    out += ["## 概览", ""] + _overview(cfg, conn, crawl_run) + [""]

    spend = conn.execute(
        """SELECT task, model, COUNT(*) calls, SUM(cache_hit) hits, SUM(prompt_tokens) pt, SUM(cached_tokens) ct,
                  SUM(completion_tokens) ot, SUM(cost_usd) cost FROM llm_calls WHERE run_id=? GROUP BY task, model""",
        (run_id,)).fetchall()
    out += ["## 模型花费", ""]
    if spend:
        out += ["| 任务 | 模型 | 调用 | 本地缓存命中 | 输入 token | 其中平台缓存 | 输出 token | 花费 |", "|---|---|--:|--:|--:|--:|--:|--:|"]
        for s in spend:
            cost = f"${s['cost']:.4f}" if s["cost"] is not None else "未配置价格"
            out.append(f"| {s['task']} | {s['model']} | {s['calls']} | {s['hits']} | {s['pt']:,} | {s['ct']:,} | {s['ot']:,} | {cost} |")
    else:
        out.append("本次运行没有调用任何模型(全部发现来自规则引擎,花费为 0)。")
    out.append("")

    report_dir = cfg.path("report_dir")
    report_dir.mkdir(parents=True, exist_ok=True)
    text = "\n".join(out)
    dated = report_dir / f"{time.strftime('%Y-%m-%d')}.md"
    dated.write_text(text, encoding="utf-8")
    (report_dir / "latest.md").write_text(text, encoding="utf-8")
    for r in rows:
        r.pop("new")
    (report_dir / "findings.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return dated
