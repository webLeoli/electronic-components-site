"""Checks on what was rendered (flow figure 11: product validation and the rollout dry-run).

These read the finished pages and the ledger. They do not look at the template, so a mistake of the
renderer or of the template rules does not hide here.
"""
import re
from itertools import combinations

from ..content import jaccard, own_words, shingles, template_bigrams
from . import facts as facts_mod
from .templates import BANNED, SEP, WORD, context, page_text, show, stems

NUMBER = re.compile(r"(?<![A-Za-z0-9.,])\d+(?:,\d{3})*(?:\.\d+)?(?![A-Za-z0-9])")
QUOTED = re.compile("“([^”]*)”")


def _has(token, text):
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(token) + r"(?![A-Za-z0-9])", text) is not None


def _waits(fact):
    """Written out here, not shared with the renderer: does the fact still wait for a person?"""
    return bool(fact["needs_confirmation"]) and not fact["confirmed_by"]


def _confirmed(entry, confirmed, digests):
    return any(c.get("inference") == entry.get("inference") and c.get("text") == entry.get("template_text") and c.get("by")
               and (c.get("digests") or {}) == digests for c in confirmed)


def _partners(kept):
    """{device: the device it is kept beside} from a decision on device pairs (twins.plan), or {}."""
    out = {}
    for a, b in (kept or {}).get("pairs", ()):
        out[a], out[b] = b, a
    return out


def _twin_rows(now, a, b, include_waiting=False):
    """What the comparison of two devices has to show, written out here and not shared with the code
    that builds it: a row for every labelled fact both have, a page may state, and whose values differ."""
    rows = []
    for key in sorted({k for k, d in now if d == a} & {k for k, d in now if d == b}):
        fa, fb = now[(key, a)], now[(key, b)]
        if not include_waiting and (_waits(fa) or _waits(fb)):
            continue
        if (fa["value"], fa["absent"]) != (fb["value"], fb["absent"]) and fa["label"] and fa["label"] == fb["label"]:
            rows.append((fa["label"], show(fa), show(fb)))
    return rows


def check(rendered, table, fresh=None, confirmed_inferences=(), kept=None, include_waiting=False):
    """Problems of the rendered pages. `fresh` is a fact table built again from the documents; when
    given, every value shown has to be in it unchanged. What waits for a person is worked out here
    from the fact table and the confirmations, not taken from the renderer's word.
    kept: the decision on device pairs kept as two pages (twins.plan), when there is one. Only the
    comparison such a decision asks for may show another device's facts and name it.
    include_waiting: the rendering is a draft; the comparison then also has the rows that wait."""
    problems = []
    partner = _partners(kept)
    now = {(f["key"], f["device"]): f for f in (fresh or table)["facts"]}
    stored = {(f["key"], f["device"]): f for f in table["facts"]}
    documents = {d["id"]: d for d in (fresh or table).get("documents") or []}
    devices = table["devices"]
    names = {d["base_part"] for d in devices.values()}
    pages = {"family": rendered["family"], **rendered["devices"]}
    by_page = {}
    for entry in rendered["ledger"]:
        by_page.setdefault(entry["page"], []).append(entry)

    # a table's header and caption are read against the facts of its rows
    in_table = {}
    for entry in rendered["ledger"]:
        if entry["kind"] == "row":
            in_table.setdefault((entry["page"], entry["where"].rsplit("/", 1)[0]), []).extend(entry["facts"])

    for entry in rendered["ledger"]:
        where, text = f"{entry['page']}:{entry['where']}", entry["text"]
        if entry["page"] != "family" and entry["about"] != entry["page"]:
            problems.append(f"P2 {where}: a device page holds a sentence about {entry['about'] or 'the family'}")
        own = devices.get(entry["about"]) or {}
        # the comparison of a pair a person decided to keep: the one place that may speak of another device
        in_twin = entry["where"].split("/")[0] == "twin"
        twin = partner.get(entry["page"]) if in_twin and entry["about"] == entry["page"] and entry.get("twin") == partner.get(entry["page"]) else None
        if (in_twin or entry.get("twin") is not None) and twin is None:
            problems.append(f"P12 {where}: compares the device with {entry.get('twin') or 'another one'}, and no decision keeps the two side by side")
        used = []                                # the facts as the pages were rendered from them; the text is read against these
        for ref in entry["facts"]:
            mine, fact = stored.get((ref["key"], ref["device"])), now.get((ref["key"], ref["device"]))
            if ref["device"] not in (None, entry["about"]) and ref["device"] != twin:
                problems.append(f"P2 {where}: shows a fact of another device ({ref['device']})")
            if ref["device"] is None and entry["page"] != "family":
                problems.append(f"P2 {where}: a family-level fact ({ref['key']}) on a device page")
            if mine is None or fact is None:
                problems.append(f"P1 {where}: shows {ref['key']}, which a fresh reading of the documents does not give")
                continue
            if show(fact) != ref["shown"] or mine["value"] != fact["value"]:
                problems.append(f"P1 {where}: {ref['key']} is shown as {ref['shown']!r}, the documents now give {show(fact)!r}")
            used.append(mine)
        if "{" in text or "}" in text:
            problems.append(f"P3 {where}: a placeholder was left unfilled")
        # every number and every name with a digit in it is a fact shown here, a label printed beside one,
        # the citation of its document, or the device the sentence is about
        cited = [f"{d.get('title')}, revision {d.get('revision')}" for d in documents.values() if d["id"] in entry.get("docs", ())]
        beside = list(used)
        if entry["kind"] in ("header", "caption"):
            rows = in_table.get((entry["page"], entry["where"].rsplit("/", 1)[0]), [])
            beside += [stored[(r["key"], r["device"])] for r in rows if (r["key"], r["device"]) in stored]
        allowed = " ".join([show(f, style) for f in used for style in ("", "n", "q")] + [context(f) for f in beside]
                           + [" ".join(f["key"].split(".")) for f in beside] + cited + list(own.values())
                           + ([devices[twin]["base_part"]] if twin else []))
        for token in set(NUMBER.findall(text)) | {w.strip(".'") for w in WORD.findall(text) if re.search(r"\d", w)}:
            if token and not _has(token, allowed):
                problems.append(f"P4 {where}: {token!r} does not come from a fact shown in this sentence")
        for quoted in QUOTED.findall(text):
            if not any(isinstance(f["value"], str) and f["value"] == quoted for f in used):
                problems.append(f"P5 {where}: a quotation that is not a quoted fact: {quoted[:50]!r}")
        for name in names:
            if _has(name, text) and name != own.get("base_part") and not (twin and name == devices[twin]["base_part"]):
                problems.append(f"P6 {where}: names the device {name} in a sentence about {own.get('base_part') or 'the family'}")
        if own and entry["page"] == "family" and not _has(own["base_part"], text):
            problems.append(f"P6 {where}: a row about {own['base_part']} on the family page does not name it")
        digests = {doc: d.get("digest") for doc, d in documents.items()}
        current = [now[(f["key"], f["device"])] for f in used]
        if any(_waits(f) for f in current) or (entry["basis"] == "inference" and not _confirmed(entry, confirmed_inferences, digests)):
            problems.append(f"P7 {where}: rests on something a person has not confirmed yet")
        elif entry["waiting"]:
            problems.append(f"P7 {where}: the ledger marks it as waiting for a person")
        if entry["kind"] == "sentence" and entry["basis"] == "facts" and not used:
            problems.append(f"P8 {where}: is marked as resting on facts but shows none")

    for name, page in pages.items():
        # the ledger and the page say the same thing
        printed = []
        for block in page["blocks"]:
            for item in block["items"]:
                if "p" in item:
                    printed += item["p"]
                else:
                    t = item["table"]
                    printed += [SEP.join(t["columns"])] + ([t["caption"]] if t["caption"] else []) + [SEP.join(row) for row in t["rows"]]
        entries = by_page.get(name, [])
        if sorted(printed) != sorted(e["text"] for e in entries):
            problems.append(f"P9 {name}: the page and the ledger do not list the same sentences, captions and rows")
        own_name = (devices.get(name) or {}).get("base_part", "")
        for block in page["blocks"]:
            bare = block["heading"].replace(own_name, " ") if own_name else block["heading"]
            if block["id"] == "twin" and partner.get(name):
                bare = bare.replace(devices[partner[name]]["base_part"], " ")
            if re.search(r"[\d{}\"“”]", bare):
                problems.append(f"P4 {name}:{block['id']}: the heading holds a number, a quotation or an unfilled placeholder")
        # a heading that speaks of substitution, migration, supply... needs something under it that may
        for block in page["blocks"]:
            under = [e for e in entries if e["where"].split("/")[0] == block["id"]]
            backed = set()
            for e in under:
                if e["basis"] == "inference":
                    backed |= stems(e["text"])
                for ref in e["facts"]:
                    value = (stored.get((ref["key"], ref["device"])) or {}).get("value")
                    if isinstance(value, str) and value in e["text"]:
                        backed |= stems(value)
            for stem in sorted(stems(block["heading"]) - backed):
                problems.append(f"P10 {name}:{block['id']}: the heading speaks of {stem!r}... and nothing printed under it supports that")
        known = {d["id"] for d in documents.values()}
        if {s["id"] for s in page.get("sources", [])} != {doc for e in entries for doc in e.get("docs", ())} or \
                not {s["id"] for s in page.get("sources", [])} <= known:
            problems.append(f"P11 {name}: the sources listed are not the documents its facts were read from")
        if any(block.get("link") for block in page["blocks"] if block["id"] != "twin"):
            problems.append(f"P12 {name}: a block other than the comparison of a kept pair carries a link")

    # P12: a pair kept as two pages says on both pages how the two differ, and links one to the other
    for name, page in rendered["devices"].items():
        blocks = [block for block in page["blocks"] if block["id"] == "twin"]
        other = partner.get(name)
        want = _twin_rows(now, name, other, include_waiting) if other else []
        if not blocks:
            if want:
                problems.append(f"P12 {name}: is kept beside {other} by decision and does not say how the two differ")
            continue
        if other is None:
            problems.append(f"P12 {name}: compares the device with another one, and no decision keeps the two side by side")
            continue
        block, names = blocks[0], {"device": devices[name]["base_part"], "twin": devices[other]["base_part"]}
        said = lambda text: re.sub(r"\{(device|twin)\}", lambda m: names[m.group(1)], text)
        tables = [item["table"] for item in block["items"] if "table" in item]
        if len(blocks) > 1 or sorted(tuple(row) for t in tables for row in t["rows"]) != sorted(want) or not want:
            problems.append(f"P12 {name}: the rows are not the facts that differ between {names['device']} and {names['twin']} "
                            f"({len(want)} do, by a fresh reading)")
        if block.get("link") != {"href": kept["path"].format(slug=other), "text": names["twin"]}:
            problems.append(f"P12 {name}: the comparison does not link to the page of {names['twin']}")
        wording = kept["wording"]
        if (block["heading"] != said(wording["heading"]) or [item["p"] for item in block["items"] if "p" in item] != [[said(wording["intro"])]]
                or any(t["columns"] != [said(wording["column"]), names["device"], names["twin"]] or t["caption"] for t in tables)):
            problems.append(f"P12 {name}: the words around the comparison are not the registered ones")
        for label in sorted({row[0] for row in want}):
            lowered = " " + " ".join(label.lower().split()) + " "
            if stems(label) or any(re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", lowered) for phrase in BANNED):
                problems.append(f"P12 {name}: the label {label!r} speaks of something only a fact or a confirmed inference may")
    return problems


def _device_facts(table, slug, include_waiting=False):
    return {f["key"]: (f["value"], f["absent"]) for f in table["facts"]
            if f["device"] == slug and (include_waiting or facts_mod.usable(f))}


def rollout(rendered, table, min_blocks=1, near_duplicate=0.8, include_waiting=False, kept=None):
    """The dry-run over the whole family. Returns {"stop": [reasons], "pairs": [...], "pages": {...}}.

    stop: a device page that would get nothing; two devices whose device-level facts are all the
    same; two device pages whose text, the device's own name taken out, is as alike as the phase-1
    near-duplicate detector would report (`near_duplicate`, the same measure and threshold).
    include_waiting: for a draft, also count the facts a person has not confirmed yet: what the
    dry-run would say if everything waiting were confirmed.
    pairs: for every two devices, how many device-level facts differ and how alike the rendered
    text is (the measure the phase-1 near-duplicate detector uses), least different first.
    kept: the decision on device pairs (twins.plan). Two devices a person decided to keep as two
    pages are not stopped for being alike, on one condition: both pages say how the two differ and
    link to each other. A kept pair that cannot say so is stopped all the same."""
    stop, pairs, pages = [], [], {}
    partner = _partners(kept)
    says = lambda slug: any(block["id"] == "twin" and block.get("link") and any(item["table"]["rows"] for item in block["items"] if "table" in item)
                            for block in rendered["devices"][slug]["blocks"])
    devices = table["devices"]
    texts = {}
    for slug, page in rendered["devices"].items():
        text = page_text(page)
        own = devices[slug]["base_part"]
        texts[slug] = re.sub(r"(?<![A-Za-z0-9])" + re.escape(own) + r"(?![A-Za-z0-9])", "\x00", text)
        pages[slug] = {"blocks": len(page["blocks"]), "words": len(text.split())}
        if len(page["blocks"]) < min_blocks:
            stop.append(f"{slug}: the page would get {len(page['blocks'])} blocks")
    for a, b in combinations(sorted(rendered["devices"]), 2):
        fa, fb = _device_facts(table, a, include_waiting), _device_facts(table, b, include_waiting)
        differing = sorted(k for k in set(fa) | set(fb) if fa.get(k) != fb.get(k))
        alike = jaccard(shingles(texts[a].split()), shingles(texts[b].split()))
        pairs.append({"a": a, "b": b, "facts_differing": len(differing), "facts_compared": len(set(fa) | set(fb)),
                      "examples": differing[:5], "similarity": round(alike, 3), "kept": partner.get(a) == b})
        if partner.get(a) == b:
            if not (says(a) and says(b)):
                stop.append(f"{a} and {b}: kept as two pages by decision, but nothing a page may state differs between the two, "
                            "so neither page can say how they differ")
        elif not differing:
            stop.append(f"{a} and {b}: every device-level fact is the same, the two pages would carry the same content")
        elif alike >= near_duplicate:
            stop.append(f"{a} and {b}: the pages are {alike:.2f} alike apart from the device name; "
                        f"the near-duplicate detector reports pages from {near_duplicate:.2f}")
    pairs.sort(key=lambda p: (p["facts_differing"], -p["similarity"]))
    return {"stop": stop, "pairs": pairs, "pages": pages}


def against_live(rendered, live, siblings=(), near_duplicate=0.8, template_share=0.3, min_pages=20, type_floor=150, names=None):
    """The second half of the dry-run: the new blocks added to copies of the live pages, measured the
    way the phase-1 detectors measure. `live` is {slug: words of the page's main text as it is served};
    `siblings` are the texts of other pages of the same page type (from the crawl, or a sample).

    Returns {"stop": [...], "remaining": [...], "pairs": [...], "pages": {...}, "median_own_words": {...}}.
    stop: two pages that would be near-duplicates, and whose new blocks, the device's own name
    taken out, are near-duplicates of each other too: the blocks do nothing to tell the two apart.
    remaining: two pages that would still be near-duplicates although their new blocks differ; the
    person who approves sees them. So is a family whose pages would stay under the thin-page floor.
    names: {slug: base part}, to take the device's own name out of its blocks.
    pages: for every page, today and with the new blocks: its words; its own words as the thin-page
    detector counts them (outside the text shared by the pages of the type; None when there are too
    few pages to tell the type's template); and the words that set it apart within the family
    (outside the text it shares with the family's other pages, a stricter count)."""
    slugs = sorted(set(live) & set(rendered["devices"]))
    blocks = {slug: page_text(rendered["devices"][slug]).lower().split() for slug in slugs}
    after = {slug: list(live[slug]) + blocks[slug] for slug in slugs}
    nameless = {slug: ["\x00" if (names or {}).get(slug, slug).lower() in word else word for word in blocks[slug]] for slug in slugs}
    stop, remaining, pairs = [], [], []
    for a, b in combinations(slugs, 2):
        was = jaccard(shingles(live[a]), shingles(live[b]))
        now = jaccard(shingles(after[a]), shingles(after[b]))
        added = jaccard(shingles(nameless[a]), shingles(nameless[b]))
        pairs.append({"a": a, "b": b, "today": round(was, 3), "with_blocks": round(now, 3), "blocks_alone": round(added, 3)})
        if now >= near_duplicate:
            line = f"{a} and {b}: {was:.2f} alike today, {now:.2f} with the new blocks; the blocks themselves are {added:.2f} alike"
            (stop if added >= near_duplicate else remaining).append(line)
    pairs.sort(key=lambda p: -p["with_blocks"])
    pages, medians = {}, {}
    siblings = [list(words) for words in siblings]
    for name, texts in (("today", {s: live[s] for s in slugs}), ("with_blocks", after)):
        in_family = template_bigrams(list(texts.values()), template_share)
        enough = len(texts) + len(siblings) >= min_pages
        in_type = template_bigrams(list(texts.values()) + siblings, template_share) if enough else None
        for slug, words in texts.items():
            pages.setdefault(slug, {})[name] = {"words": len(words), "own_words": own_words(words, in_type) if enough else None,
                                                "apart_in_family": own_words(words, in_family)}
        counts = sorted(pages[slug][name]["own_words"] for slug in texts) if enough else []
        medians[name] = counts[len(counts) // 2] if counts else None
    if medians["with_blocks"] is not None and medians["with_blocks"] < type_floor:
        remaining.append(f"the family's pages would have a median of {medians['with_blocks']} own words "
                         f"(today {medians['today']}); the thin-page detector asks for {type_floor}")
    return {"stop": stop, "remaining": remaining, "pairs": pairs, "pages": pages, "median_own_words": medians}
