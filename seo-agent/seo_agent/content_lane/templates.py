"""Sentence templates (flow figure 11, the steps done by rule): validate, render, keep the ledger.

A template is written by a model (task T12) or a person. It holds no value: every number, part
number and quotation on the page comes from the fact table through a placeholder.

  {res.alm}        the value of a fact (with its unit when it has one; a quotation gets quotation marks)
  {res.alm:n}      the bare number, allowed only in a table whose header or row label prints the unit
  {pkg.x.gpio:d}   a dash where the document says "not offered" (without :d such a sentence or row is left out)
  {family.use:q}   a text value in quotation marks, as the manufacturer's own words
  {family.use:doc} the registered title and revision of the document the fact was read from
  {device}         the base part of the page; {member}, {option}, ... its parameters
  {pkg}            a variable of `each`, filled before anything else

Blocks hold paragraphs of sentences and tables. A sentence states its basis:
  facts       it shows at least one fact
  inference   it follows from the facts listed in `from`; a person has to confirm it before it is published
  editorial   a transition or advice that states nothing about the devices

Where a sentence goes is worked out, not declared: a paragraph or table that rests on a device-level
fact goes to the device pages, one that rests on family-level facts only goes to the family page,
once. A paragraph may not mix the two. Two options change what is printed:
  "all": true            on a paragraph: printed with every one of its sentences, or not at all
  "across": "devices"    on a table: it goes to the family page, with one row per device for every
                         row that names {device}
"""
import hashlib
import json
import re
from dataclasses import dataclass, field

from . import facts as facts_mod
from .facts import combinations, expand

FACT = re.compile(r"\{([a-z][a-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+)(?::([a-z]+))?\}")
PARAM = re.compile(r"\{([a-z_]+)\}")
MARK = "\x1f"            # between the cells of a row while it is handled as one text (Python counts it as white space,
SEP = f" {MARK} "        # so never strip() or split() to find it)
BASES = ("facts", "inference", "editorial")
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+/'-]*")
TOKEN = re.compile(r"\d+(?:,\d{3})+(?:\.\d+)?|[A-Za-z0-9][A-Za-z0-9.+/'-]*")     # 15,200 is one token, not two

# Words that make a statement about fit, substitution, supply or life cycle. A sentence with one of them
# may not be editorial: it has to rest on facts or be an inference a person confirms.
SENSITIVE = re.compile(
    r"\b(compatib\w*|interchang\w*|replac\w*|substitut\w*|alternat\w*|migrat\w*|cross[- ]referenc\w*|second[- ]sourc\w*|"
    r"availab\w*|lead[- ]times?|stock\w*|shortage\w*|allocat\w*|obsole\w*|discontinu\w*|end[- ]of[- ]life|lifecycle|life cycle|"
    r"last[- ]time[- ]buy|nrnd|not recommended for new designs|same footprint|pin[- ]for[- ]pin|footprint)\b", re.I)
# Wording that is never used, whatever it rests on.
BANNED = ["drop-in", "pin-compatible", "pin compatible", "equivalent", "guarantee", "guaranteed", "in stock", "eol",
          "best-in-class", "industry-leading", "cutting-edge", "cheapest", "lowest price", "genuine", "authentic",
          "original and new", "100%"]
NUMBER_WORDS = re.compile(r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twice|thrice|double|triple|"
                          r"half|dozen|hundred|thousand|million|single|couple|several|few|many|most)\b", re.I)
QUOTE_MARKS = re.compile("[\"“”‘’«»]")


class TemplateError(Exception):
    pass


@dataclass
class Problem:
    code: str
    where: str
    message: str

    def __str__(self):
        return f"{self.code} {self.where}: {self.message}"


# ----------------------------------------------------------------------------- the fact table as the template sees it

class View:
    """A fact table indexed for one device (or for the family page, device None)."""

    def __init__(self, table):
        self.table = table
        self.by = {}
        for fact in table["facts"]:
            self.by.setdefault(fact["key"], {})[fact["device"]] = fact
        self.devices = table["devices"]
        self.order = sorted(self.devices, key=lambda slug: self.devices[slug]["base_part"])
        self.documents = {d["id"]: d for d in table.get("documents") or []}
        self.withheld = {r["key"] for r in table.get("refused") or []}      # read, then kept out by a check

    def known(self, key):
        """A key the fact table has, or had and keeps out; a template may name either."""
        return key in self.by or key in self.withheld

    def level(self, key):
        """'device', 'family' or None when no device has such a fact."""
        entries = self.by.get(key)
        return None if not entries else "family" if None in entries else "device"

    def get(self, key, slug):
        entries = self.by.get(key) or {}
        return entries.get(slug) or entries.get(None)

    def params(self, slug):
        if slug is None:
            return {}
        device = self.devices[slug]
        return {"device": device["base_part"], **{k: v for k, v in device.items() if k != "base_part"}}


def show(fact, style=""):
    """How a fact is printed on a page. Styles (letters after a colon): n the bare number without its
    unit, d a dash where the fact says 'not offered', q in quotation marks (the manufacturer's words)."""
    value = fact["value"]
    if fact["absent"]:
        return "—"
    if fact["sources"] and fact["sources"][0]["kind"] == "quote" or ("q" in style and isinstance(value, str)):
        return "“" + value + "”"
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    text = f"{value:,}" if isinstance(value, int) else fact["raw"]
    unit = fact.get("unit") or ""
    if "n" in style or not unit:
        return text
    return text + unit if unit == "K" else f"{text} {unit}"


def cite(fact, documents):
    """The document a fact was read from, by its registered title and revision ({key:doc})."""
    doc = documents.get(fact["sources"][0]["doc"]) if fact["sources"] else None
    if not doc or not doc.get("title"):
        raise TemplateError(f"{fact['key']}: the document it was read from has no registered title")
    return f"{doc['title']}, revision {doc['revision']}"


def context(fact):
    """Printed words around a fact: its table's title, the labels of its row, its column headers, or the
    quotation itself. A name typed into a template has to be found here."""
    parts = []
    for src in fact["sources"]:
        if src["kind"] == "cell":
            parts += [src.get("where", ""), src.get("row_label", ""), src.get("column", "")]
        else:
            parts += [src.get("where", ""), src.get("row", "")]
    return " ".join(parts)


def stems(text):
    """The sensitive words of a text, cut to a stem ('migration' and 'migrate' are one subject)."""
    return {m.group(0).lower()[:6] for m in SENSITIVE.finditer(text)}


# ----------------------------------------------------------------------------- walking a template

@dataclass
class Unit:
    """One sentence or one table row, unfolded from `each`."""
    where: str                  # "resources/p2/s1"
    kind: str                   # sentence | row | header | caption
    text: str                   # still with fact and parameter placeholders (SEP joins the cells of a row)
    basis: str = ""
    item: dict = field(default_factory=dict)
    variables: dict = field(default_factory=dict)

    @property
    def refs(self):
        """(key, style) of every fact placeholder, in order."""
        return [(m.group(1), m.group(2) or "") for m in FACT.finditer(self.text)]

    @property
    def keys(self):
        return [key for key, _ in self.refs]

    @property
    def rests_on(self):
        """Every fact the unit needs: shown, cited, inferred from, or asked for by `when`."""
        return self.keys + list(self.item.get("from") or []) + ([self.item["when"]] if self.item.get("when") else [])

    @property
    def params(self):
        return [m.group(1) for m in PARAM.finditer(FACT.sub("", self.text))]

    @property
    def typed(self):
        """The text a person or model typed, placeholders removed."""
        return PARAM.sub(" ", FACT.sub(" ", self.text)).replace(MARK, " ")


@dataclass
class Group:
    """A paragraph or a table: the smallest thing that is placed on a page as a whole."""
    where: str
    kind: str                   # paragraph | table
    units: list
    whole: bool = False         # a paragraph with "all": printed with every sentence or not at all
    across: bool = False        # a table with "across": "devices": on the family page, one row per device


def _groups(block):
    for n, item in enumerate(block.get("items") or [], 1):
        if "p" in item:
            units = []
            for k, sentence in enumerate(item["p"], 1):
                for j, one in enumerate(expand(sentence)):
                    units.append(Unit(f"{block['id']}/p{n}/s{k}" + (f".{j + 1}" if sentence.get("each") else ""), "sentence",
                                      one.get("text") or "", one.get("basis") or "", one, _variables(sentence, j)))
            yield Group(f"{block['id']}/p{n}", "paragraph", units, whole=bool(item.get("all")))
        elif "table" in item:
            table, units = item["table"], []
            where = f"{block['id']}/t{n}"
            units.append(Unit(where + "/head", "header", SEP.join(table.get("columns") or []), item={}))
            if table.get("caption"):
                units.append(Unit(where + "/caption", "caption", table["caption"], item={}))
            for k, row in enumerate(table.get("rows") or [], 1):
                for j, one in enumerate(expand(row)):
                    units.append(Unit(f"{where}/r{k}" + (f".{j + 1}" if row.get("each") else ""), "row",
                                      SEP.join(one.get("cells") or []), "facts", one, _variables(row, j)))
            if table.get("across") not in (None, "devices"):
                raise TemplateError(f"{where}: a table goes across 'devices' or across nothing")
            yield Group(where, "table", units, across=table.get("across") == "devices")
        else:
            raise TemplateError(f"{block.get('id')}: item {n} is neither a paragraph nor a table")


def _variables(item, index):
    return combinations(item["each"])[index] if item.get("each") else {}


def _level(view, group):
    """Where a group goes, from the facts its sentences and rows rest on:
    device (every device page) | family (the family page, once) | across (the family page, a row per
    device) | mixed | none."""
    levels = {view.level(key) for unit in group.units for key in unit.rests_on} - {None}
    if not levels:
        return "none"
    if group.across:
        return "across"
    return "mixed" if len(levels) > 1 else levels.pop()


# ----------------------------------------------------------------------------- validation of a template

ARTICLE = re.compile(r"\b(an?)\s+\{device\}", re.I)        # "a {device}" reads wrongly for half the part numbers
DOCUMENT_WORDS = re.compile(r"\b(handbooks?|data ?sheets?|device overview|user guides?|application notes?|errata|pin-?out files?)\b", re.I)


def validate(template, table):
    """Problems of a template against a fact table. An empty list means it may be rendered."""
    view, problems = View(table), []
    params = {name for device in view.devices.values() for name in device} | {"device"}
    add = lambda code, where, message: problems.append(Problem(code, where, message))
    seen = set()
    for block in template.get("blocks") or []:
        name = str(block.get("id"))
        if not block.get("id") or block["id"] in seen:
            add("T0", name, "a block needs an id of its own")
        seen.add(block.get("id"))
        try:
            groups = list(_groups(block))
        except TemplateError as err:
            add("T0", name, str(err))
            continue
        levels = [(group, _level(view, group)) for group in groups]
        for heading, on_page in (("heading", ("device",)), ("family_heading", ("family", "across"))):
            text = block.get(heading) or ""
            typed = PARAM.sub(" ", FACT.sub(" ", text))
            if FACT.search(text) or re.search(r"\d", typed) or QUOTE_MARKS.search(text):
                add("T1", f"{name}/{heading}", "a heading holds no fact, number or quotation")
            if heading == "family_heading" and PARAM.search(text):
                add("T1", f"{name}/{heading}", "the family page has no device to name")
            if ARTICLE.search(text):
                add("T9", f"{name}/{heading}", "an article before {device} cannot be right for every part number; write 'the {device}'")
            for phrase in _banned(typed):
                add("T6", f"{name}/{heading}", f"uses the wording {phrase!r}")
            under = [u for group, level in levels if level in on_page for u in group.units]
            for stem in sorted(stems(typed) - _backing(view, under)):
                add("T5", f"{name}/{heading}", f"promises something about {stem!r}..., and nothing under it is an inference "
                                               f"or the manufacturer's own words on that")
            if not text and under:
                add("T1", f"{name}/{heading}", "content is placed under it, so the heading cannot be empty")
        for group, level in levels:
            if level == "mixed":
                add("T7", group.where, "rests on device-level and family-level facts at once; split it")
            if level == "none":
                add("T7", group.where, "rests on no fact at all")
            if group.kind == "paragraph" and not any(u.basis == "facts" for u in group.units):
                add("T7", group.where, "a paragraph needs at least one sentence that shows a fact")
            for unit in group.units:
                _validate_unit(unit, view, params, level, group.units, add)
    return problems


def _banned(typed):
    lowered = " " + " ".join(typed.lower().split()) + " "
    return [phrase for phrase in BANNED if re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", lowered)]


def _backing(view, units):
    """The sensitive subjects a set of sentences may stand for: those of an inference (a person confirms
    it) and those the manufacturer's own words, shown as a fact, speak of."""
    backed = set()
    for unit in units:
        if unit.basis == "inference":
            backed |= stems(unit.typed)
        for key in unit.keys:
            for fact in (view.by.get(key) or {}).values():
                if isinstance(fact["value"], str):
                    backed |= stems(fact["value"])
    return backed


def _validate_unit(unit, view, params, level, group, add):
    typed, where = unit.typed, unit.where
    if unit.kind == "sentence":
        if unit.basis not in BASES:
            add("T2", where, f"basis must be one of {', '.join(BASES)}")
        if unit.basis == "facts" and not any(style != "doc" for _, style in unit.refs):
            add("T2", where, "is marked as resting on facts but shows none")
        if unit.basis == "editorial" and (unit.keys or unit.item.get("from")):
            add("T2", where, "an editorial sentence shows no fact")
        if unit.basis == "inference":
            if not unit.item.get("from") or not unit.item.get("id"):
                add("T2", where, "an inference names the facts it follows from and has an id a person can confirm")
            if unit.keys:
                add("T2", where, "an inference shows no value itself; state the facts in a sentence of their own")
        if unit.basis == "editorial" and SENSITIVE.search(typed):
            add("T5", where, f"speaks of {SENSITIVE.search(typed).group(0)!r}: that cannot be editorial")
    for key in unit.rests_on:
        if not view.known(key):
            add("T3", where, f"no device has a fact {key}")
    for name in unit.params:
        if name not in params:
            add("T3", where, f"{{{name}}} is neither a device parameter nor a variable of `each`")
    if level == "family" and unit.params:
        add("T7", where, "names the device but rests on family-level facts only")
    if level == "across":
        device_row = unit.kind == "row" and any(view.level(key) == "device" for key in unit.rests_on)
        if device_row and "device" not in unit.params:
            add("T7", where, "a row of a table across devices names its device with {device}")
        if not device_row and unit.params:
            add("T7", where, "names a device where the family page has none")
    # nothing typed by hand that looks like a value
    if QUOTE_MARKS.search(typed):
        add("T4", where, "quotation marks are typed by hand; a quotation comes from a fact")
    if unit.kind in ("sentence", "caption") and NUMBER_WORDS.search(typed):
        add("T4", where, f"a quantity is written out by hand ({NUMBER_WORDS.search(typed).group(0)!r})")
    if DOCUMENT_WORDS.search(typed):
        add("T4", where, f"names a document by hand ({DOCUMENT_WORDS.search(typed).group(0)!r}); {{key:doc}} prints the registered title")
    for phrase in _banned(typed):
        add("T6", where, f"uses the wording {phrase!r}")
    if ARTICLE.search(unit.text):
        add("T9", where, "an article before {device} cannot be right for every part number; write 'the {device}'")
    # a typed name with a digit in it (DDR3, M10K, 18 x 18) has to be printed beside one of the facts shown here
    related = [f for u in ([unit] if unit.kind in ("sentence", "row") else group) for key in u.keys + list(u.item.get("from") or [])
               for f in (view.by.get(key) or {}).values()]
    printed = " ".join(context(f) for f in related) + " " + " ".join(str(v) for v in unit.variables.values())
    for token in TOKEN.findall(typed):
        token = token.strip(".'")
        if re.search(r"\d", token) and not re.search(r"(?<![A-Za-z0-9])" + re.escape(token) + r"(?![A-Za-z0-9])", printed):
            add("T4", where, f"{token!r} is typed by hand and is not printed beside the facts shown here")
    # a variable of `each` shown as text has to name the fact it stands beside
    beside = {key: set(WORD.findall(" ".join(context(f) for f in (view.by.get(key) or {}).values()))) | set(key.split("."))
              for key in unit.keys}
    for name, value in unit.variables.items():
        shown = re.search(r"(?<![A-Za-z0-9.])" + re.escape(str(value)) + r"(?![A-Za-z0-9.])", typed)
        if shown and not any(set(WORD.findall(str(value))) <= words for words in beside.values()):
            add("T4", where, f"shows {value!r} from `each` without a fact that it belongs to")
    shown_keys = {key for key, style in unit.refs if style != "doc"}
    for key, style in unit.refs:
        fact = next(iter((view.by.get(key) or {}).values()), None)
        if style == "doc":
            if key not in shown_keys:
                add("T8", where, f"cites the document of {key} without showing that fact")
            continue
        if set(style) - set("ndq"):
            add("T3", where, f"unknown style :{style}")
        if "d" in style and unit.kind != "row":
            add("T8", where, f"{key}: a dash for 'not offered' belongs in a table, not in a sentence")
        if "n" in style and fact is not None and fact.get("unit"):
            header = " ".join(u.text for u in group if u.kind in ("header", "caption")) + " " + unit.typed
            if unit.kind != "row" or fact["unit"] not in header:
                add("T8", where, f"{key} is shown without its unit {fact['unit']!r}, which the table does not print either")


# ----------------------------------------------------------------------------- rendering

def _applies(unit, params):
    only = unit.item.get("only") or {}
    return all(params.get(k) in ([v] if isinstance(v, str) else v) for k, v in only.items())


def _fill(unit, view, slug, params, publish, used):
    """The text of a unit for one device (or none), or None when a fact it needs is missing, says
    'not offered' without a dash style, or still waits for a person. `used` collects the facts."""
    for key, style in unit.refs + [(key, "") for key in unit.rests_on if key not in unit.keys]:
        fact = view.get(key, slug)
        if fact is None or (fact["absent"] and "d" not in style and style != "doc") or (publish and not facts_mod.usable(fact)):
            return None

    def fact_text(match):
        fact, style = view.get(match.group(1), slug), match.group(2) or ""
        used.append(fact)
        return cite(fact, view.documents) if style == "doc" else show(fact, style)

    def param_text(match):
        if match.group(1) not in params:
            raise TemplateError(f"{unit.where}: no value for {{{match.group(1)}}}")
        return params[match.group(1)]

    for key in unit.rests_on:
        if key not in unit.keys:
            used.append(view.get(key, slug))
    return PARAM.sub(param_text, FACT.sub(fact_text, unit.text))


def text_sha(text):
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:16]


def content_sha(rendered):
    """The pages as they would be published, as one number. A review or an approval is recorded for
    this number and counts for nothing else: change one value, one word or one source and it is void."""
    pages = {"family": rendered["family"], "devices": rendered["devices"]}
    return hashlib.sha256(json.dumps(pages, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def inference_holds(unit, view, confirmed):
    """Did a person confirm this inference: same id, same wording, against the revisions of the
    documents now registered? A changed sentence or a new revision asks again."""
    digests = {doc: d.get("digest") for doc, d in view.documents.items()}
    for c in confirmed:
        if (c.get("inference") == unit.item.get("id") and c.get("text") == text_sha(unit.text) and c.get("by")
                and (c.get("digests") or {}) == digests):
            return True
    return False


def render(template, table, confirmed_inferences=(), publish=True):
    """Render every page of the family.

    Returns {"family": page, "devices": {slug: page}, "ledger": [...]}. A page has blocks (a heading
    and items: {"p": [sentences]} or {"table": {...}}) and the documents its facts were read from.
    The ledger has one entry per sentence and table row printed: where it stands, on which page,
    which device it is about, its basis, and the facts it shows. With publish=False, facts and
    inferences that still wait for a person are printed too and marked in the ledger; such a
    rendering is for review only."""
    view = View(table)
    pages = {None: {"blocks": [], "sources": []}, **{slug: {"blocks": [], "sources": []} for slug in view.order}}
    ledger = []
    for block in template.get("blocks") or []:
        for group in _groups(block):
            level = _level(view, group)
            for page_slug in ({"family": [None], "across": [None], "device": view.order}.get(level) or []):
                out, entries, complete = [], [], True
                for unit in group.units:
                    spread = level == "across" and unit.kind == "row" and "device" in unit.params
                    for about in (view.order if spread else [page_slug]):
                        params, used = view.params(about), []
                        if not _applies(unit, params):
                            continue
                        waiting = unit.basis == "inference" and not inference_holds(unit, view, confirmed_inferences)
                        text = None if waiting and publish else _fill(unit, view, about, params, publish, used)
                        if text is None:
                            complete = complete and unit.kind != "sentence"
                            continue
                        out.append((unit, text))
                        entry = {"where": unit.where, "page": page_slug or "family", "about": about, "kind": unit.kind,
                                 "basis": unit.basis, "text": text,
                                 "facts": [{"key": f["key"], "device": f["device"], "shown": show(f)} for f in used],
                                 "docs": sorted({src["doc"] for f in used for src in f["sources"]}),
                                 "waiting": waiting or any(not facts_mod.usable(f) for f in used)}
                        if unit.basis == "inference":
                            entry.update(inference=unit.item["id"], template_text=text_sha(unit.text))
                        entries.append(entry)
                item = None if group.whole and not complete else _assemble(group.kind, out)
                if item is None:
                    continue
                ledger += entries
                page = pages[page_slug]
                if not page["blocks"] or page["blocks"][-1]["id"] != block["id"]:
                    heading = block.get("family_heading" if page_slug is None else "heading") or ""
                    params = view.params(page_slug)
                    page["blocks"].append({"id": block["id"], "heading": PARAM.sub(lambda m: params.get(m.group(1), ""), heading),
                                           "items": []})
                page["blocks"][-1]["items"].append(item)
    for entry in ledger:
        sources = pages[None if entry["page"] == "family" else entry["page"]]["sources"]
        for doc in entry["docs"]:
            if doc not in sources:
                sources.append(doc)
    for page in pages.values():
        page["sources"] = [{k: view.documents[doc].get(k) for k in ("id", "title", "revision", "url")}
                           for doc in view.documents if doc in page["sources"]]
    return {"family": pages[None], "devices": {slug: pages[slug] for slug in view.order}, "ledger": ledger}


def _cells(text):
    return [cell.strip(" ") for cell in text.split(MARK)]


def _assemble(kind, out):
    """A paragraph needs a sentence that shows a fact; a table needs a row."""
    if kind == "paragraph":
        if not any(unit.basis == "facts" for unit, _ in out):
            return None
        return {"p": [text for _, text in out]}
    rows = [_cells(text) for unit, text in out if unit.kind == "row"]
    head = next((_cells(text) for unit, text in out if unit.kind == "header"), None)
    if not rows or head is None:
        return None
    caption = next((text for unit, text in out if unit.kind == "caption"), "")
    return {"table": {"caption": caption, "columns": head, "rows": rows}}


def page_text(page):
    """A page as plain text (headings, sentences, table cells), for checks that read what a visitor reads."""
    lines = []
    for block in page["blocks"]:
        lines.append(block["heading"])
        for item in block["items"]:
            if "p" in item:
                lines.append(" ".join(item["p"]))
            else:
                t = item["table"]
                lines += [t["caption"], " | ".join(t["columns"])] + [" | ".join(row) for row in t["rows"]]
    return "\n".join(line for line in lines if line)


def markdown(page, title=""):
    """A page as Markdown, for a person to read."""
    lines = [f"# {title}", ""] if title else []
    for block in page["blocks"]:
        lines += [f"## {block['heading']}", ""]
        for item in block["items"]:
            if "p" in item:
                lines += [" ".join(item["p"]), ""]
            else:
                t = item["table"]
                bar = lambda cells: "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"
                lines += ([f"*{t['caption']}*", ""] if t["caption"] else []) + [bar(t["columns"]), bar(["---"] * len(t["columns"]))]
                lines += [bar(row) for row in t["rows"]] + [""]
        if block.get("link"):
            lines += [f"→ [{block['link']['text']}]({block['link']['href']})", ""]
    if page.get("sources"):
        lines += ["Sources:", ""] + [f"- {s['title']}, revision {s['revision']} ({s['url']})" for s in page["sources"]] + [""]
    return "\n".join(lines)
