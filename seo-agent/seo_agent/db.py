import json
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, steps TEXT);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

-- every URL the sitemap has ever listed; `key` is the normalised form used for joins
CREATE TABLE IF NOT EXISTS urls (
  url TEXT PRIMARY KEY, key TEXT, type TEXT, lastmod TEXT, sitemap TEXT,
  first_seen INTEGER, last_seen INTEGER);
CREATE INDEX IF NOT EXISTS urls_type ON urls(type);
CREATE INDEX IF NOT EXISTS urls_key ON urls(key);

-- one row per fetched page per run
CREATE TABLE IF NOT EXISTS pages (
  url TEXT, run_id INTEGER, type TEXT, status INTEGER, final_url TEXT, redirects INTEGER,
  ttfb_ms INTEGER, bytes INTEGER, error TEXT,
  title TEXT, description TEXT, h1 TEXT, canonical TEXT, canonical_count INTEGER, canonical_in_body INTEGER,
  robots TEXT,
  word_count INTEGER, jsonld TEXT, jsonld_errors INTEGER, internal_links INTEGER,
  images INTEGER, images_no_alt INTEGER, content_hash TEXT, sketch TEXT,
  PRIMARY KEY (url, run_id));
CREATE TABLE IF NOT EXISTS page_text (url TEXT, run_id INTEGER, text BLOB, PRIMARY KEY (url, run_id));

-- Search Console; `page` holds the normalised key
CREATE TABLE IF NOT EXISTS gsc_page (
  run_id INTEGER, window TEXT, page TEXT, clicks REAL, impressions REAL, position REAL);
CREATE INDEX IF NOT EXISTS gsc_page_i ON gsc_page(run_id, window, page);
CREATE TABLE IF NOT EXISTS gsc_page_query (
  run_id INTEGER, page TEXT, query TEXT, clicks REAL, impressions REAL, position REAL);
CREATE INDEX IF NOT EXISTS gsc_pq_i ON gsc_page_query(run_id);
CREATE TABLE IF NOT EXISTS inspections (
  url TEXT, run_id INTEGER, inspected_at TEXT, verdict TEXT, coverage_state TEXT,
  page_fetch_state TEXT, indexing_state TEXT, google_canonical TEXT, user_canonical TEXT, last_crawl TEXT,
  PRIMARY KEY (url, run_id));
CREATE TABLE IF NOT EXISTS query_intent (query TEXT PRIMARY KEY, intent TEXT, source TEXT);

CREATE TABLE IF NOT EXISTS findings (
  run_id INTEGER, fingerprint TEXT, detector TEXT, kind TEXT, basis TEXT, scope TEXT, page_type TEXT, url TEXT,
  severity TEXT, title TEXT, hint TEXT, lane TEXT, affected INTEGER, impact REAL, evidence TEXT);
CREATE INDEX IF NOT EXISTS findings_run ON findings(run_id);
CREATE TABLE IF NOT EXISTS finding_state (
  fingerprint TEXT PRIMARY KEY, first_run INTEGER, last_run INTEGER);

CREATE TABLE IF NOT EXISTS llm_calls (
  ts TEXT, day TEXT, run_id INTEGER, task TEXT, tier TEXT, provider TEXT, model TEXT,
  prompt_tokens INTEGER, cached_tokens INTEGER, completion_tokens INTEGER,
  cost_usd REAL, cache_hit INTEGER, ok INTEGER);
CREATE TABLE IF NOT EXISTS llm_cache (key TEXT PRIMARY KEY, response TEXT, created TEXT);
"""


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def new_run(conn, steps):
    cur = conn.execute("INSERT INTO runs(started_at, steps) VALUES (?, ?)", (now(), ",".join(steps)))
    conn.commit()
    return cur.lastrowid


def get_meta(conn, key, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def set_meta(conn, key, value, commit=True):
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps(value)))
    if commit:
        conn.commit()


def latest_run(conn, table, before=None):
    """Most recent run id that wrote rows to `table` (optionally strictly before a run)."""
    sql = f"SELECT MAX(run_id) FROM {table}"
    row = conn.execute(sql + (" WHERE run_id < ?" if before else ""), (before,) if before else ()).fetchone()
    return row[0]
