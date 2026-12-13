"""Google Search Console, read-only: search analytics + URL inspection.
Paths, field names and enums follow Google's discovery document for the API
(searchconsole v1); tests/fixtures/gsc-discovery.json is a copy the tests check against."""
import datetime as dt
import hashlib
import os
from collections import defaultdict
from urllib.parse import quote

from . import db as dbm
from .config import url_key

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
LAG_DAYS = 3          # GSC data is a few days behind
WINDOW = 28
PAGE_SIZE = 25000     # the API's maximum rowLimit


def client(cfg):
    """Authorized session, or None when no service account is configured."""
    path = os.environ.get(cfg["gsc"]["credentials_env"])
    if not path:
        return None
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account
    return AuthorizedSession(service_account.Credentials.from_service_account_file(path, scopes=[SCOPE]))


def windows(today=None):
    end = (today or dt.date.today()) - dt.timedelta(days=LAG_DAYS)
    cur = (end - dt.timedelta(days=WINDOW - 1), end)
    prev = (cur[0] - dt.timedelta(days=WINDOW), cur[0] - dt.timedelta(days=1))
    return {"cur": cur, "prev": prev}


def query(sess, cfg, start, end, dimensions):
    """All rows for a date range, and whether the row cap cut the result short."""
    url = f"{cfg['gsc']['api_base']}/webmasters/v3/sites/{quote(cfg['gsc']['property'], safe='')}/searchAnalytics/query"
    rows, cap = [], cfg["gsc"]["max_rows"]
    while len(rows) < cap:
        limit = min(PAGE_SIZE, cap - len(rows))
        r = sess.post(url, json={"startDate": str(start), "endDate": str(end), "dimensions": dimensions,
                                 "rowLimit": limit, "startRow": len(rows)}, timeout=120)
        r.raise_for_status()
        batch = r.json().get("rows", [])
        rows += batch
        if len(batch) < limit:
            return rows, False
    return rows, True


def _merge(rows, key_of):
    """Sum rows that resolve to the same key; position is weighted by impressions."""
    acc = defaultdict(lambda: [0.0, 0.0, 0.0])
    for r in rows:
        a = acc[key_of(r["keys"])]
        a[0] += r["clicks"]
        a[1] += r["impressions"]
        a[2] += r["position"] * r["impressions"]
    return [(*key, clicks, impressions, weighted / impressions if impressions else 0.0)
            for key, (clicks, impressions, weighted) in acc.items()]


def pull(cfg, conn, sess, run_id, log=print):
    truncated = []
    for name, (start, end) in windows().items():
        rows, cut = query(sess, cfg, start, end, ["page"])
        conn.executemany("INSERT INTO gsc_page VALUES (?,?,?,?,?,?)",
                         [(run_id, name, *r) for r in _merge(rows, lambda k: (url_key(k[0]),))])
        truncated += [f"page/{name}"] if cut else []
        log(f"  {name} {start}..{end}: {len(rows)} 个页面")
    start, end = windows()["cur"]
    rows, cut = query(sess, cfg, start, end, ["page", "query"])
    conn.executemany("INSERT INTO gsc_page_query VALUES (?,?,?,?,?,?)",
                     [(run_id, *r) for r in _merge(rows, lambda k: (url_key(k[0]), k[1]))])
    truncated += ["page+query"] if cut else []
    conn.commit()
    dbm.set_meta(conn, "gsc_truncated", truncated)
    log(f"  页面×查询: {len(rows)} 行")
    # How much of the site's traffic do the per-page rows account for? The API returns only
    # the top rows, so on a large site the long tail can be missing without any error.
    total, _ = query(sess, cfg, start, end, [])
    site_clicks = total[0]["clicks"] if total else 0
    page_clicks = conn.execute("SELECT COALESCE(SUM(clicks), 0) FROM gsc_page WHERE run_id=? AND window='cur'",
                               (run_id,)).fetchone()[0]
    dbm.set_meta(conn, "gsc_click_coverage", round(page_clicks / site_clicks, 4) if site_clicks else None)
    if truncated:
        log(f"  注意:{', '.join(truncated)} 的结果达到行数上限({cfg['gsc']['max_rows']}),长尾页面不完整")


def inspect(cfg, conn, sess, run_id, log=print):
    """Ask Google for the index status of a uniform random sample of sitemap URLs per page
    type. Uniform, so the share that is indexed can be extrapolated to the whole type;
    the sample rotates daily and URLs inspected in the last few runs are skipped."""
    budget = cfg["gsc"]["inspect_per_run"]
    live = dbm.get_meta(conn, "sitemap_run")
    recent = {r[0] for r in conn.execute("SELECT url FROM inspections WHERE run_id > ?", (run_id - 4,))}
    salt = str(dt.date.today())
    types = [r[0] for r in conn.execute("SELECT DISTINCT type FROM urls WHERE last_seen=? ORDER BY type", (live,))]
    done = 0
    for ptype in types:
        urls = [r[0] for r in conn.execute("SELECT url FROM urls WHERE type=? AND last_seen=?", (ptype, live))
                if r[0] not in recent]
        urls.sort(key=lambda u: hashlib.sha1((salt + u).encode()).digest())
        for url in urls[:max(1, budget // len(types))]:
            r = sess.post(f"{cfg['gsc']['api_base']}/v1/urlInspection/index:inspect",
                          json={"inspectionUrl": url, "siteUrl": cfg["gsc"]["property"]}, timeout=60)
            if r.status_code == 429:
                log("  URL Inspection 配额用尽,本次到此为止")
                conn.commit()
                return done
            r.raise_for_status()
            s = r.json().get("inspectionResult", {}).get("indexStatusResult", {})
            conn.execute("INSERT OR REPLACE INTO inspections VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (url, run_id, dbm.now(), s.get("verdict"), s.get("coverageState"), s.get("pageFetchState"),
                          s.get("indexingState"), s.get("googleCanonical"), s.get("userCanonical"),
                          s.get("lastCrawlTime")))
            done += 1
    conn.commit()
    log(f"  已检查 {done} 个 URL 的索引状态")
    return done
