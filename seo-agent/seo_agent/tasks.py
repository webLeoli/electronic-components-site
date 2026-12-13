"""The only places the read-only phase spends tokens. Both are optional: without API
keys the run still produces a full report."""
import bisect
import json
import re
from urllib.parse import unquote, urlsplit

from . import db as dbm

INTENTS = ["part_number", "navigational", "commercial", "comparison", "informational", "other"]

INTENT_SYSTEM = """You classify search queries for an electronic-components distributor website.
Assign each query exactly one intent:
- part_number: the query is (or contains) a specific manufacturer part number
- navigational: looking for a specific company or website
- commercial: wants to buy, get a quote, check price/stock, or find a supplier
- comparison: compares parts, or asks for alternatives / equivalents / cross-references
- informational: wants to learn or understand something (how, what, why, specs, pinout, datasheet)
- other: none of the above
Reply with a JSON object: {"results": {"<query exactly as given>": "<intent>", ...}} covering every query."""

BRIEF_SYSTEM = """你是一名资深 SEO 负责人,正在为一家电子元器件分销网站写每周简报。
输入是规则引擎检测出的问题清单(JSON),数字都是可信的。
请用简体中文写一份不超过 300 字的简报:先用一句话概括本周整体状况,然后列出最值得先做的 3-5 件事,
每件事说明原因和预期收益。只能引用输入里出现的 URL 和数字,不要编造任何数据或页面。"""



URL = re.compile(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+")


def _urls(text):
    """URLs in a text, without trailing sentence punctuation. URLs are ASCII, so the match
    ends where Chinese text or full-width punctuation begins."""
    return [u.rstrip(".,;:!?)'") for u in URL.findall(text)]


def _is_part_number(token, parts):
    """True when the token is a catalogue part number or a clear stem of one (at least six
    characters with a digit, e.g. "xc7z020" for XC7Z020-1CLG400C). `parts` is sorted."""
    i = bisect.bisect_left(parts, token)
    if i < len(parts) and parts[i] == token:
        return True
    return (len(token) >= 6 and any(ch.isdigit() for ch in token)
            and i < len(parts) and parts[i].startswith(token))


def classify_queries(cfg, conn, router, limit=500, batch=80, log=print):
    """Label the top queries by intent. Rules handle part numbers and brand queries for
    free; only the remainder goes to the cheap model."""
    run_id = dbm.latest_run(conn, "gsc_page_query")
    if not run_id:
        return 0
    queries = [r[0] for r in conn.execute(
        """SELECT query FROM gsc_page_query WHERE run_id=? AND query NOT IN (SELECT query FROM query_intent)
           GROUP BY query ORDER BY SUM(impressions) DESC LIMIT ?""", (run_id, limit))]
    parts = sorted({unquote(urlsplit(r[0]).path.rsplit("/", 1)[-1]).lower()
                    for r in conn.execute("SELECT url FROM urls WHERE type='product'")})
    brand = cfg["site"]["brand"].lower()

    def by_rule(q):
        if brand in q.replace(" ", ""):
            return "navigational"
        if _is_part_number(q, parts) or any(_is_part_number(t, parts) for t in q.split()):
            return "part_number"

    rest = []
    for q in queries:
        intent = by_rule(q.lower())
        if intent:
            conn.execute("INSERT OR REPLACE INTO query_intent VALUES (?,?,'rule')", (q, intent))
        else:
            rest.append(q)
    conn.commit()
    log(f"  规则直接判定 {len(queries) - len(rest)} 条,交给模型 {len(rest)} 条")
    if not rest or not router.available("query_intent"):
        return len(queries) - len(rest)

    for i in range(0, len(rest), batch):
        chunk = rest[i:i + batch]

        def validate(result, chunk=chunk):
            got = result.get("results") if isinstance(result, dict) else None
            if not isinstance(got, dict) or set(got) != set(chunk):
                return "results must contain exactly the given queries"
            if any(v not in INTENTS for v in got.values()):
                return "unknown intent"

        result = router.call("query_intent", INTENT_SYSTEM, json.dumps(chunk, ensure_ascii=False), validate)
        conn.executemany("INSERT OR REPLACE INTO query_intent VALUES (?,?,'llm')", result["results"].items())
        conn.commit()
    return len(queries)


def weekly_brief(conn, router, run_id, top=12):
    """A short prioritised summary written by the strongest model from the top findings."""
    rows = []
    for kind in ("technical", "search"):
        rows += conn.execute(
            """SELECT kind, scope, page_type, url, severity, title, affected, impact, evidence FROM findings
               WHERE run_id=? AND kind=? ORDER BY impact DESC LIMIT ?""", (run_id, kind, top)).fetchall()
    if not rows:
        return None
    payload = json.dumps([{**dict(r), "evidence": json.loads(r["evidence"])} for r in rows], ensure_ascii=False)

    known = set(_urls(payload))

    def validate(text):
        unknown = [u for u in _urls(text) if u not in known]
        if unknown:
            return f"mentions URLs not present in the input: {unknown[:3]}"

    return router.call("weekly_brief", BRIEF_SYSTEM, payload, validate)
