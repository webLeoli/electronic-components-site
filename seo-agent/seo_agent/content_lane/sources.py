"""Official source documents: snapshot, checksum, and the rule that decides whether a source may be used.

A document on a Fluid Topics portal (docs.altera.com is one) is a "map": a table of contents whose
entries are HTML topics, plus attachments such as the PDF rendition. A snapshot stores all of it and a
manifest with one sha256 per topic. The snapshot digest is the sha256 of the sorted "id:sha256" lines,
so two fetches of the same publication give the same digest and any changed topic changes it.

Snapshots hold the manufacturer's text and are not committed. Registry entries (document number,
revision, address, digest) are.
"""
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests

from .text import plain  # noqa: F401  (re-exported)

# A plain client name: requests to a manufacturer's site carry nothing that identifies this project.
USER_AGENT = "Mozilla/5.0 (compatible; document-reader/0.1)"


class SourceError(Exception):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def digest_of(manifest):
    lines = sorted(f'{t["content_id"]}:{t["sha256"]}' for t in manifest["topics"])
    lines += sorted(f'{r["resource_id"]}:{r["sha256"]}' for r in manifest.get("figures") or [])
    return sha256("\n".join(lines).encode())


def _walk(nodes, depth=0, trail=()):
    for node in nodes:
        here = trail + (node.get("title") or "",)
        yield depth, here, node
        yield from _walk(node.get("children") or [], depth + 1, here)


def fetch_fluidtopics(base, map_id, out_dir, delay=0.25, session=None, get=None):
    """Download one map into out_dir and write manifest.json. Returns the manifest."""
    sess = session or requests.Session()
    sess.headers["User-Agent"] = USER_AGENT

    def default_get(url):
        for attempt in range(3):
            r = sess.get(url, timeout=60)
            if r.status_code in (429, 502, 503, 504) and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            if r.status_code != 200:
                raise SourceError(f"{url}: HTTP {r.status_code}")
            time.sleep(delay)
            return r.content
        raise SourceError(f"{url}: no answer")

    get = get or default_get
    out = Path(out_dir)
    (out / "topics").mkdir(parents=True, exist_ok=True)
    api = f"{base.rstrip('/')}/api/khub/maps/{map_id}"

    meta = json.loads(get(api))
    toc = json.loads(get(api + "/toc"))
    (out / "map.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "toc.json").write_text(json.dumps(toc, ensure_ascii=False, indent=1), encoding="utf-8")

    topics, seen = [], set()
    for order, (depth, trail, node) in enumerate(_walk(toc)):
        cid = node["contentId"]
        if cid in seen:
            continue
        seen.add(cid)
        body = get(f"{api}/topics/{cid}/content")
        (out / "topics" / f"{cid}.html").write_bytes(body)
        topics.append({"order": order, "depth": depth, "title": node.get("title") or "", "trail": list(trail),
                       "content_id": cid, "toc_id": node.get("tocId"), "sha256": sha256(body), "bytes": len(body)})

    # Figures drawn as SVG carry their labels as text; they are stored so a rule can read them.
    figures, wanted = [], re.compile(re.escape(api) + r"/resources/([A-Za-z0-9_~\-]+)/content\?filename=([A-Za-z0-9_.\-]+\.svg)")
    (out / "figures").mkdir(exist_ok=True)
    for t in topics:
        body = (out / "topics" / f"{t['content_id']}.html").read_text(encoding="utf-8")
        for rid, filename in dict.fromkeys(wanted.findall(body)):
            if any(f["resource_id"] == rid for f in figures):
                continue
            data = get(f"{api}/resources/{rid}/content?filename={filename}")
            (out / "figures" / f"{rid}.svg").write_bytes(data)
            figures.append({"resource_id": rid, "filename": filename, "topic": t["content_id"],
                            "sha256": sha256(data), "bytes": len(data)})

    attachments = []
    for att in json.loads(get(api + "/attachments")):
        if att.get("mimeType") != "application/pdf" or att.get("externalLink"):
            continue
        body = get(f"{api}/attachments/{att['id']}/content")
        if not body.startswith(b"%PDF"):
            raise SourceError(f"attachment {att.get('file')} is not a PDF")
        name = "attachment-" + sha256(body)[:12] + ".pdf"
        (out / name).write_bytes(body)
        attachments.append({"file": att.get("file"), "stored_as": name, "sha256": sha256(body), "bytes": len(body)})

    md = {m["key"]: m.get("values") or [] for m in meta.get("metadata") or []}
    one = lambda key: (md.get(key) or [None])[0]
    manifest = {
        "portal": "fluidtopics", "base": base.rstrip("/"), "map_id": map_id,
        "title": meta.get("title"), "document_number": one("partnum"), "revision": one("pubdate"),
        "group_id": one("group_content_id") or meta.get("clusterId"),
        "publication_id": one("publication_content_id") or meta.get("originId"),
        "is_latest": one("islatest"), "reader_url": base.rstrip("/") + (meta.get("readerUrl") or ""),
        "topics": topics, "figures": figures, "attachments": attachments,
    }
    manifest["digest"] = digest_of(manifest)
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest


class Snapshot:
    """A stored snapshot. Every read re-checks the bytes against the manifest."""

    def __init__(self, directory):
        self.dir = Path(directory)
        path = self.dir / "manifest.json"
        if not path.exists():
            raise SourceError(f"no snapshot at {self.dir}")
        self.manifest = json.loads(path.read_text(encoding="utf-8"))
        self.topics = self.manifest["topics"]
        self._cache = {}

    @property
    def digest(self):
        return self.manifest["digest"]

    def verify(self):
        """Recompute every checksum. Returns the list of problems (empty when intact)."""
        problems = []
        for t in self.topics:
            path = self.dir / "topics" / f"{t['content_id']}.html"
            if not path.exists():
                problems.append(f"missing topic {t['title']!r}")
            elif sha256(path.read_bytes()) != t["sha256"]:
                problems.append(f"topic {t['title']!r} does not match its checksum")
        for f in self.manifest.get("figures") or []:
            path = self.dir / "figures" / f"{f['resource_id']}.svg"
            if not path.exists() or sha256(path.read_bytes()) != f["sha256"]:
                problems.append(f"figure {f['filename']} is missing or does not match its checksum")
        if digest_of(self.manifest) != self.manifest["digest"]:
            problems.append("manifest digest does not match its topic list")
        return problems

    def html(self, content_id):
        if content_id not in self._cache:
            entry = next((t for t in self.topics if t["content_id"] == content_id), None)
            if entry is None:
                raise SourceError(f"topic {content_id} is not in the manifest")
            body = (self.dir / "topics" / f"{content_id}.html").read_bytes()
            if sha256(body) != entry["sha256"]:
                raise SourceError(f"topic {entry['title']!r} does not match its checksum")
            self._cache[content_id] = body.decode("utf-8")
        return self._cache[content_id]

    def figure_svg(self, resource_id):
        entry = next((f for f in self.manifest.get("figures") or [] if f["resource_id"] == resource_id), None)
        if entry is None:
            raise SourceError(f"figure {resource_id} is not in the manifest")
        body = (self.dir / "figures" / f"{resource_id}.svg").read_bytes()
        if sha256(body) != entry["sha256"]:
            raise SourceError(f"figure {entry['filename']} does not match its checksum")
        return body.decode("utf-8", errors="replace")

    def pdf_path(self):
        for att in self.manifest.get("attachments") or []:
            path = self.dir / att["stored_as"]
            if path.exists() and sha256(path.read_bytes()) == att["sha256"]:
                return path
        return None


def check_source(entry, official_domains, snapshot, family_name, text_of):
    """The rule in figure 10, step 1. Returns (ok, [reasons it is not ok]).

    entry             registry record: id, vendor, url, revision, digest, status
    official_domains  {vendor: [host, ...]}
    snapshot          Snapshot or None
    family_name       the family as the site's own device list names it, e.g. "Cyclone V E"
    text_of           function(snapshot) -> the document's plain text
    """
    reasons = []
    for field in ("id", "vendor", "url", "revision", "digest"):
        if not entry.get(field):
            reasons.append(f"registry entry has no {field}")
    host = urlsplit(entry.get("url") or "").hostname or ""
    if host not in (official_domains.get(entry.get("vendor")) or []):
        reasons.append(f"host {host or '(none)'} is not a registered official domain of {entry.get('vendor')}")
    if entry.get("status") != "registered":
        reasons.append("a person has not registered this document yet")
    if snapshot is None:
        reasons.append("no snapshot on disk")
        return False, reasons
    damaged = snapshot.verify()
    reasons += damaged
    if snapshot.digest != entry.get("digest"):
        reasons.append("snapshot digest differs from the registered digest")
    if snapshot.manifest.get("revision") != entry.get("revision"):
        reasons.append(f"snapshot revision {snapshot.manifest.get('revision')} differs from the registered {entry.get('revision')}")
    if urlsplit(snapshot.manifest.get("base") or "").hostname != host:
        reasons.append("snapshot was not taken from the registered address")
    if not family_name:
        reasons.append("the family has no name in the site's device list")
    elif damaged:
        pass                                   # a snapshot that fails its checksums is not read, not even for this
    elif not mentions(text_of(snapshot), family_name):
        reasons.append(f"the document never mentions {family_name!r}")
    return not reasons, reasons


def mentions(text, name):
    return plain(name) in plain(text)
