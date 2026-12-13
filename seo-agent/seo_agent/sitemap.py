import gzip
import io
import xml.etree.ElementTree as ET

from . import db as dbm
from .config import url_key
from .fetch import get


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _read(sess, url, timeout):
    r = get(sess, url, timeout=timeout)
    r.raise_for_status()
    data = r.content
    return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


def ingest(cfg, conn, sess, run_id, log=print):
    """Walk the sitemap (index or plain) and upsert every URL into `urls`.

    All files are read before anything is written, and the write is one transaction:
    a sitemap that fails halfway must not leave the URL table looking as if half the
    site had disappeared."""
    queue, done, rows = [cfg["site"]["sitemap"]], set(), []
    while queue:
        sm = queue.pop(0)
        if sm in done:
            continue
        done.add(sm)
        count = 0
        for _, el in ET.iterparse(io.BytesIO(_read(sess, sm, cfg["crawl"]["timeout"] * 2))):
            kind = _local(el.tag)
            if kind not in ("url", "sitemap"):
                continue
            fields = {_local(c.tag): (c.text or "").strip() for c in el}
            el.clear()
            loc = fields.get("loc")
            if not loc:
                continue
            if kind == "sitemap":
                queue.append(loc)
            else:
                rows.append((loc, url_key(loc), cfg.page_type(loc), fields.get("lastmod"), sm, run_id, run_id))
                count += 1
        if count:
            log(f"  {sm}: {count} URLs")
    if not rows:
        raise RuntimeError("sitemap 里没有任何 URL,放弃本次入库")
    with conn:
        conn.executemany(
            """INSERT INTO urls(url, key, type, lastmod, sitemap, first_seen, last_seen) VALUES (?,?,?,?,?,?,?)
               ON CONFLICT(url) DO UPDATE SET key=excluded.key, type=excluded.type, lastmod=excluded.lastmod,
                 sitemap=excluded.sitemap, last_seen=excluded.last_seen""", rows)
        dbm.set_meta(conn, "prev_sitemap_run", dbm.get_meta(conn, "sitemap_run"), commit=False)
        dbm.set_meta(conn, "sitemap_run", run_id, commit=False)
    return len({r[0] for r in rows})
