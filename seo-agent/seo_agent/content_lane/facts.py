"""Build the fact table of one family (flow figure 10, the steps done by rule).

Input: the family's record, a proposal (what a model or a person wrote: where each fact is printed,
which sums to derive, which relations must hold), the registered documents, and what a person has
confirmed. Output: facts with their printed source, each device-level or family-level, plus every
entry that was refused and why. A value that cannot be read or does not pass a check is left out.

A proposal entry may carry:
  each   variables to unfold it by ({"pkg": [...]} for every combination, [{...}, ...] for listed sets)
  only   device parameters it applies to ({"option": "F"}); the fact is then device-level
  when   the key of a fact that has to exist and not say "not offered" (a package the device comes in)
  assumption   a judgement of the proposer that the documents do not print; a person has to confirm it
"""
import itertools
import json
import re
from pathlib import Path

import yaml

from . import checks, locate
from .document import Document
from .sources import SourceError, Snapshot, check_source, mentions

KEY = re.compile(r"^[a-z][a-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)*$")


def load_devices(path):
    """The site's generated list of base devices (src/data/fpga-base-devices.js)."""
    text = Path(path).read_text(encoding="utf-8")
    return json.loads(text[text.index("["):text.rindex("]") + 1])


def load_registry(path):
    reg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return reg.get("official_domains") or {}, {d["id"]: d for d in reg.get("documents") or []}


def open_sources(family, domains, documents, snapshots_root):
    """Open the family's documents. Returns ({id: Document}, {id: [reasons the source is not accepted]})."""
    docs, reasons = {}, {}
    for doc_id in family["documents"]:
        entry = documents.get(doc_id)
        if entry is None:
            reasons[doc_id] = ["the document is not in the source registry"]
            continue
        snapshot = None
        try:
            snapshot = Snapshot(Path(snapshots_root) / doc_id / str(entry.get("publication_id")))
        except SourceError:
            pass
        doc = Document(doc_id, snapshot, entry.get("title") or "", entry.get("url") or "") if snapshot else None
        ok, why = check_source(entry, domains, snapshot, family.get("family"), lambda s, d=doc: d.text)
        if not ok:
            reasons[doc_id] = why
        if doc is not None and not any("checksum" in w or "digest" in w for w in why):
            docs[doc_id] = doc                    # a tampered or changed snapshot is never read
    return docs, reasons


def device_params(family, devices):
    """{slug: params} by the family's base part pattern, and the devices the pattern does not fit."""
    pattern = re.compile(family["base_part"])
    fits, misfits = {}, []
    for dev in devices:
        if dev.get("family") != family["family"] or dev.get("vendor") != family["vendor"]:
            continue
        m = pattern.fullmatch(dev["basePart"])
        params = {"base_part": dev["basePart"], **m.groupdict()} if m else None
        for name, rule in (family.get("derived") or {}).items() if params else []:
            # a parameter looked up from another one; a device the lookup does not cover is not decoded
            if params is not None and params.get(rule["from"]) in rule["map"]:
                params[name] = rule["map"][params[rule["from"]]]
            else:
                params = None
        if params:
            fits[dev["slug"]] = params
        else:
            misfits.append(dev["basePart"])
    return fits, misfits


def expand(item):
    """Unfold `each` into one entry per combination of its variables.

    {"pkg": ["U484", "F484"], "side": ["Top", "Bottom"]} gives every combination. A name with commas
    ties variables together: {"pkg,size": [["U484", "19 mm"], ["F484", "23 mm"]]}.
    The variables fill {name} placeholders now; what is left afterwards are device parameters."""
    each = item.get("each")
    if not each:
        return [item]
    rest = {k: v for k, v in item.items() if k != "each"}
    return [_fill_some(rest, variables) for variables in combinations(each)]


def combinations(each):
    """The sets of variables an `each` stands for, in order."""
    axes = []
    for names, values in (each or {}).items():
        names = names.split(",")
        axes.append([dict(zip(names, [v] if len(names) == 1 else v)) for v in values])
    return [{k: v for part in combo for k, v in part.items()} for combo in itertools.product(*axes)]


def _fill_some(obj, variables):
    if isinstance(obj, str):
        whole = locate.PLACEHOLDER.fullmatch(obj)
        if whole and isinstance(variables.get(whole.group(1)), list):
            return variables[whole.group(1)]          # a variable may stand for a whole list (the lead of a figure label)
        return locate.PLACEHOLDER.sub(lambda m: str(variables.get(m.group(1), m.group(0))), obj)
    if isinstance(obj, dict):
        return {_fill_some(k, variables): _fill_some(v, variables) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_fill_some(v, variables) for v in obj]
    return obj


def _read(locator, docs, params):
    """Resolve a locator and every `also` of it. All places must print the same value, and a number
    read from a table must also stand in the PDF rendition of the same publication."""
    hits = [locate.resolve(locator, docs, params)]
    for other in locator.get("also") or []:
        merged = {**{k: v for k, v in locator.items() if k in ("type", "unit")}, **other}
        hit = locate.resolve(merged, docs, params)
        if (hit.value, hit.absent) != (hits[0].value, hits[0].absent):
            raise locate.LocatorError(
                f"two places disagree: {hits[0].source['where']} prints {hits[0].raw!r}, {hit.source['where']} prints {hit.raw!r}")
        hits.append(hit)
    for hit in hits:
        if hit.table is None:
            continue
        line, why = checks.pdf_row(docs[hit.source["doc"]], hit)
        hit.source["pdf_line"] = line
        if line is None:
            if isinstance(hit.value, str) and "single-token" in why:
                continue                      # a row of running text: the PDF wraps it, nothing to line up
            raise locate.LocatorError(f"not confirmed by the PDF rendition: {why}")
    return hits


def _applies(item, params):
    only = item.get("only") or {}
    return all(params.get(name) in ([want] if isinstance(want, str) else want) for name, want in only.items())


class _Table:
    """Facts by (key, device). A family-level fact has device None and is seen by every device."""

    def __init__(self):
        self.facts, self.refused, self.skipped = {}, [], []

    def get(self, key, slug):
        return self.facts.get((key, slug)) or self.facts.get((key, None))

    def number(self, key, slug):
        """For arithmetic: None when the fact is not in the table, 0 when it says 'not offered'."""
        fact = self.get(key, slug)
        return None if fact is None else 0 if fact["absent"] else fact["value"]

    def add(self, fact):
        key, slug = fact["key"], fact["device"]
        clash = (key, slug) in self.facts or (key, None) in self.facts or (slug is None and any(k == key for k, _ in self.facts))
        if not KEY.match(key) or clash:
            self.refuse(key, slug, "the key is malformed" if not KEY.match(key) else "the key is already defined for this device")
            return
        self.facts[(key, slug)] = fact

    def refuse(self, key, slug, reason):
        self.refused.append({"key": key, "device": slug, "reason": reason})

    def gate(self, item, slug, params):
        """False (and noted) when `only` or `when` says the entry does not apply to this device."""
        key = item.get("key") or item.get("expr")
        if not _applies(item, params):
            self.skipped.append({"key": key, "device": slug, "because": "only"})
            return False
        if item.get("when"):
            gate = self.get(item["when"], slug)
            if gate is None or gate["absent"]:
                self.skipped.append({"key": key, "device": slug, "because": item["when"]})
                return False
        return True


def _confirmation(fact, confirmations, digests):
    """The record of a person confirming this fact: same key, same value, and made against the very
    revisions of the documents the fact was read from. A new revision asks for a new confirmation."""
    docs = {src["doc"] for src in fact["sources"]}
    for c in confirmations:
        if (c.get("key") == fact["key"] and c.get("device") in (None, "*", fact["device"]) and c.get("value") == fact["value"]
                and c.get("by") and all((c.get("digests") or {}).get(doc) == digests.get(doc) for doc in docs)):
            return {"by": c["by"], "on": str(c.get("on") or "")}
    return None


ANY_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


def _spell_out(expr, table, slug):
    """Replace a key with an ANY part (pkg.ANY.gpio) by the keys of this device that fit it, comma
    separated, for use inside max() or min(). A key that nothing fits is left as it is and will be
    reported as missing."""
    def one(match):
        parts = match.group(0).split(".")
        if "ANY" not in parts:
            return match.group(0)
        fits = sorted({key for (key, s) in table.facts if s in (slug, None) and len(key.split(".")) == len(parts)
                       and all(want in ("ANY", got) for want, got in zip(parts, key.split(".")))})
        return ", ".join(fits) or match.group(0)
    return ANY_KEY.sub(one, expr)


def _is_device_level(table, keys):
    return any(slug is not None for (key, slug) in table.facts if key in keys)


def build(family, proposal, docs, source_problems, devices, confirmations=()):
    """Returns the fact table as a dict."""
    fits, misfits = device_params(family, devices)
    table = _Table()

    # 1. read every locator
    for locator in [one for item in proposal.get("locators") or [] for one in expand(item)]:
        key = locator.get("key") or ""
        where = {k: v for k, v in locator.items() if k in locate.FIELDS + ("also",)}
        per_device = locate.uses_params(where) or bool(locator.get("only"))
        for slug, params in (fits.items() if per_device else [(None, {})]):
            if not table.gate(locator, slug, params):
                continue
            try:
                hits = _read(locator, docs, params)
            except locate.LocatorError as err:
                table.refuse(key, slug, str(err))
                continue
            needs = (["read from a figure"] if any(h.source["kind"] == "figure_text" for h in hits) else []) + \
                    ([f"assumption: {locator['assumption']}"] if locator.get("assumption") else [])
            table.add({"key": key, "level": "device" if per_device else "family", "device": slug,
                       "value": hits[0].value, "absent": hits[0].absent, "raw": hits[0].raw,
                       "type": locator.get("type", "int") if locator.get("kind", "cell") == "cell" else "text",
                       "unit": locator.get("unit") or "", "label": locator.get("label") or "",
                       "double_sourced": len(hits) > 1, "derived_from": "", "sources": [h.source for h in hits],
                       "needs_confirmation": needs})

    # 2. derived values: arithmetic over facts already read
    for item in [one for raw in proposal.get("derive") or [] for one in expand(raw)]:
        key, expr = item.get("key") or "", item.get("expr") or ""
        try:
            operands = checks.expression_keys(expr)
        except checks.RelationError as err:
            table.refuse(key, None, str(err))
            continue
        per_device = _is_device_level(table, operands) or bool(item.get("only"))
        for slug, params in (fits.items() if per_device else [(None, {})]):
            if not table.gate(item, slug, params):
                continue
            try:
                value, missing = checks.value_of(expr, lambda k, s=slug: table.number(k, s))
            except checks.RelationError as err:
                table.refuse(key, slug, str(err))
                continue
            if missing:
                table.refuse(key, slug, f"cannot be derived: {missing} is not in the table")
                continue
            parts = [table.get(k, slug) for k in operands]
            sources = []
            for part in parts:
                sources += [src for src in part["sources"] if src not in sources]
            table.add({"key": key, "level": "device" if per_device else "family", "device": slug,
                       "value": value, "absent": False, "raw": "", "type": "int", "unit": item.get("unit") or "",
                       "label": item.get("label") or "", "double_sourced": False, "derived_from": expr,
                       "sources": sources, "needs_confirmation": sorted({n for part in parts for n in part["needs_confirmation"]})})

    # 3. relations between facts: one that fails takes every fact it names out of the table
    results, dropped = [], {}
    for item in [one for raw in proposal.get("relations") or []
                 for one in expand({"expr": raw} if isinstance(raw, str) else raw)]:
        expr = item.get("expr") or ""
        try:
            named = checks.relation_keys(expr)
        except checks.RelationError as err:
            results.append({"relation": expr, "device": None, "holds": None, "note": str(err)})
            continue
        prefixes = [k.split(".ANY")[0] + "." for k in named if "ANY" in k.split(".")]
        per_device = (_is_device_level(table, named) or bool(item.get("only"))
                      or any(s is not None for (k, s) in table.facts if k.startswith(tuple(prefixes))) if prefixes else
                      _is_device_level(table, named) or bool(item.get("only")))
        for slug, params in (fits.items() if per_device else [(None, {})]):
            if not table.gate(item, slug, params):
                continue
            full = _spell_out(expr, table, slug)
            try:
                keys = checks.relation_keys(full)
                ok, missing = checks.holds(full, lambda k, s=slug: table.number(k, s))
            except checks.RelationError as err:
                results.append({"relation": expr, "device": slug, "holds": None, "note": str(err)})
                continue
            results.append({"relation": expr, "device": slug, "holds": ok, "keys": keys,
                            **({"note": f"{missing} is not in the table"} if missing else {})})
            if ok is False:
                reason = f"the relation {expr} does not hold" + (f" for {slug}" if slug else "")
                todo = list(keys)
                while todo:             # a derived value is nothing but its parts: they go with it
                    fact = table.get(todo.pop(), slug)
                    if (fact["key"], fact["device"]) not in dropped:
                        dropped[(fact["key"], fact["device"])] = reason
                        todo += checks.expression_keys(fact["derived_from"]) if fact["derived_from"] else []
    changed = True
    while changed:                      # a derived value goes when one of its operands goes
        changed = False
        for (key, slug), fact in table.facts.items():
            if (key, slug) in dropped or not fact["derived_from"]:
                continue
            gone = [k for k in checks.expression_keys(fact["derived_from"]) if (k, slug) in dropped or (k, None) in dropped]
            if gone:
                dropped[(key, slug)] = f"derived from {gone[0]}, which was taken out"
                changed = True
    for (key, slug), reason in dropped.items():
        table.refuse(key, slug, reason)
        del table.facts[(key, slug)]
    for res in results:                 # a relation that named a removed fact proves nothing about the rest
        if res["holds"] and any((k, s) in dropped for k in res["keys"] for s in (res["device"], None)):
            res["holds"], res["note"] = None, "names a fact that was taken out"

    # 4. what each remaining fact was checked by, and what a person has confirmed
    held = {}
    for res in results:
        todo = list(res["keys"]) if res["holds"] else []
        while todo:                     # a relation on a derived value checks the parts it was added up from
            fact = table.get(todo.pop(), res["device"])
            held.setdefault((fact["key"], fact["device"]), []).append(res["relation"])
            todo += checks.expression_keys(fact["derived_from"]) if fact["derived_from"] else []
    for res in results:
        res.pop("keys", None)
    digests = {d.id: d.digest for d in docs.values()}
    facts = list(table.facts.values())
    for fact in facts:
        slug = fact["device"]
        fact["relations"] = sorted(set(held.get((fact["key"], slug), [])))
        fact["confirmed_by"] = _confirmation(fact, confirmations, digests) if fact["needs_confirmation"] else None

    return {
        "family": family["key"], "site_family": family["family"], "vendor": family["vendor"],
        "sources_accepted": not source_problems, "source_problems": source_problems,
        "documents": [{"id": d.id, "title": d.title, "url": d.url, "revision": d.revision, "digest": d.digest} for d in docs.values()],
        "proposal_by": proposal.get("author") or "", "devices": fits, "devices_not_decoded": misfits,
        "facts": facts, "refused": table.refused, "not_applicable": len(table.skipped), "relations": results,
    }


def load_confirmations(family_dir, part):
    """What people have confirmed for a family (confirmations.yaml): `confirmed` lists facts,
    `inferences` lists sentences that draw a conclusion from facts."""
    path = Path(family_dir) / "confirmations.yaml"
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get(part) or [] if path.exists() else []


def build_family(family_dir, registry_path, devices_path, snapshots_root):
    family_dir = Path(family_dir)
    family = yaml.safe_load((family_dir / "family.yaml").read_text(encoding="utf-8"))
    proposal = json.loads((family_dir / "locators.json").read_text(encoding="utf-8"))
    confirmations = load_confirmations(family_dir, "confirmed")
    domains, documents = load_registry(registry_path)
    docs, problems = open_sources(family, domains, documents, snapshots_root)
    return build(family, proposal, docs, problems, load_devices(devices_path), confirmations)


PER_KEY = ("level", "type", "unit", "label")
PER_PLACE = ("doc", "kind", "where", "topic", "content_id", "row", "row_label", "pdf_line")


def pack(table):
    """The fact table in the form it is stored in: what is the same for every device of a key, every
    fact read from a row, or every fact checked by a relation is written once and referred to."""
    keys, places, place_ids, facts = {}, [], {}, []
    relations = sorted({r for f in table["facts"] for r in f["relations"]})
    for f in table["facts"]:
        meta = {name: f[name] for name in PER_KEY}
        if keys.setdefault(f["key"], meta) != meta:
            raise ValueError(f"{f['key']} is not described the same way for every device")
        sources = []
        for src in f["sources"]:
            place = {name: src[name] for name in PER_PLACE if name in src}
            ident = json.dumps(place, sort_keys=True)
            if ident not in place_ids:
                place_ids[ident] = len(places)
                places.append(place)
            sources.append({"place": place_ids[ident], **{k: v for k, v in src.items() if k not in PER_PLACE}})
        facts.append({"key": f["key"], "device": f["device"], "value": f["value"], "absent": f["absent"], "raw": f["raw"],
                      "double_sourced": f["double_sourced"], "derived_from": f["derived_from"], "sources": sources, "relations": [relations.index(r) for r in f["relations"]],
                      "needs_confirmation": f["needs_confirmation"], "confirmed_by": f["confirmed_by"]})
    return {**{k: v for k, v in table.items() if k != "facts"}, "keys": keys, "places": places,
            "relations_held": relations, "facts": facts}


def unpack(packed):
    """The reverse of pack()."""
    out = {k: v for k, v in packed.items() if k not in ("keys", "places", "relations_held", "facts")}
    out["facts"] = [{**packed["keys"][f["key"]], **f,
                     "sources": [{**packed["places"][s["place"]], **{k: v for k, v in s.items() if k != "place"}} for s in f["sources"]],
                     "relations": [packed["relations_held"][i] for i in f["relations"]]} for f in packed["facts"]]
    return out


def dumps(table):
    """The stored form as JSON, one fact, place, refusal or relation per line so that a change reads well in a diff."""
    packed = pack(table)
    long = ("places", "facts", "refused", "relations")
    rows = lambda items: "[\n" + ",\n".join("  " + json.dumps(i, ensure_ascii=False, sort_keys=True) for i in items) + "\n ]"
    head = json.dumps({k: v for k, v in packed.items() if k not in long}, ensure_ascii=False, indent=1)[:-2]
    return head + "".join(f',\n "{k}": {rows(packed[k])}' for k in long) + "\n}\n"


def load(path):
    return unpack(json.loads(Path(path).read_text(encoding="utf-8")))


def usable(fact):
    """May a page state this fact? Not while a person still has to confirm it."""
    return not fact["needs_confirmation"] or fact["confirmed_by"] is not None


def summary(table):
    facts, rel = table["facts"], table["relations"]
    waiting = [f for f in facts if not usable(f)]
    lines = [f"family {table['family']}: {len(table['devices'])} devices, {len(facts)} facts "
             f"({sum(f['level'] == 'device' for f in facts)} device-level, {sum(f['level'] == 'family' for f in facts)} family-level; "
             f"{sum(f['double_sourced'] for f in facts)} printed in two places, {sum(bool(f['derived_from']) for f in facts)} derived, "
             f"{sum(bool(f['relations']) for f in facts)} covered by a relation that holds)",
             f"relations: {sum(r['holds'] is True for r in rel)} hold, {sum(r['holds'] is False for r in rel)} fail, "
             f"{sum(r['holds'] is None for r in rel)} not evaluated",
             f"refused: {len(table['refused'])}   not applicable (only/when): {table['not_applicable']}   "
             f"waiting for a person to confirm: {len(waiting)} facts, {len({f['key'] for f in waiting})} keys"]
    if not table["sources_accepted"]:
        lines.append("SOURCES NOT ACCEPTED, this table is a draft and must not be published:")
        lines += [f"  {doc}: {why}" for doc, reasons in table["source_problems"].items() for why in reasons]
    if table["devices_not_decoded"]:
        lines.append("devices the base part pattern does not fit: " + ", ".join(table["devices_not_decoded"]))
    lines += [f"  refused {r['key']}" + (f" [{r['device']}]" if r["device"] else "") + f": {r['reason']}" for r in table["refused"]]
    lines += [f"  not evaluated {r['relation']}" + (f" [{r['device']}]" if r["device"] else "") + f": {r.get('note', '')}"
              for r in rel if r["holds"] is None]
    return "\n".join(lines)
