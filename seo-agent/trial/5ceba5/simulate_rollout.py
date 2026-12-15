"""What happens to page-to-page similarity if this block is copied onto a sibling device page.

The trial wrote one page. Before the same template is used for a whole family, this measures three
cases for a pair of sibling pages (5CEBA5 and 5CEBA7):

  identical     the block is copied as it is (upper bound: nothing differs)
  code only     only the device code differs (two ordering variants of one device with the same figures)
  numbers       every number and the device code differ (lower bound for "same sentences, other device")

each for two layouts:

  whole block   all sentences and tables go on every device page
  device part   only tables and sentences that rest on a device-level fact; family-level sentences are left out

and with two measures: whole page against whole page (what the phase-1 near-duplicate detector sees),
and the new block against the new block.

The sibling's block is simulated by editing the 5CEBA5 block, not rendered from 5CEBA7's own facts.

Usage (from the seo-agent folder, with its virtualenv):
  .venv/bin/python trial/5ceba5/simulate_rollout.py <live_5ceba5.html> <live_5ceba7.html>
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent))

import yaml                                     # noqa: E402
import preview                                  # noqa: E402
import render                                   # noqa: E402
from seo_agent.content import jaccard, shingles  # noqa: E402
from seo_agent.parse import parse               # noqa: E402

ANCHOR = '<section class="product-section"><div class="section-header"'


def insert(live, block):
    at = live.index(ANCHOR)
    return live[:at] + block + live[at:]


def other_device(html_block, numbers):
    """Same block for another device: device code swapped; with numbers=True every number in the visible text changed."""
    def bump(match):
        return str(int(match.group(0)) + 3)
    parts = re.split(r"(<[^>]+>)", html_block)
    out = []
    for part in parts:
        if part.startswith("<"):
            out.append(part)
        else:
            part = part.replace("5CEBA5", "5CEBA7").replace("A5", "A7")
            out.append(re.sub(r"\d+", bump, part) if numbers else part)
    return "".join(out)


def block_words(html_block):
    return re.sub(r"<[^>]+>", " ", html_block).split()


def words(html_text, url):
    return parse(html_text, url)["text"].split()


def main(path_a, path_b):
    live_a = Path(path_a).read_text(encoding="utf-8", errors="replace")
    live_b = Path(path_b).read_text(encoding="utf-8", errors="replace")
    url_a, url_b = "https://fpgacenter.com/fpga/5ceba5", "https://fpgacenter.com/fpga/5ceba7"
    markdown, ledger, _, _, _ = render.build(HERE)

    family = [r["sentence"] for r in ledger if not any(k.startswith(preview.DEVICE_FACTS) for k in r["facts"])]
    device_md = markdown
    missing = 0
    for sentence in family:
        if sentence in device_md:
            device_md = device_md.replace(sentence, "", 1)
        else:
            missing += 1

    blocks = {"whole block": preview.site_markup(render.to_html(markdown)),
              "device part": preview.site_markup(render.to_html(device_md))}
    threshold = yaml.safe_load((HERE.parent.parent / "config.yaml").read_text(encoding="utf-8"))["rules"]["near_duplicate_similarity"]

    base = jaccard(shingles(words(live_a, url_a)), shingles(words(live_b, url_b)))
    report = {"pair": [url_a, url_b], "near_duplicate_threshold": threshold,
              "today": round(base, 3), "family_sentences_not_located": missing, "layouts": {}}
    for name, block in blocks.items():
        a = shingles(words(insert(live_a, block), url_a))
        cases = {"identical": block, "code_only": other_device(block, False), "numbers_differ": other_device(block, True)}
        page = {k: jaccard(a, shingles(words(insert(live_b, v), url_b))) for k, v in cases.items()}
        own = shingles(block_words(block))
        blk = {k: jaccard(own, shingles(block_words(v))) for k, v in cases.items()}
        count = len(re.findall(r"[A-Za-z0-9']+", re.sub(r"<[^>]+>", " ", block)))
        report["layouts"][name] = {"block_words": count,
                                   "page_vs_page": {k: round(v, 3) for k, v in page.items()},
                                   "page_flagged": {k: v >= threshold for k, v in page.items()},
                                   "block_vs_block": {k: round(v, 3) for k, v in blk.items()},
                                   "block_flagged": {k: v >= threshold for k, v in blk.items()}}
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
