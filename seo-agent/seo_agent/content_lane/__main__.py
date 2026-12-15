"""Command line of the content lane.

  python -m seo_agent.content_lane facts <family folder> [--write]     build the fact table of one family
  python -m seo_agent.content_lane fetch <document id>                 take a snapshot of a registered document
  python -m seo_agent.content_lane tables <document id>                list the tables of a registered document
  python -m seo_agent.content_lane table <document id> "<title>"       print one table as the rules read it
"""
import argparse
import json
import sys
from pathlib import Path

import shutil
from urllib.parse import urlsplit

from . import facts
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


def main(argv=None):
    ap = argparse.ArgumentParser(prog="seo_agent.content_lane")
    ap.add_argument("--registry", default=str(ROOT / "content" / "registry" / "sources.yaml"))
    ap.add_argument("--devices", default=str(ROOT.parent / "src" / "data" / "fpga-base-devices.js"))
    ap.add_argument("--snapshots", default=str(ROOT / "data" / "sources"))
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
    args = ap.parse_args(argv)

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
