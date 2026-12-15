"""Put the block into a copy of the live page and measure the result with the phase-1 detectors.

Usage (from the seo-agent folder, with its virtualenv):
  .venv/bin/python trial/5ceba5/preview.py <live_page.html> <crawl.db> <out_preview.html>
"""
import json
import re
import sqlite3
import statistics
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent))

import yaml                                     # noqa: E402
import render                                   # noqa: E402
from seo_agent.content import jaccard, own_words, shingles, template_bigrams   # noqa: E402
from seo_agent.parse import parse               # noqa: E402

URL = "https://fpgacenter.com/fpga/5ceba5"
PAGE_TYPE = "fpga_family"
DEVICE_FACTS = ("res.", "pkg.", "io.", "site.", "derived.", "mem.embedded", "fig.")


def site_markup(fragment):
    """The block in the page's own classes: one section per h2, tables in the site's wrapper."""
    fragment = fragment.replace('<div class="table-scroll"><table>', '<div class="table-wrapper"><table class="table">')
    parts = re.split(r"(?=<h2>)", fragment)
    out = []
    for part in parts:
        if part.strip():
            part = part.replace("<h2>", '<h2 class="product-section-title">', 1)
            out.append(f'<section class="product-section">{part}</section>')
    return "".join(out)


def main(live_path, db_path, out_path):
    live = Path(live_path).read_text(encoding="utf-8", errors="replace")
    markdown, ledger, facts, used, _ = render.build(HERE)
    block = site_markup(render.to_html(markdown))
    anchor = live.index('<section class="product-section"><div class="section-header"')
    after = live[:anchor] + block + live[anchor:]
    after_static = after.replace("<head>", '<head><base href="https://fpgacenter.com/">', 1)
    Path(out_path).write_text(after_static, encoding="utf-8")

    rules = yaml.safe_load((HERE.parent.parent / "config.yaml").read_text(encoding="utf-8"))["rules"]
    before_page, after_page = parse(live, URL), parse(after, URL)

    conn = sqlite3.connect(db_path)
    run = conn.execute("SELECT MAX(run_id) FROM pages").fetchone()[0]
    rows = conn.execute("SELECT p.url, t.text FROM pages p JOIN urls u ON u.url=p.url JOIN page_text t ON t.url=p.url "
                        "AND t.run_id=p.run_id WHERE u.type=? AND p.status=200 AND p.run_id=?", (PAGE_TYPE, run)).fetchall()
    texts = {url: zlib.decompress(blob).decode().split() for url, blob in rows}
    stored = texts[URL]
    now = before_page["text"].split()

    template = template_bigrams(list(texts.values()), rules["thin"]["template_share"])
    own = {url: own_words(words, template) for url, words in texts.items()}
    typical = statistics.median(own.values())
    floor = rules["thin"]["outlier_ratio"] * typical
    new_words = after_page["text"].split()
    own_after = own_words(new_words, template)
    rank_before = sum(v < own[URL] for v in own.values()) + 1
    rank_after = sum(v < own_after for u, v in own.items() if u != URL) + 1

    new_shingles = shingles(new_words)
    overlaps = sorted(((jaccard(new_shingles, shingles(words)), url) for url, words in texts.items() if url != URL), reverse=True)
    old_shingles = shingles(stored)
    overlaps_before = sorted(((jaccard(old_shingles, shingles(words)), url) for url, words in texts.items() if url != URL), reverse=True)

    words_in = lambda text: len(re.findall(r"[A-Za-z0-9']+", text))
    device = sum(words_in(r["sentence"]) for r in ledger if any(k.startswith(DEVICE_FACTS) for k in r["facts"]))
    prose = sum(words_in(r["sentence"]) for r in ledger)
    table_words = words_in(re.sub(r"\]\([^)]*\)", "]", markdown)) - prose

    report = {
        "crawl_run": run, "type_pages": len(texts),
        "page_text_unchanged_since_crawl": stored == now,
        "words_in_main": {"before": before_page["word_count"], "after": after_page["word_count"]},
        "own_words": {"before": own[URL], "after": own_after, "type_median": typical, "thin_floor": floor},
        "rank_by_own_words": {"before": f"{rank_before} of {len(own)}", "after": f"{rank_after} of {len(own)}"},
        "thin_outlier": {"before": own[URL] < floor, "after": own_after < floor},
        "closest_sibling_overlap": {"before": [round(overlaps_before[0][0], 3), overlaps_before[0][1]],
                                    "after": [round(overlaps[0][0], 3), overlaps[0][1]],
                                    "near_duplicate_threshold": rules["near_duplicate_similarity"]},
        "h1": {"before": len(before_page["h1"]), "after": len(after_page["h1"])},
        "jsonld": {"before": before_page["jsonld"], "after": after_page["jsonld"], "errors_after": after_page["jsonld_errors"]},
        "title_unchanged": before_page["title"] == after_page["title"], "title": after_page["title"],
        "description_unchanged": before_page["description"] == after_page["description"],
        "internal_links": {"before": before_page["internal_links"], "after": after_page["internal_links"]},
        "block": {"prose_words": prose, "table_words": table_words,
                  "prose_words_resting_on_device_facts": device,
                  "prose_words_family_level": prose - device},
    }
    (HERE / "preview-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
