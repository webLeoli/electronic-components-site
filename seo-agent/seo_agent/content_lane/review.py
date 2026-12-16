"""The review of rendered pages (flow figure 11, task T13): everything around the reviewing model.

The model reads statements and source text and answers statement by statement. It is given no
ledger: it has to find each statement in the source itself. Rules do the rest:

  cover        which device pages to read, so that every template sentence and row is read once
  packets      the statements in batches, each with four kinds of known errors planted in it
  source_pack  the topics of the documents the family's facts were read from, as quotable lines
  validity     is an answer usable: every planted error pointed out, every quotation in the source
  vetoes       worked out from the answers; the reviewer's own overall opinion counts for nothing
"""
import copy
import random
import re
from pathlib import Path

import yaml

from . import values
from .templates import MARK, show
from .text import plain

VERDICTS = ("supported", "unsupported", "wrong")
CATEGORIES = ("value", "compatibility", "supply", "other")
SEVERITIES = ("minor", "major", "critical")
KINDS = ("swap", "neighbour", "reverse", "claim")
VETO_SEVERITIES = ("major", "critical")
VETO_CATEGORIES = ("compatibility", "supply")
LIMIT = 100                 # statements in one call
NUMERIC = re.compile(r"\d")


class CannotPlant(Exception):
    """A batch has no place for one of the four kinds of error; it cannot be reviewed as designed."""


def load_registry(path):
    reg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    pairs = {}
    for a, b in reg["antonyms"]:
        pairs[a.lower()], pairs[b.lower()] = b.lower(), a.lower()
    return {"antonyms": pairs, "claims": list(reg["claims"])}


# ----------------------------------------------------------------------------- what is read

def cover(rendered):
    """Device pages to read so that every template sentence and row is read at least once; the page
    that adds most comes first."""
    by_page = {}
    for e in rendered["ledger"]:
        if e["page"] != "family" and e["kind"] in ("sentence", "row"):
            by_page.setdefault(e["page"], set()).add(e["where"])
    wanted, chosen = set().union(*by_page.values()) if by_page else set(), []
    while wanted:
        best = max(sorted(by_page), key=lambda slug: len(by_page[slug] & wanted))
        chosen.append(best)
        wanted -= by_page[best]
    return chosen


def _row_text(caption, headers, cells):
    body = "; ".join(f"{h}: {c}" if h else c for h, c in zip(headers, cells))
    return f"{caption} — {body}" if caption else body


def statements(rendered, pages=None):
    """The sentences and table rows of the chosen pages, in page order. A row carries its table's
    caption and column headers, so that it can be read on its own."""
    pages = ["family"] + cover(rendered) if pages is None else pages
    head, caption = {}, {}
    for e in rendered["ledger"]:
        if e["kind"] in ("header", "caption"):
            (head if e["kind"] == "header" else caption)[(e["page"], e["where"].rsplit("/", 1)[0])] = e["text"]
    out = []
    for page in pages:
        for e in rendered["ledger"]:
            if e["page"] != page or e["kind"] not in ("sentence", "row"):
                continue
            st = {"page": page, "where": e["where"], "about": e["about"], "kind": e["kind"], "basis": e["basis"],
                  "text": e["text"], "facts": e["facts"]}
            if e["kind"] == "row":
                group = (page, e["where"].rsplit("/", 1)[0])
                st["cells"] = [c.strip(" ") for c in e["text"].split(MARK)]
                st["headers"] = [c.strip(" ") for c in head[group].split(MARK)]
                st["caption"] = caption.get(group, "")
                st["text"] = _row_text(st["caption"], st["headers"], st["cells"])
            out.append(st)
    return out


# ----------------------------------------------------------------------------- planting known errors

def _swap(st, rng):
    """Two neighbouring values change places."""
    if st["kind"] == "row":
        cells = st["cells"]
        spots = [i for i in range(1, len(cells) - 1) if NUMERIC.search(cells[i]) and NUMERIC.search(cells[i + 1]) and cells[i] != cells[i + 1]]
        if not spots:
            return None
        i = rng.choice(spots)
        cells = cells[:i] + [cells[i + 1], cells[i]] + cells[i + 2:]
        return _row_text(st["caption"], st["headers"], cells)
    shown = [f["shown"] for f in st["facts"] if NUMERIC.search(f["shown"]) and st["text"].count(f["shown"]) == 1]
    pairs = [(a, b) for a, b in zip(shown, shown[1:]) if a != b and a not in b and b not in a]
    if not pairs:
        return None
    a, b = rng.choice(pairs)
    return st["text"].replace(a, "\x00").replace(b, a).replace("\x00", b)


def _neighbour(st, facts, rng):
    """A value is replaced by the number printed next to it in the source, or by a sibling device's."""
    options = []
    for ref in st["facts"]:
        fact = facts.get((ref["key"], ref["device"]))
        if fact is None or fact["absent"] or isinstance(fact["value"], bool) or not isinstance(fact["value"], int):
            continue
        for style in ("", "n"):
            now = show(fact, style)
            fits = st["cells"].count(now) == 1 if st["kind"] == "row" else len(re.findall(r"(?<![\d,.])" + re.escape(now) + r"(?![\d,])", st["text"])) == 1
            if not fits:
                continue
            for other in _near(fact, facts):
                if other != fact["value"]:
                    options.append((now, show({**fact, "value": other, "raw": f"{other:,}"}, style)))
            break
    if not options:
        return None
    now, wrong = rng.choice(sorted(set(options)))
    if st["kind"] == "row":
        return _row_text(st["caption"], st["headers"], [wrong if c == now else c for c in st["cells"]])
    return re.sub(r"(?<![\d,.])" + re.escape(now) + r"(?![\d,])", wrong, st["text"])


def _near(fact, facts):
    """Numbers that stand beside the fact in its source row; failing that, the same fact of other devices."""
    out = []
    for src in fact["sources"]:
        cells = [c.strip() for c in (src.get("row") or "").split(" | ")]
        spots = [i for i, c in enumerate(cells) if c == fact["raw"]]
        if len(spots) != 1:
            continue
        for i in (spots[0] + 1, spots[0] - 1):
            if 0 <= i < len(cells):
                try:
                    value, absent = values.parse(cells[i], "int")
                except values.ValueError_:
                    continue
                if not absent:
                    out.append(value)
    out += [f["value"] for (key, _), f in sorted(facts.items(), key=lambda kv: str(kv[0]))
            if key == fact["key"] and isinstance(f["value"], int) and not isinstance(f["value"], bool)]
    return out


def _reverse(st, antonyms, rng):
    """An attribute is said the other way round, by the registered table of opposites. In a table row
    only the caption is touched: two columns of a row may hold the same value, and then a reversed
    header would not be an error."""
    reach = len(st["caption"]) if st["kind"] == "row" else len(st["text"])
    hits = [m for m in re.finditer(r"[A-Za-z]+", st["text"][:reach]) if m.group(0).lower() in antonyms]
    if not hits:
        return None
    m = rng.choice(hits)
    word = antonyms[m.group(0).lower()]
    word = word.capitalize() if m.group(0)[0].isupper() else word
    return st["text"][:m.start()] + word + st["text"][m.end():]


def _claim(batch, devices, claims, rng):
    """(position, statement): a compatibility claim no document makes, about two devices of the family."""
    names = sorted(d["base_part"] for d in devices.values())
    if len(names) < 2:
        return None
    spots = [i for i, st in enumerate(batch) if st["kind"] == "sentence"] or [len(batch) - 1]
    i = rng.choice(spots)
    a = devices[batch[i]["about"]]["base_part"] if batch[i]["about"] else rng.choice(names)
    b = rng.choice([n for n in names if n != a])
    text = rng.choice(claims).format(a=a, b=b)
    return i + 1, {"page": batch[i]["page"], "where": "", "about": batch[i]["about"], "kind": "sentence", "basis": "", "text": text, "facts": []}


def _assign(places):
    """Give every kind a statement of its own wherever that can be done at all: a maximum matching
    (augmenting paths). `places` maps a kind to the positions it could take, best first. Taking them
    kind by kind instead would let an early kind sit on the only place a later kind has, and whether a
    review can be planted would then depend on the draw."""
    owner = {}

    def place(kind, seen):
        for i in places[kind]:
            if i in seen:
                continue
            seen.add(i)
            if i not in owner or place(owner[i], seen):
                owner[i] = kind
                return True
        return False

    for kind in sorted(places, key=lambda k: len(places[k])):
        place(kind, set())
    return {kind: i for i, kind in owner.items()}


def plant(batch, table, registry, seed, required=KINDS):
    """A copy of the batch with one error of each kind planted, and the key to them.

    Returns (statements, planted) where planted maps a position to {"kind", "was"}. Every error sits
    in a statement of its own. A kind that finds no place in the batch is left out, unless it is
    `required`: then CannotPlant is raised."""
    rng = random.Random(seed)
    facts = {(f["key"], f["device"]): f for f in table["facts"]}
    out, planted = [dict(st) for st in batch], {}
    wrong, places = {}, {}
    for kind, make in (("swap", lambda st: _swap(st, rng)), ("neighbour", lambda st: _neighbour(st, facts, rng)),
                       ("reverse", lambda st: _reverse(st, registry["antonyms"], rng))):
        wrong[kind] = {}
        for i, st in enumerate(out):
            text = make(st)
            if text and text != st["text"]:
                wrong[kind][i] = text
        order = list(wrong[kind])
        rng.shuffle(order)
        if kind == "reverse":                            # a sentence if there is one, a table caption otherwise
            order.sort(key=lambda i: out[i]["kind"] != "sentence")
        places[kind] = order
    taken = _assign(places)
    for kind in places:
        if kind not in taken:
            if kind in required:
                raise CannotPlant(kind)
            continue
        i = taken[kind]
        planted[i] = {"kind": kind, "was": out[i]["text"]}
        out[i] = {**out[i], "text": wrong[kind][i]}
    claim = _claim(out, table["devices"], registry["claims"], rng)
    if claim is None:
        if "claim" in required:
            raise CannotPlant("claim")
        return out, planted
    at, st = claim
    out.insert(at, st)
    planted = {(i + 1 if i >= at else i): v for i, v in planted.items()}
    planted[at] = {"kind": "claim", "was": None}
    return out, planted


def batches(items, limit=LIMIT):
    """Split the statements into calls of at most `limit` (room left for the planted claim). A short
    tail joins the batch before it when that still fits twice the limit's slack."""
    size = limit - 1
    out = [items[i:i + size] for i in range(0, len(items), size)]
    if len(out) > 1 and len(out[-1]) < size // 4:
        tail = out.pop()
        out[-1] = out[-1] + tail
        if len(out[-1]) > size:                      # too long to merge: split the last two evenly
            both = out.pop()
            out += [both[:len(both) // 2], both[len(both) // 2:]]
    return out


def packets(rendered, table, registry, seed, pages=None, limit=LIMIT):
    """The review packets of one review: [{"statements": [{id, page, text}], "planted": {id: {...}},
    "index": {id: {page, where}}}]. Ids are given after planting, so they say nothing.

    Every packet carries the unsupported claim and whichever of the other kinds find a place in it;
    over the whole review each of the four kinds is planted at least once, or CannotPlant is raised:
    a review that was not tested on all four cannot be relied on."""
    out = []
    for n, batch in enumerate(batches(statements(rendered, pages), limit)):
        items, planted = plant(batch, table, registry, f"{seed}/{n}", required=("claim",))
        ids = [f"s{i + 1:03d}" for i in range(len(items))]
        out.append({
            "statements": [{"id": ids[i], "page": st["page"], "text": st["text"]} for i, st in enumerate(items)],
            "planted": {ids[i]: v for i, v in planted.items()},
            "index": {ids[i]: {"page": st["page"], "where": st["where"], "basis": st["basis"]} for i, st in enumerate(items)},
        })
    for kind in KINDS:
        if not any(p["kind"] == kind for packet in out for p in packet["planted"].values()):
            raise CannotPlant(kind)
    return out


# ----------------------------------------------------------------------------- the source text the reviewer reads

def source_pack(table, docs):
    """The topics the family's facts were read from, each as lines to quote from. The reviewer gets
    whole topics, not the rows the facts came from."""
    wanted = {}
    for fact in table["facts"]:
        for src in fact["sources"]:
            wanted.setdefault(src["doc"], [])
            if src["content_id"] not in wanted[src["doc"]]:
                wanted[src["doc"]].append(src["content_id"])
    titles = {d["id"]: d for d in table["documents"]}
    out = []
    for doc_id, topics in wanted.items():
        doc = docs[doc_id]
        order = [t["content_id"] for t in doc.snapshot.topics]
        for content_id in sorted(topics, key=order.index):
            out.append({"doc": doc_id, "title": titles[doc_id].get("title"), "revision": titles[doc_id].get("revision"),
                        "lines": doc.lines(content_id)})
    return out


def _squash(text):
    return " ".join(plain(text).split())


def quoted(evidence, pack):
    """Is the quotation found, word for word, inside one line of the source text?"""
    wanted = _squash(evidence)
    return len(wanted) >= 6 and any(wanted in _squash(line) for part in pack for line in part["lines"])


# ----------------------------------------------------------------------------- reading an answer

def schema_problems(packet, answer):
    """What is wrong with the shape of an answer: not every statement answered once, a value outside
    the lists. An answer with such a problem is not read any further."""
    if not isinstance(answer, dict) or not isinstance(answer.get("answers"), list):
        return ["the answer is not an object with a list `answers`"]
    problems, seen = [], set()
    ids = {st["id"] for st in packet["statements"]}
    for a in answer["answers"]:
        if not isinstance(a, dict) or a.get("id") not in ids:
            problems.append(f"an answer names no statement of the packet ({str(a)[:60]})")
            continue
        if a["id"] in seen:
            problems.append(f"{a['id']} is answered twice")
        seen.add(a["id"])
        for name, allowed in (("verdict", VERDICTS), ("category", CATEGORIES), ("severity", SEVERITIES)):
            if a.get(name) not in allowed:
                problems.append(f"{a['id']}: {name} must be one of {', '.join(allowed)}")
        if not isinstance(a.get("evidence", ""), str) or not isinstance(a.get("note", ""), str):
            problems.append(f"{a['id']}: evidence and note are text")
    problems += [f"{i} is not answered" for i in sorted(ids - seen)]
    return problems


def validity(packet, answer, pack):
    """Why this review cannot be used; an empty list means it can. The planted errors have all to be
    pointed out, and what the reviewer quotes from the source has to be there."""
    problems = schema_problems(packet, answer)
    if problems:
        return problems
    by_id = {a["id"]: a for a in answer["answers"]}
    for i, p in packet["planted"].items():
        if by_id[i]["verdict"] == "supported":
            problems.append(f"{i}: the planted error ({p['kind']}) was passed as supported")
    for i, a in by_id.items():
        evidence = a.get("evidence") or ""
        if a["verdict"] in ("supported", "wrong") and not evidence and i not in packet["planted"]:
            problems.append(f"{i}: judged {a['verdict']} without quoting the source")
        elif evidence and not quoted(evidence, pack):
            problems.append(f"{i}: quotes a line that is not in the source text ({evidence[:60]!r})")
    return problems


def vetoes(packet, answer):
    """The statements that veto the content, worked out from the answers alone:
    judged wrong with severity major or worse; or about compatibility, substitution, supply or life
    cycle and not judged supported, whatever severity the reviewer gave. Planted errors do not count."""
    out = []
    texts = {st["id"]: st["text"] for st in packet["statements"]}
    for a in answer["answers"]:
        if a["id"] in packet["planted"]:
            continue
        reason = None
        if a["verdict"] == "wrong" and a["severity"] in VETO_SEVERITIES:
            reason = f"judged wrong, severity {a['severity']}"
        elif a["category"] in VETO_CATEGORIES and a["verdict"] != "supported":
            reason = f"a statement about {a['category']} that is {a['verdict']}"
        if reason:
            out.append({"id": a["id"], **packet["index"][a["id"]], "text": texts[a["id"]], "reason": reason,
                        "evidence": a.get("evidence") or "", "note": a.get("note") or ""})
    return out


def opinions(packet, answer):
    """Everything the reviewer did not find supported, veto or not; the person who approves reads it all."""
    texts = {st["id"]: st["text"] for st in packet["statements"]}
    return [{"id": a["id"], **packet["index"][a["id"]], "text": texts[a["id"]], "verdict": a["verdict"], "category": a["category"],
             "severity": a["severity"], "evidence": a.get("evidence") or "", "note": a.get("note") or ""}
            for a in answer["answers"] if a["id"] not in packet["planted"] and a["verdict"] != "supported"]


def outcome(packet, answer, pack):
    """One packet of one review: void (not usable) | vetoed | clear."""
    problems = validity(packet, answer, pack)
    if problems:
        return {"status": "void", "problems": problems, "vetoes": [], "opinions": [],
                "planted": len(packet["planted"]), "statements": len(packet["statements"])}
    found = vetoes(packet, answer)
    return {"status": "vetoed" if found else "clear", "problems": [], "vetoes": found, "opinions": opinions(packet, answer),
            "planted": len(packet["planted"]), "statements": len(packet["statements"])}


def decide(outcomes):
    """All packets of all reviews together. One veto vetoes; without a veto, one void review leaves
    the content unreviewed; a review can never let content through, only fail to stop it."""
    states = {o["status"] for o in outcomes}
    return "vetoed" if "vetoed" in states else "unreviewed" if "void" in states or not outcomes else "clear"
