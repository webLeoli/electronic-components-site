"""HTML tables as grids.

A table becomes a grid in which a cell that spans rows or columns occupies every slot it covers.
Each body cell then has a column header path (the header cells above it, top to bottom) worked out
from geometry alone, the way a browser lays the table out. A table whose markup does not fill a
rectangle (a missing cell, a span that overlaps or runs past the end) is marked unusable instead of
being read wrongly.

The `headers` attribute that DITA-generated pages put on cells is compared with the geometry and the
result recorded, but it does not gate anything: the generator itself gets it wrong for header rows that
contain row spans (it then names a neighbouring column's header).
"""
from dataclasses import dataclass, field

from selectolax.lexbor import LexborHTMLParser

from .text import plain, take_footnotes, text_of


@dataclass(eq=False)
class Cell:
    text: str                       # footnote marks removed
    raw: str                        # as printed, footnote marks included
    notes: tuple = ()               # footnote marks, e.g. ("(1)",)
    is_header: bool = False
    ident: str = ""
    headers: tuple = ()             # ids named by the `headers` attribute
    row: int = 0                    # first grid row, within its section
    col: int = 0                    # first grid column
    rowspan: int = 1
    colspan: int = 1


@dataclass
class Table:
    title: str                      # caption without its number and description
    number: str                     # "Table 4." as printed, may be empty
    topic: str                      # title of the topic the table is in
    content_id: str
    index: int                      # position among the tables of its topic
    part: int = 0                   # which header-and-rows part of that table
    head: list = field(default_factory=list)    # grid rows of Cell
    body: list = field(default_factory=list)
    width: int = 0
    problems: list = field(default_factory=list)    # any entry makes the table unusable
    headers_attribute: str = "absent"               # absent | agrees | disagrees (recorded, not a gate)

    # ----- headers -----
    def header_path(self, col):
        """Header cells above a column, top to bottom, each cell once."""
        path, last = [], None
        for row in self.head:
            cell = row[col]
            if cell is not None and cell is not last:
                path.append(cell.text)
            last = cell
        return tuple(path)

    def columns_under(self, path):
        """Grid columns whose header path starts with `path`."""
        path = tuple(path)
        return [c for c in range(self.width) if self.header_path(c)[:len(path)] == path]

    def header_paths(self):
        seen = []
        for c in range(self.width):
            p = self.header_path(c)
            if p not in seen:
                seen.append(p)
        return seen

    # ----- rows -----
    def cells_in(self, r, cols):
        """Distinct cells of body row r in the given columns, left to right."""
        out = []
        for c in cols:
            cell = self.body[r][c]
            if cell is not None and all(cell is not o for o in out):
                out.append(cell)
        return out

    def row_text(self, r):
        return " | ".join(cell.raw for cell in self.cells_in(r, range(self.width)))


def _span(node, name):
    value = (node.attributes.get(name) or "1").strip()
    return int(value) if value.isdigit() and int(value) > 0 else 1


def _cell(node):
    raw = text_of(node)
    notes = take_footnotes(node)
    return Cell(text=text_of(node), raw=raw, notes=tuple(notes), is_header=node.tag == "th",
                ident=node.attributes.get("id") or "",
                headers=tuple((node.attributes.get("headers") or "").split()),
                rowspan=_span(node, "rowspan"), colspan=_span(node, "colspan"))


def _grid(rows, problems, section):
    """Place cells row by row into the first free slot, covering their spans."""
    grid, carry = [], {}                         # carry: column -> (cell, rows left)
    for r, tr in enumerate(rows):
        line, c = {}, 0
        cells = [n for n in tr.iter() if n.tag in ("td", "th")]
        for node in cells:
            while c in carry:
                c += 1
            cell = _cell(node)
            cell.row, cell.col = r, c
            for k in range(cell.colspan):
                if c + k in carry:
                    problems.append(f"{section} row {r + 1}: a cell overlaps a row span")
                line[c + k] = cell
                if cell.rowspan > 1:
                    carry[c + k] = (cell, cell.rowspan - 1)
            c += cell.colspan
        for col, (cell, left) in list(carry.items()):
            if col not in line:
                line[col] = cell
                if left == 1:
                    del carry[col]
                else:
                    carry[col] = (cell, left - 1)
        grid.append(line)
    if carry:
        problems.append(f"{section}: a row span runs past the last row")
    return grid


def _caption(table):
    cap = table.css_first("caption")
    if cap is None:
        return "", ""
    number = ""
    enum = cap.css_first(".enumeration")
    if enum is not None:
        number = text_of(enum)
        enum.decompose()
    for desc in cap.css(".desc"):
        desc.decompose()
    take_footnotes(cap)
    return text_of(cap), number


def parse_tables(html, topic="", content_id=""):
    """Every table of one topic. A table with problems is returned too, with the problems listed.

    A table can be printed in several parts: a header section, its rows, then another header section
    with other columns and its rows. Each part is returned as a table of its own (same title, same
    index, `part` counting from 0), because a row of one part has nothing to do with the headers of
    another."""
    out = []
    for index, node in enumerate(LexborHTMLParser(html).css("table")):
        if any(parent.tag in ("td", "th") for parent in _ancestors(node)):
            continue                              # a table inside a cell belongs to that cell's text
        title, number = _caption(node)
        parts, unknown = [], []                   # parts: [header rows, body rows]
        for section in node.iter():
            if section.tag == "thead":
                parts.append([section.css("tr"), []])
            elif section.tag == "tbody":
                if not parts:
                    parts.append([[], []])
                parts[-1][1] += [tr for tr in section.iter() if tr.tag == "tr"]
            elif section.tag not in ("caption", "colgroup", "col"):
                unknown.append(section.tag)
        for part, (head_rows, body_rows) in enumerate(parts or [[[], []]]):
            table = Table(title=title, number=number, topic=topic, content_id=content_id, index=index, part=part)
            out.append(table)
            if unknown:
                table.problems.append(f"the table has a <{unknown[0]}> section")
            if not head_rows or not body_rows:
                table.problems.append("no header section" if not head_rows else "no body section")
                continue
            head = _grid(head_rows, table.problems, "header")
            body = _grid(body_rows, table.problems, "body")
            width = max([max(line) + 1 for line in head + body if line] or [0])
            table.width = width
            table.head = [[line.get(c) for c in range(width)] for line in head]
            table.body = [[line.get(c) for c in range(width)] for line in body]
            for name, grid in (("header", table.head), ("body", table.body)):
                for r, line in enumerate(grid):
                    if any(cell is None for cell in line):
                        table.problems.append(f"{name} row {r + 1} has an empty slot")
            if not table.problems:
                _check_headers_attribute(table)
    return out


def _ancestors(node):
    parent = node.parent
    while parent is not None:
        yield parent
        parent = parent.parent


def _check_headers_attribute(table):
    """Compare the `headers` attribute of body cells with the header cells geometry puts above them."""
    head_ids = {cell.ident: cell for row in table.head for cell in row if cell.ident}
    seen = False
    for r in range(len(table.body)):
        for cell in table.cells_in(r, range(table.width)):
            if cell.row != r or not cell.headers:
                continue                          # reached through a row span, or names no headers
            seen = True
            named = {id(head_ids[h]) for h in cell.headers if h in head_ids}
            above = {id(line[c]) for c in range(cell.col, cell.col + cell.colspan) for line in table.head}
            if named != above:
                table.headers_attribute = "disagrees"
                return
    table.headers_attribute = "agrees" if seen else "absent"
