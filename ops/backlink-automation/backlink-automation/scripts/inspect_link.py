#!/usr/bin/env python3
"""Inspect saved HTML; this does not prove public access, visibility, or indexing."""
import argparse
import hashlib
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from campaign import canonical


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.base = None
        self.links = []
        self.robots = []
        self.ignored = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"template", "script", "style"}:
            self.ignored += 1
        if self.ignored:
            return
        if tag == "base" and self.base is None:
            self.base = attrs.get("href")
        if tag == "meta" and attrs.get("name", "").lower() in {"robots", "googlebot", "bingbot"}:
            self.robots.append({"name": attrs.get("name"), "content": attrs.get("content", "")})
        if tag == "a" and attrs.get("href"):
            self.links.append({"href": attrs["href"], "rel": attrs.get("rel", "").lower().split(),
                               "element_hidden": "hidden" in attrs or attrs.get("aria-hidden") == "true"})

    def handle_endtag(self, tag):
        if tag in {"template", "script", "style"}:
            self.ignored = max(0, self.ignored - 1)


def inspect(html, page_url, target):
    page_url, target = canonical(page_url), canonical(target)
    parsed = Links()
    parsed.feed(html)
    base = urljoin(page_url, parsed.base) if parsed.base else page_url
    matches = []
    for link in parsed.links:
        try:
            absolute = canonical(urljoin(base, link["href"]))
        except ValueError:
            continue
        if absolute == target and not link["element_hidden"]:
            matches.append({"href": link["href"], "resolved_url": absolute, "rel": link["rel"]})
    return {"page_url": page_url, "target": target, "matches": matches, "robots": parsed.robots,
            "html_sha256": hashlib.sha256(html.encode()).hexdigest(),
            "public_access_verified": False, "rendered_visibility_verified": False, "indexing_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", required=True)
    parser.add_argument("--page-url", required=True)
    parser.add_argument("--target", required=True)
    args = parser.parse_args()
    result = inspect(Path(args.html).read_text(encoding="utf-8-sig"), args.page_url, args.target)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
