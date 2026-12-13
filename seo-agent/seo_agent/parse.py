import hashlib
import heapq
import json
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser as HTMLParser


def _clean(text):
    return " ".join((text or "").split())


def _types(node, out):
    """Collect every @type in a JSON-LD document, however deeply nested."""
    if isinstance(node, dict):
        t = node.get("@type")
        out.update([t] if isinstance(t, str) else t or [])
        for v in node.values():
            _types(v, out)
    elif isinstance(node, list):
        for v in node:
            _types(v, out)


SKETCH_SIZE = 128


def sketch(words, k=5):
    """Bottom-k MinHash sketch of the page's distinct word 5-shingles. Two sketches give
    an unbiased estimate of the Jaccard similarity of the full texts (see `similarity`)."""
    shingles = {" ".join(words[i:i + k]) for i in range(len(words) - k + 1)}
    hashes = (int.from_bytes(hashlib.blake2b(s.encode(), digest_size=6).digest(), "big") for s in shingles)
    return heapq.nsmallest(SKETCH_SIZE, hashes)


def similarity(a, b):
    """Estimated Jaccard similarity from two bottom-k sketches (as sets)."""
    k = min(SKETCH_SIZE, len(a), len(b))
    if not k:
        return 0.0
    return sum(1 for h in heapq.nsmallest(k, a | b) if h in a and h in b) / k


def parse(html, url):
    tree = HTMLParser(html)
    host = urlsplit(url).netloc

    def attr(selector, name):
        node = tree.css_first(selector)
        return _clean(node.attributes.get(name)) if node else None

    title = tree.css_first("head title") or next(
        (t for t in tree.css("title") if t.parent and t.parent.tag != "svg"), None)

    jsonld, jsonld_errors = set(), 0
    for node in tree.css('script[type="application/ld+json"]'):
        try:
            _types(json.loads(node.text()), jsonld)
        except ValueError:
            jsonld_errors += 1

    links = set()
    for a in tree.css("a[href]"):
        parts = urlsplit(urljoin(url, a.attributes.get("href") or ""))
        if parts.scheme in ("http", "https") and parts.netloc == host:
            links.add(parts.path)

    # Search engines honour rel=canonical only in <head>, and ignore it when several disagree.
    in_head = {_clean(n.attributes.get("href")) for n in tree.css('head link[rel="canonical"]')} - {""}
    anywhere = {_clean(n.attributes.get("href")) for n in tree.css('link[rel="canonical"]')} - {""}
    # both the generic and the Google-specific robots meta apply to Googlebot
    robots = [_clean(n.attributes.get("content")) for n in tree.css('meta[name="robots"], meta[name="googlebot"]')]

    images = tree.css("img")
    h1 = [_clean(n.text()) for n in tree.css("h1")]

    tree.strip_tags(["script", "style", "noscript", "template", "svg"])
    main = tree.css_first("main") or tree.body
    words = _clean(main.text(separator=" ")).lower().split() if main else []

    return {
        "title": _clean(title.text()) if title else None,
        "description": attr('meta[name="description"]', "content"),
        "robots": ", ".join(r for r in robots if r) or None,
        "canonical": sorted(in_head)[0] if in_head else None,
        "canonical_count": len(in_head),
        "canonical_in_body": int(bool(anywhere - in_head)),
        "h1": h1,
        "jsonld": sorted(jsonld),
        "jsonld_errors": jsonld_errors,
        "internal_links": len(links),
        "images": len(images),
        "images_no_alt": sum(1 for i in images if not (i.attributes.get("alt") or "").strip()),
        "word_count": len(words),
        "text": " ".join(words),
        "content_hash": hashlib.sha1(" ".join(words).encode()).hexdigest(),
        "sketch": sketch(words),
    }
