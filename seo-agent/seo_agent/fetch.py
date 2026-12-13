import re
import time
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter


def session(cfg):
    s = requests.Session()
    s.headers["User-Agent"] = cfg["site"]["user_agent"]
    s.mount("https://", HTTPAdapter(pool_maxsize=cfg["crawl"]["concurrency"] * 2))
    return s


def get(sess, url, timeout=30, tries=3):
    """GET with a small retry for transient failures; honours Retry-After on 429."""
    for attempt in range(tries):
        try:
            r = sess.get(url, timeout=timeout)
        except requests.RequestException:
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code in (429, 502, 503, 504) and attempt < tries - 1:
            wait = r.headers.get("Retry-After", "")
            time.sleep(min(int(wait) if wait.isdigit() else 3 * (attempt + 1), 30))
            continue
        return r
    return r


class Robots:
    """robots.txt matcher with Google semantics: `*` and `$` wildcards, longest rule
    wins, Allow wins ties. (urllib.robotparser ignores wildcards.)"""

    def __init__(self, text, agent="*"):
        groups, current, last_was_rule = {}, [], True
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (p.strip() for p in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if last_was_rule:           # a new group starts; consecutive agent lines share it
                    current = []
                current.append(value.lower())
                groups.setdefault(value.lower(), [])
                last_was_rule = False
            elif key in ("allow", "disallow"):
                last_was_rule = True
                if value:
                    for name in current:    # groups naming the same agent are merged
                        groups[name].append((key == "allow", value, self._compile(value)))
        self.rules = groups.get(agent.lower(), groups.get("*", []))

    @staticmethod
    def _compile(pattern):
        anchored = pattern.endswith("$")
        body = ".*".join(re.escape(p) for p in pattern.rstrip("$").split("*"))
        return re.compile(body + ("$" if anchored else ""))

    @staticmethod
    def specificity(pattern):
        """Google ranks competing rules by the length of the pattern as written."""
        return len(pattern)

    def blocking_rule(self, url):
        """The Disallow pattern that blocks this URL, or None if it is crawlable."""
        parts = urlsplit(url)
        target = (parts.path or "/") + ("?" + parts.query if parts.query else "")
        best = None
        for allow, pattern, rx in self.rules:
            if rx.match(target):
                rank = (self.specificity(pattern), allow)
                if best is None or rank > best[0]:
                    best = (rank, allow, pattern)
        return None if best is None or best[1] else best[2]
