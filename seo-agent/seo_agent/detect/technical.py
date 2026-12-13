"""Rule-based checks over the crawl and the sitemap. No LLM involved.

Every finding carries a `basis`: "fact" for things that are objectively wrong or directly
measured (a 404, a noindex, a canonical pointing elsewhere), "heuristic" for threshold-based
hypotheses (too long, too thin, too slow) that should be confirmed against search data
before anyone acts on them."""
import json
import re
from collections import Counter, defaultdict
from urllib.parse import urljoin

from .. import db as dbm
from ..config import url_key
from ..content import jaccard, median, own_word_counts, shingles
from ..crawl import load_texts
from ..parse import similarity
from . import Finding, score, wilson

EXAMPLES = 10


def _has_type(found, wanted):
    return any(t == wanted or (wanted == "Article" and t.endswith(("Article", "Posting"))) for t in found)


def _noindex(page):
    """`none` is shorthand for `noindex, nofollow`."""
    return bool(set(re.split(r"[\s,:]+", (page["robots"] or "").lower())) & {"noindex", "none"})


# code -> (severity, basis, lane, title, hint, check(page, rules) -> evidence dict or None)
def _checks():
    def status(p, r):
        if p["error"]:
            return {"error": p["error"]}
        if p["status"] != 200:
            return {"status": p["status"]}

    def redirected(p, r):
        if p["status"] == 200 and p["redirects"]:
            return {"final_url": p["final_url"]}

    def noindex(p, r):
        return {"robots": p["robots"]} if _noindex(p) else None

    def canonical_missing(p, r):
        return None if p["canonical"] or p["canonical_in_body"] else {}

    def canonical_outside_head(p, r):
        return {} if p["canonical_in_body"] and not p["canonical"] else None

    def canonical_multiple(p, r):
        return {"count": p["canonical_count"]} if (p["canonical_count"] or 0) > 1 else None

    def canonical_mismatch(p, r):
        # compared with the URL that actually served the HTML; a redirect is reported on its own
        served = p["final_url"] or p["url"]
        if p["canonical"] and p["canonical_count"] == 1 and url_key(urljoin(served, p["canonical"])) != url_key(served):
            return {"canonical": p["canonical"]}

    def missing(name):
        return lambda p, r: None if p[name] else {}

    def too_long(name):
        def check(p, r):
            if p[name] and len(p[name]) > r[name]["max"]:
                return {"length": len(p[name]), "value": p[name]}
        return check

    def too_short(name):
        def check(p, r):
            if p[name] and len(p[name]) < r[name]["min"]:
                return {"length": len(p[name]), "value": p[name]}
        return check

    def h1_missing(p, r):
        return None if p["h1"] else {}

    def h1_multiple(p, r):
        return {"h1": p["h1"]} if len(p["h1"]) > 1 else None

    def jsonld_missing(p, r):
        gone = [t for t in r.get("required_jsonld", {}).get(p["type"], []) if not _has_type(p["jsonld"], t)]
        return {"missing": gone, "found": p["jsonld"]} if gone else None

    def jsonld_invalid(p, r):
        return {"unparseable_blocks": p["jsonld_errors"]} if p["jsonld_errors"] else None

    def slow(p, r):
        if p["ttfb_ms"] and p["ttfb_ms"] > r["slow_ttfb_ms"]:
            return {"ttfb_ms": p["ttfb_ms"]}

    def alt(p, r):
        if p["images_no_alt"]:
            return {"missing": p["images_no_alt"], "images": p["images"]}

    def thin(p, r):
        floor = r["thin"]["outlier_ratio"] * p["type_median_own_words"]
        if p["type_pages"] >= r["thin"]["min_pages"] and p["own_words"] < floor:
            return {"own_words": p["own_words"], "type_median": p["type_median_own_words"]}

    F, H = "fact", "heuristic"
    return {
        "not_200": ("critical", F, "code", "sitemap 里的 URL 无法正常访问", "从 sitemap 移除或修复该 URL", status),
        "redirected": ("high", F, "code", "sitemap 里的 URL 发生跳转", "sitemap 只应列出最终 URL", redirected),
        "noindex_in_sitemap": ("critical", F, "code", "sitemap 里的页面带 noindex", "二选一:去掉 noindex,或移出 sitemap", noindex),
        "canonical_missing": ("high", F, "code", "缺少 canonical", "在模板中输出自引用 canonical", canonical_missing),
        "canonical_mismatch": ("critical", F, "code", "canonical 指向其他 URL", "确认是否有意合并;否则改为自引用", canonical_mismatch),
        "canonical_outside_head": ("high", F, "code", "canonical 写在 <head> 之外", "搜索引擎只认 <head> 里的 canonical,移入 <head>", canonical_outside_head),
        "canonical_multiple": ("high", F, "code", "存在多个互相矛盾的 canonical", "只保留一个,否则全部会被忽略", canonical_multiple),
        "title_missing": ("high", F, "data", "缺少 title", "补充 title", missing("title")),
        "description_missing": ("medium", F, "data", "缺少 meta description", "补充 description", missing("description")),
        "h1_missing": ("high", F, "code", "缺少 H1", "模板输出唯一 H1", h1_missing),
        "h1_multiple": ("low", F, "code", "存在多个 H1", "只保留一个 H1", h1_multiple),
        "jsonld_missing": ("medium", F, "code", "缺少配置中要求的结构化数据", "在模板中补充对应 JSON-LD", jsonld_missing),
        "jsonld_invalid": ("high", F, "code", "结构化数据无法解析", "修正 JSON-LD 语法,否则搜索引擎会整块忽略", jsonld_invalid),
        "images_no_alt": ("low", F, "code", "图片缺少 alt", "模板中为图片输出 alt", alt),
        "title_too_long": ("low", H, "data", "title 偏长,可能被截断", "核心词前置;Google 按像素宽度截断,字符数只是近似", too_long("title")),
        "title_too_short": ("low", H, "data", "title 偏短", "补充型号/品类/卖点", too_short("title")),
        "description_too_long": ("low", H, "data", "meta description 偏长,可能被截断", "把关键信息放在前 120 个字符内", too_long("description")),
        "description_too_short": ("low", H, "data", "meta description 偏短", "补充规格与行动号召", too_short("description")),
        "slow_ttfb": ("medium", H, "code", "首字节响应慢(3 次测量的中位数)", "检查缓存命中与数据查询", slow),
        "thin_outlier": ("medium", H, "content", "正文明显少于同类页面", "对照同类页面补齐缺失的内容块", thin),
    }


def _load_pages(conn, run_id):
    pages = []
    for row in conn.execute("SELECT * FROM pages WHERE run_id=? AND error IS NOT 'throttled'", (run_id,)):
        p = dict(row)
        p["h1"] = json.loads(p["h1"] or "[]")
        p["jsonld"] = json.loads(p["jsonld"] or "[]")
        p["word_count"] = p["word_count"] or 0
        pages.append(p)
    return pages


def _systemic(rules, ptype, share, hits):
    """Is this issue common enough within one page type to be a template-level problem?"""
    return (ptype not in rules.get("template_rollup_exclude", [])
            and share >= rules["template_rollup_share"] and hits >= rules["template_rollup_min"])


def _extrapolate(hits, n, total, census):
    """Evidence for an issue seen on `hits` of `n` crawled pages out of `total` in the type.
    When the type was only sampled, the count for the whole type is an estimate with a
    95% interval, never a bare number."""
    evidence = {"crawled": n, "hit": hits, "share": round(hits / n, 4), "population": total}
    if census:
        return hits, evidence
    low, high = wilson(hits, n)
    evidence.update(estimated=True, low=max(hits, round(low * total)), high=round(high * total))
    return round(hits / n * total), evidence


def _group(code, spec, hits, crawled, census, totals, rules):
    """Turn per-page hits into findings, one page type at a time.

    - type fully crawled, issue rare   -> one finding per page (exact)
    - type fully crawled, issue common -> one template finding (exact count)
    - type sampled                     -> one finding with the estimated count for the whole
                                          type and its confidence interval; pages are examples"""
    severity, basis, lane, title, hint, _ = spec
    out = []
    by_type = defaultdict(list)
    for page, evidence in hits:
        by_type[page["type"]].append((page, evidence))
    for ptype, items in by_type.items():
        n = crawled[ptype]
        total = max(totals.get(ptype, n), n)
        affected, evidence = _extrapolate(len(items), n, total, census[ptype])
        systemic = _systemic(rules, ptype, len(items) / n, len(items))
        if census[ptype] and not systemic:
            out += [Finding(detector=code, kind="technical", basis=basis, scope="page", severity=severity,
                            lane=lane, page_type=ptype, url=p["url"], title=title, hint=hint,
                            impact=score(severity, 1), evidence=e) for p, e in items]
            continue
        evidence["examples"] = [{"url": p["url"], **e} for p, e in items[:EXAMPLES]]
        out.append(Finding(
            detector=code, kind="technical", basis=basis, scope="template" if systemic else "sample",
            severity=severity, lane="code" if systemic else lane, page_type=ptype,
            title=f"[{ptype}] {title}", hint=hint, affected=affected, impact=score(severity, affected),
            evidence=evidence))
    return out


def _duplicates(pages, field_name, code, label):
    groups = defaultdict(list)
    for p in pages:
        if p[field_name]:
            groups[p[field_name].strip().lower()].append(p)
    out = []
    for group in groups.values():
        if len(group) > 1:
            urls = sorted(p["url"] for p in group)
            out.append(Finding(
                detector=code, kind="technical", basis="fact", scope="page", severity="medium", lane="data",
                page_type=group[0]["type"], url=urls[0], title=f"{label}重复",
                hint="让每个页面的文案能区分开(型号、封装、系列等)", affected=len(group),
                impact=score("medium", len(group)), evidence={"value": group[0][field_name], "urls": urls[:EXAMPLES]}))
    return out


def _near_duplicates(pages, texts, rules, crawled, census, totals):
    """Cluster pages of one type whose main text is nearly the same. The sketch only
    proposes candidate pairs; a pair counts only if the exact overlap of the stored
    texts confirms it."""
    out = []
    threshold = rules["near_duplicate_similarity"]
    by_type = defaultdict(list)
    for p in pages:
        if p["word_count"] >= 50 and p["sketch"] and p["url"] in texts:
            by_type[p["type"]].append((set(json.loads(p["sketch"])), p["url"]))
    for ptype, items in by_type.items():
        parent = list(range(len(items)))
        exact = {}

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def shingle_set(url):
            if url not in exact:
                exact[url] = shingles(texts[url])
            return exact[url]
        confirmed = {}
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i][0], items[j][0]
                if len(a & b) < (threshold - 0.15) * min(len(a), len(b)) / 2:
                    continue
                if similarity(a, b) < threshold - 0.15:
                    continue
                overlap = jaccard(shingle_set(items[i][1]), shingle_set(items[j][1]))
                if overlap >= threshold:
                    parent[find(i)] = find(j)
                    confirmed[(i, j)] = overlap
        clusters = defaultdict(list)
        for i, (_, url) in enumerate(items):
            clusters[find(i)].append(url)
        lowest = defaultdict(lambda: 1.0)
        for (i, _), overlap in confirmed.items():
            lowest[find(i)] = min(lowest[find(i)], overlap)
        dupes = sorted(((sorted(c), lowest[root]) for root, c in clusters.items() if len(c) > 1),
                       key=lambda x: -len(x[0]))
        hit = sum(len(c) for c, _ in dupes)
        if not hit:
            continue
        n = crawled[ptype]
        total = max(totals.get(ptype, n), n)
        hint = "为每页补充独有信息;没有独立价值的页面考虑合并(canonical)或 noindex"
        if census[ptype] and not _systemic(rules, ptype, hit / n, hit):
            out += [Finding(detector="near_duplicate", kind="technical", basis="heuristic", scope="page",
                            severity="high", lane="content", page_type=ptype, url=c[0], title="页面正文近乎相同",
                            hint=hint, affected=len(c), impact=score("high", len(c)),
                            evidence={"urls": c[:EXAMPLES], "text_overlap": round(overlap, 2)})
                    for c, overlap in dupes]
            continue
        # In a sample, duplicates are found only when both twins happen to be drawn, so the
        # sample share understates the type: report what was seen, without extrapolating.
        _, evidence = _extrapolate(hit, n, n, True)
        evidence.update(population=total, examples=[c[:5] for c, _ in dupes[:5]],
                        note="抽样只能发现恰好同时被抽中的重复页,全站实际比例只会更高")
        out.append(Finding(
            detector="near_duplicate", kind="technical", basis="heuristic", scope="template" if census[ptype] else "sample",
            severity="high", lane="content", page_type=ptype, title=f"[{ptype}] 页面正文近乎相同", hint=hint,
            affected=hit, impact=score("high", hit), evidence=evidence))
    return out


def _content_depth(pages, rules, totals):
    """One finding per page type whose pages carry very little text of their own. This is a
    hypothesis, not a verdict: whether it hurts is decided by Google's index coverage."""
    out = []
    by_type = defaultdict(list)
    for p in pages:
        by_type[p["type"]].append(p)
    for ptype, items in by_type.items():
        typical = items[0]["type_median_own_words"]
        if len(items) >= rules["thin"]["min_pages"] and typical < rules["thin"]["type_floor"]:
            total = max(totals.get(ptype, len(items)), len(items))
            out.append(Finding(
                detector="low_content_type", kind="technical", basis="heuristic", scope="template", severity="high",
                lane="content", page_type=ptype, title=f"[{ptype}] 这类页面的自有正文普遍很少",
                hint="是否影响收录要以 Search Console 的索引覆盖为准;若该类型索引率低,再补充真实信息",
                affected=total, impact=score("high", total),
                evidence={"crawled": len(items), "population": total, "median_own_words": typical,
                          "median_total_words": median(p["word_count"] for p in items),
                          "threshold": rules["thin"]["type_floor"]}))
    return out


def _regressions(conn, run_id, pages):
    """Pages crawled in the previous run whose key signals changed since then."""
    prev_run = dbm.latest_run(conn, "pages", before=run_id)
    if not prev_run:
        return []
    prev = {r["url"]: r for r in conn.execute(
        "SELECT url, status, error, title, canonical, robots FROM pages WHERE run_id=?", (prev_run,))}
    out = []
    for p in pages:
        old = prev.get(p["url"])
        if not old or old["error"] or p["error"]:
            continue
        changed = {k: {"before": old[k], "after": p[k]} for k in ("status", "title", "canonical", "robots")
                   if old[k] != p[k]}
        if changed:
            severity = "critical" if changed.keys() & {"status", "canonical", "robots"} else "medium"
            out.append(Finding(
                detector="changed_since_last_run", kind="technical", basis="fact", scope="page", severity=severity,
                page_type=p["type"], url=p["url"], title="关键信号较上次抓取发生变化",
                hint="确认是否为预期改动", lane="code", impact=score(severity, 1), evidence=changed))
    return out


def _sitemap_checks(conn, robots, totals):
    out = []
    live = dbm.get_meta(conn, "sitemap_run")
    prev = dbm.get_meta(conn, "prev_sitemap_run")

    if robots:
        blocked = defaultdict(list)
        for (url,) in conn.execute("SELECT url FROM urls WHERE last_seen=? ORDER BY url", (live,)):
            rule = robots.blocking_rule(url)
            if rule:
                blocked[rule].append(url)
        for rule, urls in blocked.items():
            out.append(Finding(
                detector="robots_blocked", kind="technical", basis="fact", scope="site", severity="critical",
                lane="code", url=rule, title=f"sitemap 里有 {len(urls)} 个 URL 被 robots.txt 屏蔽",
                hint="放开该规则,或把这些 URL 移出 sitemap", affected=len(urls),
                impact=score("critical", len(urls)), evidence={"rule": rule, "examples": urls[:EXAMPLES]}))

    for row in conn.execute(
            """SELECT sitemap, COUNT(*) n, COUNT(lastmod) with_lastmod, COUNT(DISTINCT lastmod) distinct_lastmod
               FROM urls WHERE last_seen=? GROUP BY sitemap""", (live,)):
        if row["n"] >= 50 and row["with_lastmod"] and row["distinct_lastmod"] == 1:
            out.append(Finding(
                detector="sitemap_lastmod_uniform", kind="technical", basis="fact", scope="site", severity="medium",
                lane="code", url=row["sitemap"], title="sitemap 中所有 URL 的 lastmod 完全相同",
                hint="lastmod 应反映每个页面真实的更新时间,否则 Google 会忽略它,失去引导重抓的作用",
                affected=row["n"], impact=score("medium", row["n"]), evidence={"urls": row["n"]}))

    if prev:
        added = conn.execute("SELECT COUNT(*) FROM urls WHERE first_seen=?", (live,)).fetchone()[0]
        removed = conn.execute("SELECT COUNT(*) FROM urls WHERE last_seen=?", (prev,)).fetchone()[0]
        total = sum(totals.values()) or 1
        if removed / total > 0.02 or added / total > 0.1:
            examples = [r[0] for r in conn.execute("SELECT url FROM urls WHERE last_seen=? ORDER BY url LIMIT 5", (prev,))]
            out.append(Finding(
                detector="sitemap_churn", kind="technical", basis="fact", scope="site", severity="high", lane="code",
                title=f"sitemap 较上次大幅变动(新增 {added},消失 {removed})", hint="确认是否为预期的上下架",
                affected=added + removed, impact=score("high", added + removed),
                evidence={"added": added, "removed": removed, "removed_examples": examples}))
    return out


def measure_content(pages, texts, rules):
    """Attach to each page how many of its words are its own (outside the type's shared
    template) and what is typical for its type."""
    by_type = defaultdict(dict)
    for p in pages:
        if p["url"] in texts:
            by_type[p["type"]][p["url"]] = texts[p["url"]]
    own = {}
    for ptype, group in by_type.items():
        own.update(own_word_counts(group, rules["thin"]["min_pages"], rules["thin"]["template_share"]))
    typical = {ptype: median(own[u] for u in group) for ptype, group in by_type.items()}
    for p in pages:
        p["own_words"] = own.get(p["url"], p["word_count"])
        p["type_median_own_words"] = typical.get(p["type"], 0)
        p["type_pages"] = len(by_type.get(p["type"], ()))


def detect(cfg, conn, robots=None):
    rules = cfg["rules"]
    live = dbm.get_meta(conn, "sitemap_run")
    totals = dict(conn.execute("SELECT type, COUNT(*) FROM urls WHERE last_seen=? GROUP BY type", (live,)).fetchall())
    findings = _sitemap_checks(conn, robots, totals) if live else []

    run_id = dbm.latest_run(conn, "pages")
    if not run_id:
        return findings
    pages = _load_pages(conn, run_id)
    texts = load_texts(conn, run_id)
    crawled = Counter(p["type"] for p in pages)
    # A type counts as fully crawled when every listed URL was attempted, even if a few
    # fetches were throttled; only a deliberately sampled type gets extrapolated.
    attempted = dict(conn.execute("SELECT type, COUNT(*) FROM pages WHERE run_id=? GROUP BY type", (run_id,)).fetchall())
    census = {t: attempted.get(t, 0) >= totals.get(t, 0) for t in crawled}
    ok = [p for p in pages if p["status"] == 200 and not p["error"]]
    measure_content(ok, texts, rules)
    # duplicates are judged among pages that stand for themselves: not noindexed, not a redirect
    indexable = [p for p in ok if not _noindex(p) and not p["redirects"]]

    for code, spec in _checks().items():
        pool = pages if code == "not_200" else ok
        hits = [(p, e) for p in pool if (e := spec[5](p, rules)) is not None]
        findings += _group(code, spec, hits, crawled, census, totals, rules)
    findings += _duplicates(indexable, "title", "duplicate_title", "title ")
    findings += _duplicates(indexable, "description", "duplicate_description", "meta description ")
    findings += _near_duplicates(indexable, texts, rules, crawled, census, totals)
    findings += _content_depth(indexable, rules, totals)
    findings += _regressions(conn, run_id, pages)
    return findings
