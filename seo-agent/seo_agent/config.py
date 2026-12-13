import re
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import yaml


def url_key(url):
    """Canonical form of a URL for comparing two spellings of the same address.
    `%2f` vs `%2F`, `,` vs `%2C`, a missing root slash, a default port or a fragment
    do not make a different page; `%2F` vs `/` does, so segments are handled one by one."""
    p = urlsplit((url or "").strip())
    host = (p.hostname or "").lower()
    if p.port and (p.scheme, p.port) not in (("https", 443), ("http", 80)):
        host += f":{p.port}"
    path = "/".join(quote(unquote(seg), safe="-._~") for seg in p.path.split("/")) or "/"
    return f"{p.scheme.lower()}://{host}{path}" + (f"?{p.query}" if p.query else "")


class Config(dict):
    """config.yaml as a dict, plus the few lookups every module needs."""

    def __init__(self, path):
        self.root = Path(path).resolve().parent
        super().__init__(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
        self.compile()

    def compile(self):
        self._types = [(t["name"], re.compile(t["pattern"])) for t in self["page_types"]]
        self.host = urlsplit(self["site"]["base_url"]).netloc

    def path(self, key):
        p = Path(self[key])
        return p if p.is_absolute() else self.root / p

    def page_type(self, url):
        path = urlsplit(url).path or "/"
        for name, rx in self._types:
            if rx.search(path):
                return name
        return "static"
