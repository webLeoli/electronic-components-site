"""Rule checks on the draft. Nothing here asks a model for an opinion.

A  the template: no figure typed into the prose, every sentence tagged with its facts
B  the facts: identical to a fresh extraction, every quotation literally in the source file
C  the output: every number, identifier, quotation and link traces back to a checked fact
D  what the rules cannot settle, listed for the reviewer and the person who approves

Usage: python3 -I validate.py <dir> <overview.txt> <handbook.txt> <live_page.html>
Exit status 0 only if A, B and C all pass.
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BANNED = ["drop-in", "pin-compatible", "pin compatible", "equivalent", "guarantee", "in stock", "obsolete",
          "end of life", "end-of-life", "eol", "rohs", "best-in-class", "industry-leading", "cutting-edge",
          "cheapest", "lowest price", "genuine", "authentic", "original and new"]
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
IDENT = re.compile(r"\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\b")
TAG = re.compile(r"\[\[([^\]]+)\]\]")


def squash(text):
    return " ".join(text.split())


def numbers(text):
    return {n.replace(",", "").rstrip(".") for n in NUM.findall(text)}


def parts_of(fact):
    return fact.get("parts") or [p for chunk in fact["quote"].split(" | ") for p in chunk.split("; ")]


def flatten(value):
    if isinstance(value, dict):
        return " ".join(flatten(v) for v in value.values())
    if isinstance(value, list):
        return " ".join(flatten(v) for v in value)
    return str(value)


def run(folder, overview_path, handbook_path, live_path):
    folder = Path(folder)
    here = Path(__file__).resolve().parent
    problems, notes = [], []

    def check(ok, code, message):
        if not ok:
            problems.append(f"{code} {message}")

    stored = json.loads((folder / "facts.json").read_text(encoding="utf-8"))
    manual = json.loads((folder / "manual_facts.json").read_text(encoding="utf-8"))
    src = json.loads((folder / "sources.json").read_text(encoding="utf-8"))
    template = (folder / "content.tmpl.md").read_text(encoding="utf-8")
    texts = {"CV-51001": squash(open(overview_path, encoding="utf-8", errors="replace").read()),
             "CV-5V2": squash(open(handbook_path, encoding="utf-8", errors="replace").read())}
    live = open(live_path, encoding="utf-8", errors="replace").read()

    # ---- B0: the stored facts are exactly what the extractor produces from the sources today.
    with tempfile.TemporaryDirectory() as tmp:
        fresh_path = Path(tmp) / "facts.json"
        result = subprocess.run([sys.executable, "-I", str(here / "extract_facts.py"), overview_path, handbook_path,
                                 live_path, str(fresh_path)], capture_output=True, text=True)
        check(result.returncode == 0, "B0", f"extraction fails: {result.stderr.strip()}")
        fresh = json.loads(fresh_path.read_text(encoding="utf-8")) if result.returncode == 0 else {}
    check(fresh == stored, "B0", "facts.json differs from a fresh extraction")
    facts = dict(stored["facts"])
    facts.update(manual)

    device = src["device"]
    f_sibling = device.replace("E" + src["hardip"], "EF", 1)
    site_devices = {s.rsplit("/", 1)[1].upper() for s in facts["site.siblings"]["value"]}
    check(f_sibling in site_devices, "A1", f"{f_sibling} is not a device page on the site")

    # ---- A: template discipline.
    for n, raw in enumerate(template.split("\n"), 1):
        line = raw.strip()
        if not line or re.fullmatch(r"\{\{(table:\w+|sources)\}\}", line):
            continue
        bare = TAG.sub("", re.sub(r"\{\{\w+\}\}", "", line))
        for name in (device, f_sibling):
            bare = bare.replace(name, "")
        check(not re.search(r"\d", bare), "A1", f"line {n}: a figure is typed into the prose: {bare.strip()[:60]!r}")
        if line.startswith("#"):
            continue
        tags = [t.strip() for group in TAG.findall(line) for t in group.split(",")]
        check(line.endswith("]]") and tags, "A2", f"line {n}: sentence has no fact tag")
        check(len(re.findall(r"[.!?]\"?\s+(?=[A-Z*])", TAG.sub("", line).replace("**", ""))) <= 1, "A2",
              f"line {n}: more than one sentence under one tag")
        for tag in tags:
            key = tag.replace("inference:", "").strip()
            check(key == "editorial" or key in facts, "A2", f"line {n}: unknown fact {key}")
        if tags == ["editorial"]:
            check(set(re.findall(r"\{\{(\w+)\}\}", line)) <= {"checked"}, "A3",
                  f"line {n}: a sentence marked editorial uses fact placeholders")

    # ---- Render again here, so the output being checked is what the template and facts produce.
    sys.path.insert(0, str(here))
    import render
    try:
        markdown, ledger, _, used, _ = render.build(folder)
    except SystemExit as stop:
        return problems + [f"R0 render refuses: {stop}"], notes
    check(markdown == (folder / "content.md").read_text(encoding="utf-8"), "R1", "content.md is not what the template renders to")

    # ---- B: every fact used rests on text that is literally in its source.
    for key in used:
        fact = facts[key]
        source = fact["source"]
        if source in texts:
            for part in parts_of(fact):
                check(part in texts[source], "B1", f"{key}: not found verbatim in {source}: {part[:60]!r}")
            if "header" in fact and key == "mem.embedded":
                check(fact["header"] in texts[source], "B1", f"{key}: table caption not found")
            if not fact.get("needs_human"):
                extra = numbers(flatten(fact["value"])) - numbers(" ".join(parts_of(fact)))
                check(not extra, "B3", f"{key}: value has numbers that are not in its quotation: {sorted(extra)}")
        elif source == "live":
            for item in fact["value"]:
                check(item in live, "B1", f"{key}: {item} is not on the live page")
        elif source == "derived":
            lvds = facts["io.lvds"]["value"]
            again = {p: {d: str(sum(int(s[d]) for s in sides.values())) for d in ("tx", "rx")} for p, sides in lvds.items()}
            check(again == fact["value"], "B2", f"{key}: recomputed sums differ")
        else:
            check(False, "B1", f"{key}: unknown source {source}")

    # ---- C: the published text.
    text = re.sub(r"\]\([^)]*\)", "]", markdown)
    check("{{" not in markdown and "[[" not in markdown, "C6", "unfilled placeholder or tag left in the output")
    quoted_ok = " ".join(" ".join(parts_of(facts[k])) for k in used if facts[k]["source"] in texts)
    allowed_numbers = numbers(quoted_ok) | numbers(json.dumps({k: src[k] for k in ("CV-51001", "CV-5V2", "checked")}))
    allowed_numbers |= numbers(flatten(facts["derived.lvds_totals"]["value"]))
    allowed_numbers |= numbers(" ".join(facts[k]["where"] for k in used))          # table and figure numbers cited
    # A legend entry that wraps over two lines is quoted joined up; both halves were checked under B1.
    rejoined = {" ".join([facts[k]["parts"][0].split(" : ", 1)[1]] + facts[k]["parts"][1:]).lower()
                for k in used if k.startswith("code.hardip_")}

    plan = facts["pkg.plan"]["value"]
    allowed_ids = {device, f_sibling, "CV-51001", "CV-5V2"} | site_devices | set(facts["site.codes"]["value"])
    allowed_ids |= {f"{name[0]}{entry['body_mm']}" for name, entry in plan.items()}
    allowed_ids |= {"x1", "x4", "x8", "x16"}
    for token in IDENT.findall(quoted_ok):
        allowed_ids.add(token)
    ident_free = text
    for token in sorted(set(IDENT.findall(text)), key=len, reverse=True):
        check(token in allowed_ids, "C2", f"identifier not backed by a fact: {token}")
        ident_free = re.sub(rf"\b{re.escape(token)}\b", " ", ident_free)
    stray = numbers(ident_free) - allowed_numbers
    check(not stray, "C1", f"numbers not backed by a quotation: {sorted(stray)}")

    lowered = text.lower()
    for phrase in BANNED:
        check(not re.search(rf"(?<![a-z]){re.escape(phrase)}(?![a-z])", lowered), "C3", f"banned phrase: {phrase}")
    links = set(re.findall(r"\]\(([^)]+)\)", markdown))
    known = set(facts["site.siblings"]["value"]) | {f"/product/altera/{c}" for c in facts["site.codes"]["value"]}
    for link in links:
        check(link in known, "C4", f"link target is not a page the live page already links to: {link}")
    all_source = " ".join(texts.values()).lower()
    for quote in re.findall(r"\"([^\"]{12,})\"", text):
        check(quote.lower() in all_source or quote.lower() in rejoined, "C5",
              f"quotation is not verbatim in a source: {quote[:60]!r}")

    # ---- D: what rules cannot settle.
    for key in used:
        if facts[key].get("needs_human"):
            notes.append(f"needs a person: {key} ({facts[key]['where']}) was read from a figure by a model")
    for row in ledger:
        if row["kind"] == "inference":
            notes.append(f"inference, not a quotation: {row['sentence'][:90]}")
    notes.append(f"editorial sentences (advice, no factual claim): {sum(r['kind'] == 'editorial' for r in ledger)}")
    for doc in ("CV-51001", "CV-5V2"):
        notes.append(f"{doc} rev {src[doc]['revision']} came from a mirror, not the manufacturer's site")
    notes.append("rules do not check that a correct number sits next to the right label in a sentence")
    return problems, notes


if __name__ == "__main__":
    problems, notes = run(*sys.argv[1:5])
    for p in problems:
        print("FAIL", p)
    for n in notes:
        print("NOTE", n)
    print(f"{'REJECTED' if problems else 'PASSED'}: {len(problems)} problems, {len(notes)} notes")
    sys.exit(1 if problems else 0)
