"""The last rule step before a person publishes (flow figure 11, "批准" and "合并和发布").

Nothing here decides that content is good. It works out what still stands between a family and
publication, and writes the data file for the site only when nothing does.

What rules can work out again is worked out again, from the documents, at the moment of asking:
    G1  the documents are registered and are the ones registered
    G2  facts.json is what the documents and the confirmations give now
    G3  the templates pass the template rules
    G4  what they render passes the product check
    G5  the rollout dry-run stops nothing, also with the blocks added to the live pages; two devices
        a person decided to keep as two pages (decisions.yaml) pass when each page says how they differ
What rules cannot work out is taken from a record:
    G6  the two reviews (review.json)
    G7  a person's approval (approval.yaml)
A record is made for one content number (templates.content_sha) and counts for that content only:
change a value, a word or a source and both records are void.
A step that cannot be worked out (a document that cannot be read, templates the rules refuse) ends
the list there; the note says which steps were not reached, so a short list is not read as a clean one.
"""
import datetime
import json
import re
from pathlib import Path

import yaml

from . import facts, product, templates, twins

SHA = re.compile(r"[0-9a-f]{64}")


def _load(path, kind):
    path = Path(path)
    if not path.exists():
        return None
    try:
        text = path.read_text(encoding="utf-8")
        # every value of a record written by hand is read as the text it is: a content number made of
        # digits only is still that number's text, and a date is checked here, not guessed by the reader
        return yaml.load(text, Loader=yaml.BaseLoader) if kind == "yaml" else json.loads(text)
    except (ValueError, yaml.YAMLError):
        return "unreadable"


def _differing(stored, fresh):
    """How many facts the stored table and the one read just now do not share."""
    seen = lambda t: {(f["key"], f["device"]): (json.dumps(f["value"], sort_keys=True), f["absent"], facts.usable(f)) for f in t["facts"]}
    a, b = seen(stored), seen(fresh)
    return sum(a.get(k) != b.get(k) for k in set(a) | set(b))


def _waiting(template, table, inferences, kept):
    """What a draft would print and the pages for publication leave out, because a person has not confirmed it."""
    draft = twins.compose(template, table, inferences, False, kept)
    entries = [e for e in draft["ledger"] if e["waiting"]]
    keys = sorted({f["key"] for e in entries for f in e["facts"]
                   if not facts.usable(next(x for x in table["facts"] if x["key"] == f["key"] and x["device"] == f["device"]))})
    return entries, keys, sorted({e["inference"] for e in entries if e.get("inference")})


def _date(value):
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        return None


def standing(family_dir, registry, devices, snapshots, live=None, rules=None, page_type=None):
    """What stands between the family and publication.

    live: None when the live pages are not to be read; else a function that is given the family's
          slugs and returns {"family": {slug: words}, "siblings": [words, ...]}.
    rules: the phase-1 thresholds (config.yaml, `rules`) the live measurement uses.
    page_type: the family's registered page type; a decision on device pairs needs its wording and path.
    Returns {"content", "blockers", "notes", "family", "table", "rendered", "review", "approval", "live"};
    content is None when the templates cannot be rendered."""
    family_dir = Path(family_dir)
    family = yaml.safe_load((family_dir / "family.yaml").read_text(encoding="utf-8"))
    out = {"content": None, "blockers": [], "notes": [], "family": family, "table": None, "rendered": None,
           "review": None, "approval": None, "live": None, "kept": None}
    block = out["blockers"].append

    # G1: the documents, read again
    try:
        table = facts.build_family(family_dir, registry, devices, snapshots)
    except Exception as err:                              # no snapshot here, a registry that cannot be read, ...
        block(f"G1 the documents could not be read again: {type(err).__name__}: {err}")
        return out
    out["table"] = table
    for doc, reasons in (table["source_problems"] or {}).items():
        for why in reasons:
            block(f"G1 {doc}: {why}")
    if not table["sources_accepted"] and not table["source_problems"]:
        block("G1 the sources of this family are not accepted")
    unread = sorted(set(family["documents"]) - {d["id"] for d in table["documents"]})
    if unread:
        # a document that is missing, damaged or not the registered one is never read, so the table
        # lacks what it gives: every later step would be worked out from less than the family's
        # documents and would say nothing about the content
        out["notes"].append(f"G2 to G7 were not worked out: {', '.join(unread)} could not be read")
        return out
    if not table["facts"]:
        block("G1 the documents give no fact for this family")

    # G2: the stored table is the one the documents give now
    stored_path = family_dir / "facts.json"
    if not stored_path.exists():
        block("G2 facts.json is missing: write the fact table")
    elif stored_path.read_text(encoding="utf-8") != facts.dumps(table):
        try:
            stored = facts.load(stored_path)
            n = _differing(stored, table)
            how = f"{n} facts differ" if n else "the same values, another record of sources, relations or refusals"
            # the table also records whether its sources were accepted. While G1 stands and that record is
            # all that differs, G1 has said it; writing the table again now would only store the refusal.
            said = bool(out["blockers"]) and facts.dumps({**stored, "sources_accepted": table["sources_accepted"],
                                                          "source_problems": table["source_problems"]}) == facts.dumps(table)
        except (ValueError, KeyError, TypeError):
            how, said = "it cannot be read", False
        if not said:
            block(f"G2 facts.json is not what the documents and confirmations give now ({how}): write it again")

    # G3: the templates
    template = _load(family_dir / "templates.json", "json")
    if template is None or template == "unreadable":
        block("G3 templates.json is missing" if template is None else "G3 templates.json cannot be read")
        out["notes"].append("G4 to G7 were not worked out: there are no templates to render")
        return out
    try:
        problems = [str(p) for p in templates.validate(template, table)]
    except (templates.TemplateError, KeyError, TypeError, AttributeError) as err:
        problems = [f"the templates cannot be read: {type(err).__name__}: {err}"]
    for p in problems:
        block(f"G3 {p}")
    if problems:
        out["notes"].append("G4 to G7 were not worked out: templates the rules refuse are not rendered")
        return out

    inferences = facts.load_confirmations(family_dir, "inferences")
    try:
        kept = twins.plan(family_dir, page_type, table)
    except twins.DecisionError as err:
        # the pairs it is about stay stopped as undecided ones
        kept = None
        block(f"G5 the decision on device pairs cannot be used: {err}")
    rendered = twins.compose(template, table, inferences, True, kept)
    out["rendered"], out["content"], out["kept"] = rendered, templates.content_sha(rendered), kept

    # G4: the product check, in code of its own
    for p in product.check(rendered, table, table, inferences, kept):
        block(f"G4 {p}")

    # G5: the rollout dry-run
    r = rules or {}
    near = r.get("near_duplicate_similarity", 0.8)
    for line in product.rollout(rendered, table, near_duplicate=near, kept=kept)["stop"]:
        block(f"G5 {line}")
    if live is None:
        block("G5 the new blocks have not been measured on the live pages")
    else:
        live = live(sorted(rendered["devices"]))
        missing = sorted(set(rendered["devices"]) - set(live["family"]))
        for slug in missing:
            block(f"G5 the live page of {slug} could not be read, so the blocks were not measured on it")
        if not missing:
            thin = r.get("thin", {})
            measured = product.against_live(rendered, live["family"], live.get("siblings", ()),
                                            near, thin.get("template_share", 0.3),
                                            thin.get("min_pages", 20), thin.get("type_floor", 150),
                                            {slug: d["base_part"] for slug, d in table["devices"].items()})
            out["live"] = measured
            for line in measured["stop"]:
                block(f"G5 {line}")
            out["notes"] += [f"on the live pages: {line}" for line in measured["remaining"]]

    # G6: the reviews, on record for this content
    review = out["review"] = _load(family_dir / "review.json", "json")
    if review is None:
        block("G6 no review on record")
    elif not isinstance(review, dict) or not SHA.fullmatch(str(review.get("content", ""))):
        block("G6 review.json cannot be read as the record of a review")
    elif review["content"] != out["content"]:
        block("G6 the review on record is about other content: templates, facts or documents changed since, or it read templates.proposed.json")
    elif review.get("decision") != "clear":
        block(f"G6 the review on record ended as {review.get('decision')!r}" + (f": {review['note']}" if review.get("note") else ""))

    # G7: a person's approval, on record for this content
    approval = out["approval"] = _load(family_dir / "approval.yaml", "yaml")
    if approval is None:
        block("G7 no person has approved this content: approval.yaml with content, approved_by and approved_on")
    elif not isinstance(approval, dict) or not SHA.fullmatch(str(approval.get("content", ""))):
        block("G7 approval.yaml cannot be read as an approval")
    elif approval["content"] != out["content"]:
        block("G7 the approval on record is for other content")
    else:
        if not str(approval.get("approved_by") or "").strip():
            block("G7 the approval names no person")
        if _date(approval.get("approved_on")) is None:
            block("G7 the approval has no date (approved_on: YYYY-MM-DD)")

    # what is left out, and why
    for a, b in (kept or {}).get("pairs", ()):
        n = len(twins.rows(table, a, b))
        if n:
            out["notes"].append(f"{a} and {b} are kept as two pages (decision of {kept['by']}, {kept['on']}): "
                                f"each page states {n} differences and links to the other")
    entries, keys, inferred = _waiting(template, table, inferences, kept)
    if entries:
        out["notes"].append(f"{len(entries)} sentences and rows are left out until a person confirms {len(keys)} fact keys"
                            + (f" and the inferences {', '.join(inferred)}" if inferred else ""))
    if table["refused"]:
        out["notes"].append(f"{len(table['refused'])} facts were refused by the checks and are used nowhere")
    if not family.get("family_page") and rendered["family"]["blocks"]:
        words = len(templates.page_text(rendered["family"]).split())
        out["notes"].append(f"the family has no page of its own: its family-level content ({words} words) is not exported")
    return out


def data_file(state, page_type, today=None):
    """(file name, text) of the data file for the site. Refuses while anything stands in the way."""
    if state["blockers"]:
        raise ValueError("nothing is exported while something stands in the way: " + state["blockers"][0])
    family, table, rendered = state["family"], state["table"], state["rendered"]
    path_of = page_type["path"]
    data = {
        "family": family["key"], "name": table["site_family"], "vendor": table["vendor"],
        "content": state["content"],
        "approved_by": state["approval"]["approved_by"], "approved_on": str(_date(state["approval"]["approved_on"])),
        "reviewed_by": {task: who for task, who in (state["review"].get("by") or {}).items() if task != "content_templates"},
        "exported_on": str(today or datetime.date.today()),
        "documents": [{k: d.get(k) for k in ("id", "title", "revision", "url", "digest")} for d in table["documents"]],
        "pages": {path_of.format(slug=slug): page for slug, page in rendered["devices"].items() if page["blocks"]},
    }
    if family.get("family_page") and rendered["family"]["blocks"]:
        data["pages"][family["family_page"]] = rendered["family"]
    return f"{family['key']}.json", json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def export(state, page_type, out_dir, today=None):
    """Write the data file for the site. Refuses while anything stands in the way."""
    name, text = data_file(state, page_type, today)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    target = out / name
    target.write_text(text, encoding="utf-8")
    return target
