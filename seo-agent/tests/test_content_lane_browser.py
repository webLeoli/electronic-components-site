"""The table reader against an independent implementation: Chromium's table layout.

The reader builds a grid from the markup by its own rules. Here a browser lays the same markup out,
and the grid is worked out again from where the cells ended up on screen. The two must agree: on
random tables with spans, and on every table of the official documents when their snapshots are
on disk (they are not kept in the repository).
"""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from seo_agent.content_lane.sources import Snapshot
from seo_agent.content_lane.tables import parse_tables
from test_content_lane import _random_partition

ROOT = Path(__file__).parent.parent
SCRIPT = Path(__file__).parent / "tools" / "table_boxes.js"
SNAPSHOTS = sorted((ROOT / "data" / "sources").glob("*/*/manifest.json"))


def boxes(files):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    done = subprocess.run(["node", str(SCRIPT), *map(str, files)], capture_output=True, timeout=600, check=False)
    if done.returncode != 0 and b"Cannot find module" in done.stderr:
        pytest.skip("playwright is not installed")
    assert done.returncode == 0, done.stderr.decode()[-2000:]
    return json.loads(done.stdout)


def squeeze(text):
    return "".join(text.replace("®", "").replace("™", "").replace("©", "").split())


def _edges(values):
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > 1.0:
            out.append(v)
    return out


def grid_from_boxes(cells):
    """Slots of a section from the cells' boxes: a cell covers every column and row whose near edge lies inside it."""
    lefts, tops = _edges(c[0] for c in cells), _edges(c[1] for c in cells)
    grid = [[None] * len(lefts) for _ in tops]
    for left, top, right, bottom, text in cells:
        for r, y in enumerate(tops):
            for c, x in enumerate(lefts):
                if left - 1.0 <= x < right - 1.0 and top - 1.0 <= y < bottom - 1.0:
                    grid[r][c] = squeeze(text)
    return grid


def grid_from_reader(rows):
    """The reader's grid. A row or column in which no cell begins (every cell comes over from the one
    before) leaves no edge on screen, so it is merged into the one before, as the boxes show it."""
    if not rows:
        return []
    width = max(len(row) for row in rows)                 # the parts of a table can differ in width
    rows = [row + [None] * (width - len(row)) for row in rows]
    keep_r = [r for r in range(len(rows)) if r == 0 or any(a is not b for a, b in zip(rows[r], rows[r - 1]))]
    keep_c = [c for c in range(len(rows[0])) if c == 0 or any(row[c] is not row[c - 1] for row in rows)]
    return [[squeeze(rows[r][c].raw) if rows[r][c] else None for c in keep_c] for r in keep_r]


def compare(html_by_file, laid_out):
    checked, differences = 0, []
    for file, html in html_by_file.items():
        theirs = laid_out[str(file)]
        by_index = {}
        for part in parse_tables(html):
            by_index.setdefault(part.index, []).append(part)
        assert len(by_index) == len(theirs), file
        for parts, seen in zip(by_index.values(), theirs):
            if any(part.problems for part in parts):
                continue
            # A table is laid out as a whole: all its header and body sections share the columns.
            ours = [row for part in parts for row in part.head + part.body]
            if grid_from_reader(ours) != grid_from_boxes(seen):
                differences.append((str(file), parts[0].title))
            checked += 1
    return checked, differences


def test_reader_agrees_with_browser_on_random_tables(tmp_path):
    rng = random.Random(7)
    pages = {}
    for i in range(120):
        rows, cols = rng.randint(1, 6), rng.randint(1, 6)
        hrows = rng.randint(1, 3)
        _, head = _random_partition(rng, hrows, cols)
        _, body = _random_partition(rng, rows, cols)
        tr = lambda rects, tag, r: "<tr>" + "".join(
            f'<{tag} rowspan="{h}" colspan="{w}">{tag}{k}x{rng.randint(0, 999)}</{tag}>' for k, (rr, c, h, w) in enumerate(rects) if rr == r) + "</tr>"
        html = (f"<table><caption>T{i}</caption><thead>{''.join(tr(head, 'th', r) for r in range(hrows))}</thead>"
                f"<tbody>{''.join(tr(body, 'td', r) for r in range(rows))}</tbody></table>")
        path = tmp_path / f"t{i}.html"
        path.write_text(html, encoding="utf-8")
        pages[path] = html
    checked, differences = compare(pages, boxes(pages))
    assert checked == 120 and differences == []


@pytest.mark.skipif(not SNAPSHOTS, reason="no snapshots of official documents on disk (see README: content lane)")
def test_reader_agrees_with_browser_on_every_official_table():
    pages = {}
    for manifest in SNAPSHOTS:
        snap = Snapshot(manifest.parent)
        assert snap.verify() == []
        for topic in snap.topics:
            html = snap.html(topic["content_id"])
            if "<table" in html:
                pages[manifest.parent / "topics" / f"{topic['content_id']}.html"] = html
    checked, differences = compare(pages, boxes(pages))
    assert checked >= 150 and differences == []
