"""Command line of the content lane.

  python -m seo_agent.content_lane facts <family folder> [--write]     build the fact table of one family
  python -m seo_agent.content_lane fetch <document id>                 take a snapshot of a registered document
  python -m seo_agent.content_lane tables <document id>                list the tables of a registered document
  python -m seo_agent.content_lane table <document id> "<title>"       print one table as the rules read it
  python -m seo_agent.content_lane render <family folder> [--draft] [--live] [--out DIR]
        validate the family's sentence templates, render every page, check the product and run the
        rollout dry-run. --draft also prints what still waits for a person (for review only);
        --live adds the new blocks to copies of the live pages and measures them the way the
        phase-1 detectors do; --out writes pages.json, ledger.json and a Markdown preview of every page.

Three commands call a model (keys in DEEPSEEK_API_KEY and OPENAI_API_KEY; without them they say what is
missing and call nothing). What they write is a proposal beside the family's files, never over them:
  python -m seo_agent.content_lane locate <family folder>     task T10 -> locators.proposed.json
  python -m seo_agent.content_lane write <family folder>      task T12 -> templates.proposed.json
  python -m seo_agent.content_lane review <family folder> [--revise]   task T13 -> review.json (two reviews);
        with --revise a veto sends the blocks objected to back to the writer once, and the result is reviewed again

The last step before a person publishes (no model is called):
  python -m seo_agent.content_lane status <family folder> [--live]     what stands between the family and publication
  python -m seo_agent.content_lane export <family folder> [--out DIR]  the data file for the site, when nothing does
  python -m seo_agent.content_lane pr <family folder> [--open]         the data file as a draft pull request on the site's
        repository: one file on a branch of its own. Without --open it only says what it would push and open.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import shutil
from urllib.parse import urlsplit

import yaml

from . import facts, product, pull_request, release, review, tasks, templates, twins
from .document import Document
from .sources import Snapshot, fetch_fluidtopics

ROOT = Path(__file__).resolve().parents[2]


def _document(args):
    _, documents = facts.load_registry(args.registry)
    entry = documents[args.document]
    return Document(args.document, Snapshot(Path(args.snapshots) / args.document / str(entry["publication_id"])))


def fetch(entry, snapshots_root, get=None):
    """Download the document named by a registry entry and compare it with what is registered.
    Returns (state, directory): new | unchanged | differs. A snapshot that differs from the one
    on disk is kept beside it, never over it."""
    if entry.get("portal") != "fluidtopics":
        raise SystemExit(f"no reader for portal {entry.get('portal')!r}")
    url = urlsplit(entry["url"])
    root = Path(snapshots_root) / entry["id"]
    incoming = root / ".incoming"
    shutil.rmtree(incoming, ignore_errors=True)
    manifest = fetch_fluidtopics(f"{url.scheme}://{url.netloc}", entry["map_id"], incoming, get=get)
    target = root / str(manifest["publication_id"])
    if not target.exists():
        incoming.rename(target)
        return "new", target
    if Snapshot(target).digest == manifest["digest"]:
        shutil.rmtree(incoming)
        return "unchanged", target
    other = root / f"{manifest['publication_id']}-{manifest['digest'][:12]}"
    shutil.rmtree(other, ignore_errors=True)
    incoming.rename(other)
    return "differs", other


def show(table):
    """One table as text: header paths numbered, then the body rows with spans repeated."""
    lines = [f"{table.number} {table.title}".strip() + (f"   (part {table.part + 1})" if table.part else ""),
             f"  topic: {table.topic}   size: {len(table.body)} x {table.width}"
             f"   headers attribute: {table.headers_attribute}"]
    lines += [f"  CANNOT BE READ: {p}" for p in table.problems]
    if table.problems:
        return "\n".join(lines)
    lines += [f"  column {c}: " + " / ".join(table.header_path(c)) for c in range(table.width)]
    for r, row in enumerate(table.body):
        lines.append(f"  row {r}: " + " | ".join(cell.text + ("".join(f" [{n}]" for n in cell.notes)) for cell in row))
    return "\n".join(lines)


def sample(slugs, n):
    """n of the slugs, evenly spread over the sorted list: the same sample every time."""
    slugs = sorted(slugs)
    return slugs if n >= len(slugs) else [slugs[i * len(slugs) // n] for i in range(n)]


def live_words(slugs, config_path):
    """The main text of the live device pages, read the way the phase-1 crawler reads a page."""
    import time

    from .. import fetch as site
    from ..config import Config
    from ..parse import parse
    cfg = Config(config_path)
    sess, out = site.session(cfg), {}
    for slug in slugs:
        url = f"{cfg['site']['base_url']}/fpga/{slug}"
        r = site.get(sess, url, timeout=cfg["crawl"]["timeout"])
        if r.status_code == 200:
            out[slug] = parse(r.text, url)["text"].split()
        else:
            print(f"  {url}: HTTP {r.status_code}, left out of the comparison")
        time.sleep(cfg["crawl"]["delay_ms"] / 1000)
    return out, cfg


def render(args):
    """Returns the exit code: 0 when nothing stops the family, 1 otherwise."""
    family_dir = Path(args.family_dir)
    table = facts.load(family_dir / "facts.json")
    template = json.loads((family_dir / "templates.json").read_text(encoding="utf-8"))
    problems = templates.validate(template, table)
    print(f"template: {len(problems)} problems")
    for p in problems:
        print("  ", p)
    if problems:
        return 1
    inferences = facts.load_confirmations(family_dir, "inferences")
    try:
        kept = _kept(family_dir, args.page_types, table)
    except twins.DecisionError as err:
        print(f"the decision on device pairs cannot be used: {err}")
        return 1
    rendered = twins.compose(template, table, inferences, not args.draft, kept)
    try:
        fresh = facts.build_family(family_dir, args.registry, args.devices, args.snapshots)
    except Exception as err:                          # no snapshots here: say so, and check against the stored table only
        fresh = None
        print(f"documents not read again ({type(err).__name__}: {err}); values are checked against facts.json only")
    found = product.check(rendered, table, fresh, inferences, kept, include_waiting=args.draft)
    waiting = [p for p in found if p.startswith("P7 ")]
    other = [p for p in found if not p.startswith("P7 ")]
    print(f"rendered {'for review (draft)' if args.draft else 'as it would be published'}: "
          f"{len(rendered['ledger'])} sentences and rows on {1 + len(rendered['devices'])} pages")
    for slug, page in [("family", rendered["family"])] + list(rendered["devices"].items()):
        print(f"  {slug:<10} {len(templates.page_text(page).split()):>5} words   blocks: {', '.join(b['id'] for b in page['blocks']) or '-'}")
    print(f"product check: {len(other)} problems" + (f", and {len(waiting)} sentences or rows wait for a person" if waiting else ""))
    for p in other:
        print("  ", p)
    dry = product.rollout(rendered, table, include_waiting=args.draft, kept=kept)
    stop = list(dry["stop"])
    print(f"rollout dry-run{' (as if everything waiting were confirmed)' if args.draft else ''}: {len(dry['stop'])} reasons to stop")
    for line in dry["stop"]:
        print("  ", line)
    if kept:
        print(f"   kept as two pages by decision of {kept['by']} on {kept['on']}: {len(kept['pairs'])} pairs")
        for a, b in kept["pairs"]:
            n, bare = len(twins.rows(table, a, b, not args.draft)), twins.unlabelled(table, a, b, not args.draft)
            print(f"     {a} / {b}: " + (f"each page states {n} differences and links to the other" if n else "nothing to state yet")
                  + (f"; {len(bare)} more differ and have no label to print ({', '.join(bare[:3])})" if bare else ""))
    closest = [p for p in dry["pairs"] if p["facts_differing"]][:3]
    for p in closest:
        print(f"   closest pair that differs: {p['a']} / {p['b']}  {p['facts_differing']} of {p['facts_compared']} facts differ, "
              f"text {p['similarity']:.2f} alike")
    if args.live:
        family = set(rendered["devices"])
        others = sample([d["slug"] for d in facts.load_devices(args.devices) if d["slug"] not in family], args.siblings)
        words, cfg = live_words(list(rendered["devices"]) + others, args.config)
        rules = cfg["rules"]
        live = product.against_live(rendered, {s: w for s, w in words.items() if s in family},
                                    [w for s, w in words.items() if s not in family], rules["near_duplicate_similarity"],
                                    rules["thin"]["template_share"], rules["thin"]["min_pages"], rules["thin"]["type_floor"],
                                    {slug: d["base_part"] for slug, d in table["devices"].items()})
        stop += live["stop"]
        print(f"with the live pages ({len(live['pages'])} of the family and {len(words) - len(live['pages'])} other device pages read): "
              f"{len(live['stop'])} reasons to stop, {len(live['remaining'])} things the approver has to see")
        for line in live["stop"] + live["remaining"]:
            print("  ", line)
        print("   page        words            own words (type)   apart within the family")
        for slug, m in sorted(live["pages"].items()):
            a, b = m["today"], m["with_blocks"]
            print(f"   {slug:<10} {a['words']:>5} -> {b['words']:>5}   {a['own_words']!s:>5} -> {b['own_words']!s:>5}     "
                  f"{a['apart_in_family']:>5} -> {b['apart_in_family']:>5}")
        for p in live["pairs"][:3]:
            print(f"   most alike with the blocks: {p['a']} / {p['b']}  today {p['today']:.2f}, with the blocks {p['with_blocks']:.2f}")
    if args.out:
        out = Path(args.out)
        (out / "preview").mkdir(parents=True, exist_ok=True)
        (out / "pages.json").write_text(json.dumps({"family": rendered["family"], "devices": rendered["devices"]},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "ledger.json").write_text(json.dumps(rendered["ledger"], ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "preview" / "family.md").write_text(templates.markdown(rendered["family"], table["site_family"]), encoding="utf-8")
        for slug, page in rendered["devices"].items():
            (out / "preview" / f"{slug}.md").write_text(templates.markdown(page, table["devices"][slug]["base_part"]), encoding="utf-8")
        print("wrote", out)
    return 1 if other or stop or (waiting and not args.draft) else 0


def _page_type(family, page_types_path):
    registry = yaml.safe_load(Path(page_types_path).read_text(encoding="utf-8"))
    for page_type in registry["page_types"]:
        if page_type["name"] == family["page_type"]:
            return page_type
    raise SystemExit(f"page type {family['page_type']!r} is not registered: the content lane writes nothing for it")


def _kept(family_dir, page_types_path, table):
    """The decision on device pairs kept as two pages, when the family has one (twins.plan)."""
    if twins.load(family_dir) is None:
        return None
    family = yaml.safe_load((Path(family_dir) / "family.yaml").read_text(encoding="utf-8"))
    return twins.plan(family_dir, _page_type(family, page_types_path), table)


def _blocks(family, page_types_path):
    """The content blocks registered for the family's page type."""
    return [{"id": b["id"], "title": b["title"]} for b in _page_type(family, page_types_path)["blocks"]]


def gate(args, read_live=None):
    """status | export | pr. Returns the exit code: 0 when nothing stands in the way (and, for export,
    the data file was written; for pr, the proposal is as it should be), 1 otherwise, 2 when pr lacks
    a token. `read_live` replaces the reading of the live pages in tests."""
    from ..config import Config
    cfg = Config(args.config)
    rules = cfg["rules"]
    if read_live is None and (args.command in ("export", "pr") or args.live):
        def read_live(slugs):
            family = set(slugs)
            others = sample([d["slug"] for d in facts.load_devices(args.devices) if d["slug"] not in family], args.siblings)
            words, _ = live_words(list(slugs) + others, args.config)
            return {"family": {s: w for s, w in words.items() if s in family}, "siblings": [w for s, w in words.items() if s not in family]}
    family = yaml.safe_load((Path(args.family_dir) / "family.yaml").read_text(encoding="utf-8"))
    state = release.standing(args.family_dir, args.registry, args.devices, args.snapshots, read_live, rules,
                             page_type=_page_type(family, args.page_types))
    pages = len(state["rendered"]["devices"]) if state["rendered"] else 0
    print(f"family {family['key']}: {pages} device pages rendered")
    print(f"content {state['content'] or '-'}" + ("   (a review and an approval are recorded for this number and count for it only)" if state["content"] else ""))
    print(f"stands in the way: {len(state['blockers'])}")
    for line in state["blockers"]:
        print("  ", line)
    if state["notes"]:
        print("left out or for the approver to see:")
        for line in state["notes"]:
            print("  ", line)
    if args.command == "status" or state["blockers"]:
        if args.command != "status":
            print("nothing was exported." if args.command == "export" else "nothing was proposed.")
        return 1 if state["blockers"] else 0
    if args.command == "pr":
        return propose(args, cfg, state, _page_type(family, args.page_types))
    target = release.export(state, _page_type(family, args.page_types), args.out or ROOT / "data" / "export")
    print(f"wrote {target}: {len(json.loads(target.read_text(encoding='utf-8'))['pages'])} pages. "
          "Putting it into the site (src/data/, in a draft pull request) is a person's step.")
    return 0


def propose(args, cfg, state, page_type):
    """pr: the data file as a draft pull request. Returns the exit code."""
    settings = cfg.get("publish")
    body = cfg.root / str((settings or {}).get("body") or "")
    if not isinstance(settings, dict) or not body.is_file():
        print("config.yaml, publish: the section or the registered text of the pull request (`body`) is missing. Nothing was proposed.")
        return 1
    token = os.environ.get(str(settings.get("token_env") or ""))
    done = pull_request.propose(state, page_type, settings, args.repo, body.read_text(encoding="utf-8"), open_it=args.open, token=token)
    status = done["status"]
    if "branch" in done:
        print(f"proposal: branch {done['branch']} on {settings['remote']}/{settings['base']} at {done['base'][:12]}")
        print(f"          {'adds' if done['action'] == 'A' else 'replaces'} {done['path']} ({done['bytes']} bytes); no other file is touched")
    if done.get("pull_request"):
        pull = done["pull_request"]
        print(f"pull request #{pull['number']}{' (draft)' if pull['draft'] else ''}: {pull['url']}")
    print({"on_base": f"{settings['base']} already has this content: there is nothing to propose.",
           "ready": "ready. Nothing was pushed: run again with --open to push the branch and open the draft pull request."
                    + (" (the branch is on the remote already)" if done.get("pushed") else ""),
           "no_token": f"the draft cannot be opened: set {settings.get('token_env')}. Nothing was pushed.",
           "opened": "opened as a draft and read back: it is what was sent. Merging and publishing are a person's steps.",
           "exists": "a pull request for this content is already open. Nothing was done.",
           "closed": "nothing was proposed.", "refused": "refused. Nothing was proposed.",
           "mismatch": "THE PULL REQUEST IS NOT WHAT WAS SENT: a person looks at it before anything else happens.",
           "failed": "a step failed; what was done up to there is listed above."}[status])
    for line in done["problems"]:
        print("  ", line)
    if done["superseded"]:
        print("other open pull requests of this family, for a person to close: " + ", ".join(f"#{n}" for n in done["superseded"]))
    return {"on_base": 0, "ready": 0, "opened": 0, "exists": 0, "no_token": 2}.get(status, 1)


def model_task(args):
    """locate | write | review. Returns the exit code: 0 done, 1 refused or stopped, 2 no model to call."""
    from .. import db as dbm
    from ..config import Config
    from ..llm import BudgetExceeded, Router
    cfg = Config(args.config)
    family_dir = Path(args.family_dir)
    family = yaml.safe_load((family_dir / "family.yaml").read_text(encoding="utf-8"))
    wanted = {"locate": ["fact_topics", "fact_locators"], "write": ["content_templates"], "review": list(tasks.REVIEW_TASKS)}[args.command]
    if args.command == "review" and tasks.reviewer_problems(cfg):
        print("the review cannot run as configured:")
        for line in tasks.reviewer_problems(cfg):
            print("  ", line)
        return 2
    db_path = cfg.path("db_path")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    router = Router(cfg, dbm.connect(str(db_path)))
    missing = [task for task in wanted if not router.available(task)]
    if missing:
        keys = sorted({cfg["llm"]["providers"][cfg["llm"]["tiers"][cfg["llm"]["tasks"][t]["tier"]]["provider"]]["key_env"] for t in missing})
        print(f"no model can be called for {', '.join(missing)}: set {', '.join(keys)} and the model names in config.yaml. Nothing was called.")
        return 2
    try:
        if args.command == "locate":
            domains, documents = facts.load_registry(args.registry)
            docs, problems = facts.open_sources(family, domains, documents, args.snapshots)
            proposal, table = tasks.locate_facts(router, family, facts.load_devices(args.devices), _blocks(family, args.page_types), docs,
                                                 problems, facts.load_confirmations(family_dir, "confirmed"))
            (family_dir / "locators.proposed.json").write_text(json.dumps(proposal, ensure_ascii=False, indent=1), encoding="utf-8")
            print(facts.summary(table))
            print("wrote", family_dir / "locators.proposed.json", "- a person compares it with locators.json before it replaces it")
            return 0 if table["facts"] else 1
        table = facts.load(family_dir / "facts.json")
        if args.command == "write":
            template = tasks.write_templates(router, table, _blocks(family, args.page_types))
            (family_dir / "templates.proposed.json").write_text(json.dumps(template, ensure_ascii=False, indent=1), encoding="utf-8")
            print("the template rules accept it; wrote", family_dir / "templates.proposed.json")
            return 0
        template = json.loads((family_dir / "templates.json").read_text(encoding="utf-8"))
        inferences = facts.load_confirmations(family_dir, "inferences")
        kept = _kept(family_dir, args.page_types, table)
        rendered = twins.compose(template, table, inferences, True, kept)
        before = templates.validate(template, table) or product.check(rendered, table, None, inferences, kept)
        if before:
            print(f"not sent for review: {len(before)} problems of the rules come first, e.g. {before[0]}")
            return 1
        domains, documents = facts.load_registry(args.registry)
        docs, _ = facts.open_sources(family, domains, documents, args.snapshots)
        registry = review.load_registry(args.review_registry)
        if args.revise:
            done = tasks.review_and_revise(router, cfg, template, table, docs, registry, args.seed, _blocks(family, args.page_types), inferences,
                                           kept=kept)
        else:
            only = tasks.review_family(router, cfg, rendered, table, docs, registry, args.seed)
            done = {"decision": only["decision"], "revised": False, "rendered": rendered, "note": "",
                    "rounds": [{"round": 1, "content": templates.content_sha(rendered), **only}]}
        out = Path(args.out or family_dir)
        out.mkdir(parents=True, exist_ok=True)
        for r in done["rounds"]:
            print(f"round {r['round']}: {r['decision']}" + (f" (rewritten: {', '.join(r['rewritten'])})" if r.get("rewritten") else ""))
            for rv in r["reviews"]:
                for o in rv["packets"]:
                    print(f"  {rv['task']} (attempt {rv['attempts']}): {o['status']}, {o['statements']} statements, {o['planted']} planted, "
                          f"{len(o['vetoes'])} vetoes, {len(o['opinions'])} remarks")
                    for line in o["problems"][:5] + [f"VETO {v['where']} on {v['page']}: {v['reason']}" for v in o["vetoes"]]:
                        print("     ", line)
        # The record: which content the decision is about. The release gate accepts it for that content only.
        record = {"decision": done["decision"], "content": templates.content_sha(done["rendered"]),
                  "templates": "templates.proposed.json" if done["revised"] else "templates.json", "seed": args.seed,
                  "by": tasks.reviewers(cfg), "note": done["note"], "reviews": done["rounds"][-1]["reviews"], "rounds": done["rounds"]}
        if done["revised"]:
            (family_dir / "templates.proposed.json").write_text(json.dumps(done["template"], ensure_ascii=False, indent=1), encoding="utf-8")
            print("the writer rewrote the blocks objected to; wrote", family_dir / "templates.proposed.json",
                  "- the review below is about those templates and counts once a person has put them in place of templates.json")
        (out / "review.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"decision: {done['decision']}" + (f" ({done['note']})" if done["note"] else ""))
        print("wrote", out / "review.json")
        return 0 if done["decision"] == "clear" else 1
    except (tasks.NeedsPerson, review.CannotPlant, BudgetExceeded, RuntimeError, twins.DecisionError) as err:
        print(f"stopped: {type(err).__name__}: {err}")
        return 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="seo_agent.content_lane")
    ap.add_argument("--registry", default=str(ROOT / "content" / "registry" / "sources.yaml"))
    ap.add_argument("--devices", default=str(ROOT.parent / "src" / "data" / "fpga-base-devices.js"))
    ap.add_argument("--snapshots", default=str(ROOT / "data" / "sources"))
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--page-types", default=str(ROOT / "content" / "registry" / "page_types.yaml"))
    ap.add_argument("--review-registry", default=str(ROOT / "content" / "registry" / "review.yaml"))
    sub = ap.add_subparsers(dest="command", required=True)
    f = sub.add_parser("facts", help="build the fact table of one family")
    f.add_argument("family_dir")
    f.add_argument("--write", action="store_true", help="write facts.json into the family folder")
    g = sub.add_parser("fetch", help="take a snapshot of a registered document")
    g.add_argument("document")
    t = sub.add_parser("tables", help="list the tables of a registered document")
    t.add_argument("document")
    o = sub.add_parser("table", help="print one table as the rules read it")
    o.add_argument("document")
    o.add_argument("title")
    r = sub.add_parser("render", help="validate the templates, render every page, check the product, run the rollout dry-run")
    r.add_argument("family_dir")
    r.add_argument("--draft", action="store_true", help="also print what still waits for a person; for review only")
    r.add_argument("--live", action="store_true", help="measure the new blocks on copies of the live pages")
    r.add_argument("--siblings", type=int, default=40, help="with --live: how many other device pages to read for the type's template")
    r.add_argument("--out", help="folder for pages.json, ledger.json and the Markdown preview")
    for name, text in (("locate", "task T10: a model proposes where each fact is printed"),
                       ("write", "task T12: a model proposes the sentence templates"),
                       ("review", "task T13: two reviews of the rendered pages")):
        m = sub.add_parser(name, help=text)
        m.add_argument("family_dir")
        if name == "review":
            m.add_argument("--seed", default="review", help="what the planted errors are drawn from")
            m.add_argument("--revise", action="store_true",
                           help="after a veto, let the writer rewrite the blocks objected to, once, and review the result again")
            m.add_argument("--out", help="folder for review.json (default: the family folder)")
    for name, text in (("status", "what stands between a family and publication"),
                       ("export", "write the data file for the site, when nothing stands in the way"),
                       ("pr", "propose the data file to the site as a draft pull request, when nothing stands in the way")):
        m = sub.add_parser(name, help=text)
        m.add_argument("family_dir")
        m.add_argument("--siblings", type=int, default=40, help="how many other device pages to read for the type's template")
        if name == "status":
            m.add_argument("--live", action="store_true", help="also measure the new blocks on copies of the live pages")
        elif name == "export":
            m.add_argument("--out", help="folder for the data file (default: data/export, which is not in the repository)")
        else:
            m.add_argument("--open", action="store_true", help="push the branch and open the draft; without it nothing leaves this machine")
            m.add_argument("--repo", default=str(ROOT.parent), help="the checkout of the site's repository (default: the one this folder is in)")
    args = ap.parse_args(argv)

    if args.command == "render":
        return render(args)
    if args.command in ("status", "export", "pr"):
        return gate(args)
    if args.command in ("locate", "write", "review"):
        return model_task(args)

    if args.command == "fetch":
        _, documents = facts.load_registry(args.registry)
        entry = documents[args.document]
        state, where = fetch(entry, args.snapshots)
        snap = Snapshot(where)
        print(f"{state}: {where}")
        print(f"  revision {snap.manifest.get('revision')}   digest {snap.digest}")
        same = snap.digest == entry.get("digest") and snap.manifest.get("revision") == entry.get("revision")
        print("  equals the registry entry" if same else
              "  DIFFERS from the registry entry: a person has to look at the new revision and register it")
        return 0 if same else 1
    if args.command == "tables":
        for table in _document(args).tables:
            state = "UNREADABLE" if table.problems else f"{len(table.body)}x{table.width}"
            print(f"{state:>10}  {table.number} {table.title}   [{table.topic}]")
        return 0
    if args.command == "table":
        hits = [t for t in _document(args).tables if t.title == args.title]
        for table in hits:
            print(show(table))
        return 0 if hits else 1

    table = facts.build_family(args.family_dir, args.registry, args.devices, args.snapshots)
    print(facts.summary(table))
    if args.write:
        out = Path(args.family_dir) / "facts.json"
        out.write_text(facts.dumps(table), encoding="utf-8")
        print("wrote", out)
    return 0 if table["facts"] else 1


if __name__ == "__main__":
    sys.exit(main())
