import hashlib
import heapq
import json
import statistics
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import requests

from . import db as dbm
from .fetch import get
from .parse import parse

COLUMNS = ["url", "run_id", "type", "status", "final_url", "redirects", "ttfb_ms", "bytes", "error",
           "title", "description", "h1", "canonical", "canonical_count", "canonical_in_body", "robots", "word_count", "jsonld", "jsonld_errors",
           "internal_links", "images", "images_no_alt", "content_hash", "sketch"]


def _rank(url, salt=""):
    return hashlib.sha1((salt + url).encode()).digest()


def pick(conn, cfg, salt):
    """Choose this run's URLs: a uniform random sample per page type, so that what is
    found in the sample can be extrapolated to the whole type. The panel half is the
    same every run (regressions show up as diffs); the fresh half rotates with `salt`."""
    live = dbm.get_meta(conn, "sitemap_run")
    chosen = []
    for row in conn.execute("SELECT DISTINCT type FROM urls WHERE last_seen=? ORDER BY type", (live,)).fetchall():
        spec = cfg["crawl"]["sample"].get(row["type"], "all")
        urls = [r[0] for r in conn.execute("SELECT url FROM urls WHERE type=? AND last_seen=?", (row["type"], live))]
        if spec != "all":
            panel = heapq.nsmallest(spec.get("panel", 0), urls, key=_rank)
            rest = set(urls) - set(panel)
            urls = panel + heapq.nsmallest(spec.get("fresh", 0), rest, key=lambda u: _rank(u, salt))
        chosen += [(u, row["type"]) for u in urls]
    return chosen


def _ttfb(response):
    first = response.history[0] if response.history else response
    return int(first.elapsed.total_seconds() * 1000)


def fetch_page(sess, cfg, url, page_type, run_id):
    row = dict.fromkeys(COLUMNS)
    row.update(url=url, run_id=run_id, type=page_type)
    timeout = cfg["crawl"]["timeout"]
    try:
        r = get(sess, url, timeout=timeout)
    except requests.RequestException as e:
        row["error"] = type(e).__name__
        return row
    if r.status_code == 429:  # the site throttled the crawler; says nothing about the page
        row["error"] = "throttled"
        time.sleep(5)
        return row
    ttfb = _ttfb(r)
    if r.status_code == 200 and ttfb > cfg["rules"]["slow_ttfb_ms"]:
        # one slow response may be a cold cache; only a repeatable delay is a finding
        samples = [ttfb]
        for _ in range(2):
            try:
                samples.append(_ttfb(get(sess, url, timeout=timeout, tries=1)))
            except requests.RequestException:
                pass
        ttfb = int(statistics.median(samples))
    row.update(status=r.status_code, final_url=r.url, redirects=len(r.history), ttfb_ms=ttfb, bytes=len(r.content))
    if r.status_code == 200 and "html" in r.headers.get("content-type", ""):
        try:
            parsed = parse(r.text, r.url)
        except Exception as e:
            row["error"] = f"parse_error: {type(e).__name__}"
            return row
        header = r.headers.get("x-robots-tag")
        parsed["robots"] = ", ".join(filter(None, [parsed["robots"], header])) or None
        parsed["h1"] = json.dumps(parsed["h1"], ensure_ascii=False)
        parsed["jsonld"], parsed["sketch"] = json.dumps(parsed["jsonld"]), json.dumps(parsed["sketch"])
        row.update({k: v for k, v in parsed.items() if k in row})
        row["_text"] = parsed["text"]
    time.sleep(cfg["crawl"]["delay_ms"] / 1000)
    return row


def crawl(cfg, conn, sess, run_id, salt, log=print, limit=None):
    targets = pick(conn, cfg, salt)[:limit]
    log(f"  抓取 {len(targets)} 个页面(并发 {cfg['crawl']['concurrency']})")
    sql = f"INSERT OR REPLACE INTO pages({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})"
    with ThreadPoolExecutor(cfg["crawl"]["concurrency"]) as pool:
        jobs = pool.map(lambda t: fetch_page(sess, cfg, t[0], t[1], run_id), targets)
        for n, row in enumerate(jobs, 1):
            conn.execute(sql, [row[c] for c in COLUMNS])
            if row.get("_text"):
                conn.execute("INSERT OR REPLACE INTO page_text VALUES (?,?,?)",
                             (row["url"], run_id, zlib.compress(row["_text"].encode())))
            if n % 100 == 0:
                conn.commit()
                log(f"  {n}/{len(targets)}")
    conn.commit()
    throttled = conn.execute("SELECT COUNT(*) FROM pages WHERE run_id=? AND error='throttled'", (run_id,)).fetchone()[0]
    if throttled:
        log(f"  有 {throttled} 个页面被站点限流(429),已从本次检查中排除;可调大 crawl.delay_ms")
    return len(targets)


def load_texts(conn, run_id):
    return {url: zlib.decompress(blob).decode().split()
            for url, blob in conn.execute("SELECT url, text FROM page_text WHERE run_id=?", (run_id,))}
