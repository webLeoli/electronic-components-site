"""Locators: where a fact is printed. Resolving one reads the value from the document.

A locator never carries the value of a table cell. For a quotation or a figure label it carries the
text, and the rule checks that this exact text is printed at the named place.

  cell         table (by caption title), row (cells under named headers), column (header path)
  quote        a whole sentence or block of a topic
  figure_text  consecutive labels of a figure drawn as SVG

Strings may hold {name} placeholders, filled per device (the member code, for example). A locator
with a placeholder gives a device-level fact; one without gives a family-level fact.
"""
import re
from dataclasses import dataclass, field

from . import values
from .sources import SourceError
from .text import plain

PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
FIELDS = ("doc", "kind", "table", "topic", "row", "column", "type", "unit", "text", "figure", "lead", "as")   # what says where


class LocatorError(Exception):
    pass


@dataclass
class Hit:
    value: object
    raw: str
    absent: bool
    source: dict
    table: object = None
    row: int = -1
    label_columns: list = field(default_factory=list)


def uses_params(obj):
    if isinstance(obj, str):
        return bool(PLACEHOLDER.search(obj))
    if isinstance(obj, dict):
        return any(uses_params(k) or uses_params(v) for k, v in obj.items())
    if isinstance(obj, list):
        return any(uses_params(v) for v in obj)
    return False


def fill(obj, params):
    if isinstance(obj, str):
        def one(match):
            if match.group(1) not in params:
                raise LocatorError(f"no value for {{{match.group(1)}}}")
            return params[match.group(1)]
        return PLACEHOLDER.sub(one, obj)
    if isinstance(obj, dict):
        return {fill(k, params): fill(v, params) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, params) for v in obj]
    return obj


def path_of(text):
    return tuple(plain(part) for part in text.split(" / "))


def resolve(locator, docs, params=None):
    """Read one locator. Raises LocatorError with the reason when it does not hit exactly one place."""
    loc = fill({k: v for k, v in locator.items() if k in FIELDS}, params or {})
    doc = docs.get(loc.get("doc"))
    if doc is None:
        raise LocatorError(f"document {loc.get('doc')!r} is not a source of this family")
    kind = loc.get("kind", "cell")
    try:
        if kind == "cell":
            return _cell(loc, doc)
        if kind == "quote":
            return _quote(loc, doc)
        if kind == "figure_text":
            return _figure_text(loc, doc)
    except (SourceError, values.ValueError_) as err:
        raise LocatorError(str(err)) from None
    raise LocatorError(f"unknown locator kind {kind!r}")


def _base(doc, **more):
    return {"doc": doc.id, **more}            # revision and digest of each document stand once, at the top of the fact table


def _cell(loc, doc):
    conditions = loc.get("row") or {}
    if not conditions:
        raise LocatorError("a cell locator needs a row condition")
    parts = doc.find_tables(loc["table"], loc.get("topic"))
    # a table printed in several parts: the part is the one that has the column asked for
    having = [t for t in parts if t.columns_under(path_of(loc["column"]))] if len(parts) > 1 else parts
    if len(having) != 1:
        raise LocatorError(f"{len(having)} parts of {parts[0].title!r} have a column headed {loc['column']!r}")
    table = having[0]
    label_columns, rows = [], list(range(len(table.body)))
    for header, expected in conditions.items():
        cols = table.columns_under(path_of(header))
        if not cols:
            raise LocatorError(f"table {table.title!r} has no column headed {header!r}")
        label_columns += cols
        expected = [plain(x) for x in ([expected] if isinstance(expected, str) else expected)]
        rows = [r for r in rows if [c.text for c in table.cells_in(r, cols)] == expected]
    if len(rows) != 1:
        raise LocatorError(f"{len(rows)} rows of {table.title!r} match {conditions}")
    r = rows[0]
    cols = table.columns_under(path_of(loc["column"]))
    cells = table.cells_in(r, cols)
    if len(cells) != 1:
        raise LocatorError(f"{len(cells)} cells of {table.title!r} are under {loc['column']!r}")
    if set(cols) & set(label_columns):
        raise LocatorError("the column to read is one of the row's own label columns")
    cell = cells[0]
    value, absent = values.parse(cell.text, loc.get("type", "int"))
    unit = loc.get("unit") or ""
    if unit:
        around = [table.title] + [c.text for c in table.cells_in(r, label_columns)] + list(table.header_path(cols[0]))
        if not any(unit in text for text in around):
            raise LocatorError(f"unit {unit!r} is not printed in the caption, the row label or the column header")
    return Hit(value=value, raw=cell.raw, absent=absent, table=table, row=r, label_columns=label_columns,
               source=_base(doc, topic=table.topic, content_id=table.content_id, kind="cell",
                            where=f"{table.number} {table.title}".strip(), row=table.row_text(r),
                            row_label=" | ".join(c.text for c in table.cells_in(r, label_columns)),
                            column=" / ".join(table.header_path(cols[0])), notes=list(cell.notes), unit=unit))


def _bounded(block, quote):
    """True when `quote` stands in `block` as whole sentences: nothing cut off before or after."""
    start = 0
    while (i := block.find(quote, start)) != -1:
        j = i + len(quote)
        before = i == 0 or (block[i - 1] == " " and block[:i].rstrip()[-1:] in ".:;?!")
        after = j == len(block) or (quote[-1:] in ".?!" and block[j] == " ")
        if before and after:
            return True
        start = i + 1
    return False


def _quote(loc, doc):
    entry = doc.topic(loc["topic"])
    quote = plain(loc["text"])
    if len(quote.split()) < 4:
        raise LocatorError("a quotation needs at least four words")
    if not any(_bounded(block, quote) for block in doc.blocks(entry)):
        raise LocatorError(f"topic {entry['title']!r} does not print this as a whole sentence: {quote[:60]!r}")
    return Hit(value=quote, raw=quote, absent=False,
               source=_base(doc, topic=entry["title"], content_id=entry["content_id"], kind="quote",
                            where=" / ".join(entry["trail"]), row=quote))


def _figure_text(loc, doc):
    figures = doc.figures.get(plain(loc["figure"])) or []
    if len(figures) != 1:
        raise LocatorError(f"{len(figures)} figures are titled {loc['figure']!r}")
    fig = figures[0]
    lead, text = [plain(x) for x in loc.get("lead") or []], [plain(x) for x in loc.get("text") or []]
    if not text:
        raise LocatorError("a figure locator needs the label text")
    want, labels = lead + text, fig["labels"]
    starts = [i for i in range(len(labels) - len(want) + 1) if labels[i:i + len(want)] == want]
    if len(starts) != 1:
        raise LocatorError(f"the labels {want} appear {len(starts)} times in figure {loc['figure']!r}")
    value = " ".join(text)
    if loc.get("as"):
        # the labels of one phrase can be separate pieces of the drawing (a subscript, a code drawn
        # letter by letter); `as` may close up the gaps between them and nothing else
        if "".join(loc["as"].split()) != "".join(value.split()):
            raise LocatorError(f"`as` ({loc['as']!r}) differs from the labels by more than white space")
        value = plain(loc["as"])
    return Hit(value=value, raw=" ".join(want), absent=False,
               source=_base(doc, topic=fig["topic"], content_id=fig["content_id"], kind="figure_text",
                            where=f"{fig['number']} {loc['figure']}".strip(), row=" ".join(want)))
