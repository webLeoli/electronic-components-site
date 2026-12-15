"""Checks a value has to pass before it becomes a fact."""
import ast
import re


class RelationError(Exception):
    pass


# ---------------------------------------------------------------------------------------------
# The second rendition: the official PDF of the same publication prints each table row on a line.
# A table read from the HTML is accepted only when its rows are found, in order, under the same
# caption in the PDF. A grid that was put together wrongly (a shifted column, a lost cell) does
# not line up.
# ---------------------------------------------------------------------------------------------

CAPTION = re.compile(r"^\s*Table\s+[\d.-]*\d[.:]\s+(\S.*)$")      # "Table 4.  Title" or "Table 5-14: Title"


def row_pattern(cells):
    """Regex for one printed row, from (text, spans several rows) per cell.

    Single-token cells must stand in order, next to each other where they are neighbours in the
    row. A cell of several words may be wrapped over lines, and a cell that spans rows may be
    printed beside any of them, so those match anything."""
    out, gap = "", None
    for text, spans in cells:
        if spans or not text or any(ch.isspace() for ch in text):
            if out:
                gap = r"\s+(?:\S+\s+)*?"
            continue
        out += (gap or r"\s+" if out else r"(?<!\S)") + re.escape(text)
        gap = None
    return re.compile(out + r"(?!\S)") if out else None


def _captions(lines, title):
    """Indexes of the lines that print this table's caption (the numbering may differ between renditions)."""
    title = " ".join(title.split())
    out = []
    for i, line in enumerate(lines):
        m = CAPTION.match(line)
        if not m:
            continue
        here = " ".join(m.group(1).split())
        longer = " ".join((here + " " + " ".join(lines[i + 1:i + 3])).split())     # a long caption wraps
        if here == title or here.startswith(title + " ") or (len(here.split()) >= 4 and longer.startswith(title)):
            out.append(i)
    return out


def align_with_pdf(table, lines):
    """Find every body row of `table` in the PDF text, in order, after the table's caption.

    Returns (line index per body row, or None for a row with nothing to find it by; problem or "")."""
    if not table.title:
        return None, "the table has no caption to find it by in the PDF"
    starts = _captions(lines, table.title)
    if not starts:
        return None, "the PDF has no caption for this table"
    problem = ""
    for start in starts:                              # the caption can come twice (a list of tables)
        found, pos, problem = [], start + 1, ""
        end = next((i for i in range(start + 1, len(lines)) if CAPTION.match(lines[i]) and i not in starts), len(lines))
        for r in range(len(table.body)):
            own = [c for c in table.cells_in(r, range(table.width)) if c.row == r]
            pattern = row_pattern([(c.text, c.rowspan > 1) for c in own])
            if pattern is None:
                found.append(None)
                continue
            hit = next((i for i in range(pos, end) if pattern.search(lines[i])), None)
            if hit is None:
                problem = f"row {r + 1} ({' | '.join(c.text for c in own)}) is not printed in order under the PDF caption"
                break
            found.append(hit)
            pos = hit + 1
        if not problem:
            return found, ""
    return None, problem


def pdf_row(doc, hit):
    """(printed PDF line of the row a value was read from, "") or (None, why it could not be checked)."""
    lines = doc.pdf_lines
    if lines is None:
        return None, "the document has no PDF rendition"
    if hit.table is None:
        return None, "not a table"
    cache = doc.__dict__.setdefault("_pdf_alignment", {})
    key = (hit.table.content_id, hit.table.index, hit.table.part)
    if key not in cache:
        cache[key] = align_with_pdf(hit.table, lines)
    found, problem = cache[key]
    if problem:
        return None, problem
    if found[hit.row] is None:
        return None, "the row has no single-token cell to find it by"
    return " ".join(lines[found[hit.row]].split()), ""


# ---------------------------------------------------------------------------------------------
# Arithmetic between facts. Used for relations (a comparison that must hold) and for derived
# facts (a sum of facts). Only fact keys, whole numbers, + - *, max() and min().
# ---------------------------------------------------------------------------------------------

NOT_ALLOWED = "only fact keys, whole numbers, + - *, max(), min() and one comparison are allowed"


def _key(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        raise RelationError(NOT_ALLOWED)
    return ".".join([node.id] + parts[::-1])


def _tree(expr):
    try:
        return ast.parse(expr, mode="eval").body
    except SyntaxError:
        raise RelationError(f"cannot read {expr!r}") from None


def _comparison(expr):
    tree = _tree(expr)
    if not (isinstance(tree, ast.Compare) and len(tree.ops) == 1 and isinstance(tree.ops[0], (ast.Eq, ast.LtE, ast.GtE))):
        raise RelationError("a relation is one comparison with ==, <= or >=")
    return tree


def _is_call(node):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("max", "min")
            and node.args and not node.keywords)


def _keys(node):
    if isinstance(node, ast.Compare):
        yield from _keys(node.left)
        for other in node.comparators:
            yield from _keys(other)
    elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)):
        yield from _keys(node.left)
        yield from _keys(node.right)
    elif _is_call(node):
        for arg in node.args:
            yield from _keys(arg)
    elif isinstance(node, (ast.Name, ast.Attribute)):
        yield _key(node)
    elif not (isinstance(node, ast.Constant) and type(node.value) is int):
        raise RelationError(NOT_ALLOWED)


def relation_keys(expr):
    """Fact keys a relation names."""
    return sorted(set(_keys(_comparison(expr))))


def expression_keys(expr):
    """Fact keys an arithmetic expression (no comparison) names."""
    tree = _tree(expr)
    if isinstance(tree, ast.Compare):
        raise RelationError("a derived value is arithmetic, not a comparison")
    return sorted(set(_keys(tree)))


class _Missing(Exception):
    pass


def _value(node, lookup):
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, (ast.Name, ast.Attribute)):
        value = lookup(_key(node))
        if value is None:
            raise _Missing(_key(node))
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise RelationError(f"{_key(node)} is not a number")
        return value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)):
        a, b = _value(node.left, lookup), _value(node.right, lookup)
        return a + b if isinstance(node.op, ast.Add) else a - b if isinstance(node.op, ast.Sub) else a * b
    if _is_call(node):
        values = [_value(arg, lookup) for arg in node.args]
        return max(values) if node.func.id == "max" else min(values)
    raise RelationError(NOT_ALLOWED)


def value_of(expr, lookup):
    """Value of an arithmetic expression. lookup(key) gives a number, or None when the fact is not in
    the table. Returns (value, None) or (None, the key that is missing)."""
    expression_keys(expr)
    try:
        return _value(_tree(expr), lookup), None
    except _Missing as err:
        return None, str(err)


def holds(expr, lookup):
    """Does the relation hold? Returns (True | False, None) or (None, the key that is missing)."""
    tree = _comparison(expr)
    relation_keys(expr)
    try:
        left, right = _value(tree.left, lookup), _value(tree.comparators[0], lookup)
    except _Missing as err:
        return None, str(err)
    op = tree.ops[0]
    return (left == right if isinstance(op, ast.Eq) else left <= right if isinstance(op, ast.LtE) else left >= right), None
