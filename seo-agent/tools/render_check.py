"""Cross-check the raw-HTML parser against a real browser.

Takes a few pages of every type from the latest crawl, renders them in Chromium
(tools/render.js) and compares what the DOM ends up with to what the parser extracted from
the server's HTML. A difference means either a parser bug or content that only exists after
JavaScript runs; both matter, because the agent's findings are built on the parser.

    python tools/render_check.py [--per-type 4] [--config config.yaml]
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from seo_agent import db as dbm                    # noqa: E402
from seo_agent.config import Config, url_key       # noqa: E402

EXACT = ["title", "description", "robots", "h1", "jsonld"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--per-type", type=int, default=4)
    args = ap.parse_args()
    cfg = Config(args.config)
    conn = dbm.connect(cfg.path("db_path"))
    run_id = dbm.latest_run(conn, "pages")
    pages = {}
    for (ptype,) in conn.execute("SELECT DISTINCT type FROM pages WHERE run_id=?", (run_id,)).fetchall():
        for row in conn.execute("SELECT * FROM pages WHERE run_id=? AND type=? AND status=200 ORDER BY content_hash LIMIT ?",
                                (run_id, ptype, args.per_type)):
            pages[row["url"]] = dict(row)
    out = subprocess.run(["node", str(ROOT / "tools" / "render.js"), *pages], capture_output=True, text=True, timeout=1800)
    checked = diffs = 0
    hidden = []
    for line in out.stdout.splitlines():
        seen = json.loads(line)
        ours = pages[seen["url"]]
        if "error" in seen:
            print(f"无法渲染 {seen['url']}: {seen['error']}")
            continue
        checked += 1
        ours["h1"], ours["jsonld"] = json.loads(ours["h1"] or "[]"), json.loads(ours["jsonld"] or "[]")
        problems = [f"{k}: 解析器={ours[k]!r} 浏览器={seen[k]!r}" for k in EXACT if ours[k] != seen[k]]
        if url_key(ours["canonical"] or "") != url_key(seen["canonical"] or ""):
            problems.append(f"canonical: 解析器={ours['canonical']!r} 浏览器={seen['canonical']!r}")
        low, high = sorted([ours["word_count"], seen["dom_words"]])
        if high and (high - low) / high > 0.03:
            problems.append(f"正文词数相差超过 3%: 解析器={ours['word_count']} 浏览器 DOM={seen['dom_words']}")
        if seen["visible_words"] < 0.8 * seen["dom_words"]:
            hidden.append(f"  [{ours['type']}] {seen['url']}: DOM 中 {seen['dom_words']} 词,默认可见 {seen['visible_words']} 词")
        if problems:
            diffs += 1
            print(f"✗ [{ours['type']}] {seen['url']}\n   " + "\n   ".join(problems))
    print(f"\n已核对 {checked} 个页面,{diffs} 个与浏览器渲染结果不一致。")
    if hidden:
        print("以下页面有超过 20% 的正文默认不可见(折叠、隐藏等;搜索引擎能读到,属于提示而非错误):")
        print("\n".join(hidden))
    return 1 if diffs or checked < len(pages) else 0


if __name__ == "__main__":
    sys.exit(main())
