"""How printed text is read out of an official page.

One reading is used everywhere in this lane (cells, captions, prose, figure captions), so a locator
and the place it points at are compared like with like:

  - text inside inline elements joins without a gap (I<sup>2</sup>C reads I2C), block elements and
    line breaks separate;
  - trademark signs are dropped, a run of white space is one space;
  - the stray space that markup leaves before , . ; : ) and after ( is dropped;
  - footnote references are taken out of the text and returned as notes.
"""
import re

BLOCKS = {"p", "li", "ul", "ol", "dl", "dd", "dt", "div", "br", "table", "caption", "thead", "tbody", "tr", "td", "th",
          "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "pre", "hr", "figure", "figcaption", "embed"}
SKIP = {"script", "style", "template"}

_MARKS = re.compile("[®™©]")
_MARK_GAP = re.compile("[®™]\\s+(?=[-,.;:)\\]])")     # "Arm(R) -based" is printed "Arm(R)-based"
_BEFORE = re.compile(r"\s+([,.;:)\]])")
_AFTER = re.compile(r"([(\[])\s+")


def plain(text):
    text = _MARK_GAP.sub("", text.replace(" ", " "))
    text = " ".join(_MARKS.sub("", text).split())
    return _AFTER.sub(r"\1", _BEFORE.sub(r"\1", text))


def text_of(node):
    """Plain text of an element."""
    parts = []

    def walk(n):
        for child in n.iter(include_text=True):
            tag = child.tag
            if tag == "-text":
                parts.append(child.text_content or "")
            elif tag and not tag.startswith("-") and tag not in SKIP:
                gap = " " if tag in BLOCKS else ""
                parts.append(gap)
                walk(child)
                parts.append(gap)

    walk(node)
    return plain("".join(parts))


def is_footnote_mark(sup):
    """A footnote reference is a superscript that is marked as one (DITA output wraps it in a span
    named fnsrc_N), holds a link, or is a bracketed number. Other superscripts (exponents, units,
    trademark signs) are part of the text and stay."""
    wrap = sup.parent.attributes if sup.parent is not None else {}
    if (wrap.get("name") or "").startswith("fnsrc_") or (wrap.get("data-section") or "").startswith("fntarg_"):
        return True
    mark = plain(sup.text())
    return sup.css_first("a") is not None or (mark.startswith("(") and mark.endswith(")") and mark[1:-1].isdigit())


def take_footnotes(node):
    """Remove footnote references from the element. Returns their marks in document order."""
    notes = []
    for sup in node.css("sup"):
        if is_footnote_mark(sup):
            notes.append(plain(sup.text()))
            sup.replace_with(" ")          # the mark may be all that separates two words
    return notes
