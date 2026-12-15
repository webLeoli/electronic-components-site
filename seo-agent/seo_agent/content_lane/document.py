"""One registered document, read through its snapshot: tables, prose blocks, figure labels, PDF text."""
import html
import re
import subprocess
from functools import cached_property

from selectolax.lexbor import LexborHTMLParser

from .sources import SourceError
from .tables import parse_tables
from .text import _MARKS, plain, take_footnotes, text_of

BLOCK_TAGS = {"p", "li", "dd", "dt", "td", "th", "caption", "div", "span"}


class Document:
    def __init__(self, doc_id, snapshot, title="", url=""):
        self.id, self.snapshot = doc_id, snapshot
        self.title, self.url = title, url              # as registered; a page cites the document by them
        self.revision = snapshot.manifest.get("revision")
        self.digest = snapshot.digest

    # ----- topics -----
    def topic(self, ref):
        """The one topic whose trail ends with `ref` ("Cyclone V E / Package Plan")."""
        want = tuple(plain(part) for part in ref.split(" / "))
        hits = [t for t in self.snapshot.topics if tuple(plain(x) for x in t["trail"])[-len(want):] == want]
        if len(hits) != 1:
            raise SourceError(f"{self.id}: {len(hits)} topics match {ref!r}")
        return hits[0]

    @cached_property
    def tables(self):
        out = []
        for t in self.snapshot.topics:
            out += parse_tables(self.snapshot.html(t["content_id"]), topic=t["title"], content_id=t["content_id"])
        return out

    def find_tables(self, title, topic=None):
        """The parts of the one table with this title (most tables have one part)."""
        hits = [t for t in self.tables if t.title == plain(title)]
        if topic:
            cid = self.topic(topic)["content_id"]
            hits = [t for t in hits if t.content_id == cid]
        if len({(t.content_id, t.index) for t in hits}) != 1:
            raise SourceError(f"{self.id}: {len({(t.content_id, t.index) for t in hits})} tables are titled {title!r}")
        for t in hits:
            if t.problems:
                raise SourceError(f"{self.id}: table {title!r} cannot be read safely: {t.problems[0]}")
        return hits

    # ----- prose -----
    def blocks(self, topic_entry):
        """Plain text of every block of a topic (a paragraph, a list item, a cell, a note), footnote marks removed."""
        tree = LexborHTMLParser(self.snapshot.html(topic_entry["content_id"]))
        if tree.body is None:
            return []
        take_footnotes(tree.body)
        out = []
        for node in tree.body.css("*"):
            if node.tag in BLOCK_TAGS:
                text = text_of(node)
                if text:
                    out.append(text)
        return out

    def lines(self, content_id):
        """A topic as lines a reader can quote from: its title, its prose blocks outside tables, every
        table row with the cells joined by ' | ', and the labels of each figure as one line."""
        topic = next(t for t in self.snapshot.topics if t["content_id"] == content_id)
        out = [plain(topic["title"])]
        tree = LexborHTMLParser(self.snapshot.html(content_id))
        if tree.body is not None:
            take_footnotes(tree.body)
            inner = {"p", "li", "dd", "dt", "div", "ul", "ol", "dl", "table", "section"}
            for node in tree.body.css("p, li, dd, dt, div, span.desc"):          # span.desc: the description under a figure or table title
                up, in_table = node.parent, False
                while up is not None and not in_table:
                    in_table, up = up.tag == "table", up.parent
                if in_table or any(child.tag in inner for child in node.iter()):
                    continue
                text = text_of(node)
                if text and text not in out:
                    out.append(text)
        for table in self.tables:
            if table.content_id != content_id:
                continue
            out.append(f"{table.number} {table.title}".strip())
            if table.problems:
                out.append("(this table cannot be read safely and is left out)")
                continue
            out.append(" | ".join(" / ".join(path) for path in table.header_paths()))
            out += [table.row_text(r) for r in range(len(table.body))]
        for title, figures in self.figures.items():
            for figure in figures:
                if figure["content_id"] == content_id:
                    out += [f"{figure['number']} {title}".strip(), " ".join(figure["labels"])]
        return out

    @cached_property
    def text(self):
        parts = []
        for t in self.snapshot.topics:
            body = LexborHTMLParser(self.snapshot.html(t["content_id"])).body
            parts.append(t["title"] + " " + (text_of(body) if body else ""))
        return plain(" ".join(parts))

    # ----- figures -----
    @cached_property
    def figures(self):
        """{caption title: [labels in document order]} for figures stored as SVG."""
        out = {}
        for t in self.snapshot.topics:
            tree = LexborHTMLParser(self.snapshot.html(t["content_id"]))
            for fig in tree.css("div.fig"):
                cap, embed = fig.css_first(".figcap"), fig.css_first("embed")
                if cap is None or embed is None:
                    continue
                enum = cap.css_first(".enumeration")
                number = text_of(enum) if enum is not None else ""
                if enum is not None:
                    enum.decompose()
                title = text_of(cap)
                m = re.search(r"/resources/([A-Za-z0-9_~\-]+)/content", embed.attributes.get("src") or "")
                known = {f["resource_id"] for f in self.snapshot.manifest.get("figures") or []}
                if not m or m.group(1) not in known:
                    continue
                svg = self.snapshot.figure_svg(m.group(1))
                labels = [plain(html.unescape(re.sub(r"<[^>]+>", "", body)))
                          for body in re.findall(r"<text\b[^>]*>(.*?)</text>", svg, flags=re.S)]
                out.setdefault(title, []).append({"number": number, "topic": t["title"], "content_id": t["content_id"],
                                                  "labels": [x for x in labels if x]})
        return out

    # ----- the PDF rendition of the same publication -----
    @cached_property
    def pdf_lines(self):
        """Lines of the official PDF, laid out as printed. None when the publication has no PDF."""
        path = self.snapshot.pdf_path()
        if path is None:
            return None
        done = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, timeout=300, check=False)
        if done.returncode != 0:
            raise SourceError(f"{self.id}: the PDF rendition could not be read")
        return [_MARKS.sub("", line.replace("\u00a0", " ")) for line in done.stdout.decode("utf-8", errors="replace").splitlines()]
