"""Two devices a person decided to keep on separate pages (design §10 item 14, a decision of lane C).

Keeping both asks two things of each page of the pair: it says how its device differs from the
other one, and it links to the other page. Both are worked out here by rule from the fact table;
no model writes any of it.

The rows are the facts that both devices have, that a page may state, and whose values differ.
Nothing is said about a fact only one of the two has: that the other device lacks it is not
something a document was read to say. A pair without such a row cannot say how it differs, gets no
block, and stays stopped in the rollout dry-run.

The words around the rows (heading, the sentence before the table, the first column's header) are
registered with the page type. A row's label is the fact's own label from the locators.
"""
import copy
import datetime
import re
from pathlib import Path

import yaml

from . import facts as facts_mod
from . import templates
from .templates import SEP, show

BLOCK = "twin"
WORDING = ("heading", "intro", "column")
PLACE = re.compile(r"\{([^{}]*)\}")
NAMES = ("device", "twin")


class DecisionError(Exception):
    """The record of a decision, or the wording registered for it, cannot be used as it stands."""


def typed_problems(text):
    """Why a piece of fixed wording may not be printed: the rules a template's typed text is held to."""
    problems = []
    bare = PLACE.sub(" ", text)
    if re.search(r"\d", bare):
        problems.append("holds a digit")
    if templates.QUOTE_MARKS.search(bare):
        problems.append("holds a quotation mark")
    if templates.stems(bare):
        problems.append(f"speaks of {sorted(templates.stems(bare))[0]!r}..., which only a fact or a confirmed inference may")
    if templates._banned(bare):
        problems.append(f"uses wording that is never used ({templates._banned(bare)[0]!r})")
    return problems


def wording_problems(wording):
    problems = []
    if not isinstance(wording, dict):
        return ["the page type registers no wording for device pairs (`twins`: heading, intro, column)"]
    for name in WORDING:
        text = wording.get(name)
        if not isinstance(text, str) or not text.strip():
            problems.append(f"`{name}` is missing")
            continue
        unknown = sorted(set(PLACE.findall(text)) - set(NAMES))
        if unknown or text.count("{") != len(PLACE.findall(text)) or text.count("}") != len(PLACE.findall(text)):
            problems.append(f"`{name}` may hold {{device}} and {{twin}} and no other placeholder")
        problems += [f"`{name}` {why}" for why in typed_problems(text)]
    if isinstance(wording.get("intro"), str) and not {"device", "twin"} <= set(PLACE.findall(wording["intro"])):
        problems.append("`intro` has to name both devices ({device} and {twin})")
    return problems


def load(family_dir):
    """The family's decision on device pairs: {"pairs": [(a, b), ...], "by", "on"}, or None when
    nobody decided anything. Raises DecisionError when the record is there and cannot be used."""
    path = Path(family_dir) / "decisions.yaml"
    if not path.exists():
        return None
    try:
        record = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    except yaml.YAMLError as err:
        raise DecisionError(f"decisions.yaml cannot be read: {err}") from None
    twins = (record or {}).get("twins") if isinstance(record, dict) else None
    if twins is None:
        return None
    problems = []
    if not isinstance(twins, dict):
        raise DecisionError("decisions.yaml: `twins` is not a record with decision, decided_by, decided_on and pairs")
    if twins.get("decision") != "keep_both":
        problems.append(f"the only decision the rules know is keep_both, not {twins.get('decision')!r}")
    if not str(twins.get("decided_by") or "").strip():
        problems.append("it names no person (decided_by)")
    try:
        on = datetime.date.fromisoformat(str(twins.get("decided_on")))
    except ValueError:
        on = None
        problems.append("it has no date (decided_on: YYYY-MM-DD)")
    pairs, seen = [], set()
    listed = twins.get("pairs")
    if not isinstance(listed, list) or not listed:
        problems.append("it lists no pairs")
    for pair in listed if isinstance(listed, list) else []:
        if not (isinstance(pair, list) and len(pair) == 2 and all(isinstance(s, str) and s for s in pair) and pair[0] != pair[1]):
            problems.append(f"{pair!r} is not a pair of two devices")
            continue
        if seen & set(pair):
            problems.append(f"{sorted(seen & set(pair))[0]} is in more than one pair; one device is compared with one other")
        seen |= set(pair)
        pairs.append(tuple(sorted(pair)))
    if problems:
        raise DecisionError("decisions.yaml, twins: " + "; ".join(problems))
    return {"pairs": sorted(pairs), "by": str(twins["decided_by"]).strip(), "on": str(on)}


def plan(family_dir, page_type, table):
    """Everything the rules need to act on the decision: the pairs, who decided and when, the wording
    registered with the page type, and where a device's page lives. None when nothing was decided."""
    decision = load(family_dir)
    if decision is None:
        return None
    unknown = sorted({slug for pair in decision["pairs"] for slug in pair} - set(table["devices"]))
    if unknown:
        raise DecisionError(f"decisions.yaml, twins: {', '.join(unknown)} is not a device of this family")
    page_type = page_type or {}
    problems = wording_problems(page_type.get("twins"))
    if not page_type.get("path"):
        problems.append("the page type registers no `path`, so a page cannot link to the other one")
    if any(b.get("id") == BLOCK for b in page_type.get("blocks") or []):
        problems.append(f"the page type has a content block called {BLOCK!r}; that name is the comparison's")
    if problems:
        raise DecisionError("the wording for device pairs (page_types.yaml): " + "; ".join(problems))
    return {**decision, "wording": {name: page_type["twins"][name] for name in WORDING}, "path": page_type["path"]}


def rows(table, a, b, publish=True):
    """[(key, fact of a, fact of b)] for what both devices have and what differs, by key. With
    publish=False the facts a person has not confirmed yet count too (a draft, for review only).
    A fact without a label cannot be a row; `unlabelled()` lists those."""
    return [(key, fa, fb) for key, fa, fb in _differing(table, a, b, publish) if fa["label"] and fa["label"] == fb["label"]]


def unlabelled(table, a, b, publish=True):
    return [key for key, fa, fb in _differing(table, a, b, publish) if not (fa["label"] and fa["label"] == fb["label"])]


def _differing(table, a, b, publish):
    mine = {f["key"]: f for f in table["facts"] if f["device"] == a and (not publish or facts_mod.usable(f))}
    theirs = {f["key"]: f for f in table["facts"] if f["device"] == b and (not publish or facts_mod.usable(f))}
    return [(key, mine[key], theirs[key]) for key in sorted(set(mine) & set(theirs))
            if (mine[key]["value"], mine[key]["absent"]) != (theirs[key]["value"], theirs[key]["absent"])]


def fill(text, names):
    return PLACE.sub(lambda m: names[m.group(1)], text)


def apply(rendered, table, plan, publish=True):
    """The rendered pages with the comparison added to both pages of every pair that can state one.
    Returns a new rendering; the one passed in is left alone."""
    out = copy.deepcopy(rendered)
    order = [d["id"] for d in table["documents"]]
    documents = {d["id"]: d for d in table["documents"]}
    for a, b in plan["pairs"]:
        for this, other in ((a, b), (b, a)):
            found = rows(table, this, other, publish)
            if not found:
                continue
            page = out["devices"][this]
            if any(block["id"] == BLOCK for block in page["blocks"]):
                raise DecisionError(f"{this}: the page already has a block called {BLOCK!r}")
            names = {"device": table["devices"][this]["base_part"], "twin": table["devices"][other]["base_part"]}
            head = [fill(plan["wording"]["column"], names), names["device"], names["twin"]]
            intro = fill(plan["wording"]["intro"], names)
            body = [[fa["label"], show(fa), show(fb)] for _, fa, fb in found]
            page["blocks"].append({"id": BLOCK, "heading": fill(plan["wording"]["heading"], names),
                                   "items": [{"p": [intro]}, {"table": {"caption": "", "columns": head, "rows": body}}],
                                   "link": {"href": plan["path"].format(slug=other), "text": names["twin"]}})
            entry = lambda where, kind, basis, text, used=(): {
                "where": f"{BLOCK}/{where}", "page": this, "about": this, "twin": other, "kind": kind, "basis": basis, "text": text,
                "facts": [{"key": f["key"], "device": f["device"], "shown": show(f)} for f in used],
                "docs": sorted({src["doc"] for f in used for src in f["sources"]}),
                "waiting": any(not facts_mod.usable(f) for f in used)}
            new = [entry("p1/s1", "sentence", "editorial", intro), entry("t1/head", "header", "", SEP.join(head))]
            new += [entry(f"t1/{key}", "row", "facts", SEP.join(row), (fa, fb)) for (key, fa, fb), row in zip(found, body)]
            out["ledger"] += new
            listed = {s["id"] for s in page["sources"]} | {doc for e in new for doc in e["docs"]}
            page["sources"] = [{k: documents[doc].get(k) for k in ("id", "title", "revision", "url")} for doc in order if doc in listed]
    return out


def compose(template, table, confirmed_inferences=(), publish=True, plan=None):
    """The family's pages: the templates rendered, and the comparisons of the pairs a person decided
    to keep. Every command that renders pages goes through here, so that what is checked, reviewed,
    numbered and exported is one and the same content."""
    rendered = templates.render(template, table, confirmed_inferences, publish)
    return apply(rendered, table, plan, publish) if plan else rendered
