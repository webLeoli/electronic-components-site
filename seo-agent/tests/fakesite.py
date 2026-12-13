"""A small website served on localhost with defects planted at known URLs. Because every
defect is listed in `expected`, a full pipeline run against it measures both what the
agent misses and what it reports wrongly."""
import gzip
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TEMPLATE = " ".join(f"tpl{i}" for i in range(50))           # text every product page shares


def body_words(seed, n=300, start=0):
    return " ".join(f"{seed}w{i}" for i in range(start, start + n))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def do_GET(self):
        site = self.server.site
        site.hits[self.path] += 1
        route = site.routes.get(self.path)
        status, headers, body, delay = route(site.hits[self.path]) if route else (404, {}, "not found", 0)
        if delay:
            threading.Event().wait(delay)
        data = body if isinstance(body, bytes) else body.encode()
        try:
            self.send_response(status)
            for k, v in {"Content-Type": "text/html; charset=utf-8", **headers}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass  # the client gave up (timeout test)

    def log_message(self, *args):
        pass


class FakeSite:
    def __init__(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.site = self
        self.server.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.routes, self.hits = {}, Counter()
        self.sitemaps = {"a": [], "b": []}
        self.expected = set()
        self.robots = "User-agent: *\nDisallow: /private/\n"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.route("/robots.txt", lambda n: (200, {"Content-Type": "text/plain"}, self.robots, 0))
        self.route("/sitemap.xml", lambda n: (200, {"Content-Type": "application/xml"}, self._index(), 0))
        self.route("/sm-a.xml.gz", lambda n: (200, {"Content-Type": "application/gzip"}, gzip.compress(self._urlset("a").encode()), 0))
        self.route("/sm-b.xml", lambda n: (200, {"Content-Type": "application/xml"}, self._urlset("b"), 0))

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def _index(self):
        items = "".join(f"<sitemap><loc>{self.base}{p}</loc></sitemap>" for p in ("/sm-a.xml.gz", "/sm-b.xml"))
        return f'<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</sitemapindex>'

    def _urlset(self, name):
        items = "".join(f"<url><loc>{self.base}{p}</loc><lastmod>2026-01-{1 + i % 28:02d}T00:00:{i % 60:02d}Z</lastmod></url>"
                        for i, p in enumerate(self.sitemaps[name]))
        return f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>'

    def route(self, path, fn):
        self.routes[path] = fn

    def html(self, path, *, title=..., description=..., h1=..., canonical=..., body=None, head="", in_body="",
             jsonld=("BreadcrumbList",), robots=None):
        name = path.rsplit("/", 1)[-1] or "home"
        title = f"{name} widget by Acme Corp | FakeSite" if title is ... else title
        description = (f"{name}: a dependable widget for demanding designs, with full traceability "
                       "and fast quoting from FakeSite.") if description is ... else description
        h1 = [name] if h1 is ... else h1
        canonical = self.base + path if canonical is ... else canonical
        body = body_words(name.replace("%", "")) if body is None else body
        parts = [f"<title>{title}</title>" if title else "",
                 f'<meta name="description" content="{description}">' if description else "",
                 f'<link rel="canonical" href="{canonical}">' if canonical else "",
                 f'<meta name="robots" content="{robots}">' if robots else ""]
        parts += [f'<script type="application/ld+json">{{"@context":"https://schema.org","@type":"{t}"}}</script>'
                  for t in jsonld]
        return (f"<!doctype html><html lang=\"en\"><head>{''.join(parts)}{head}</head><body><nav>site menu links</nav>"
                f"<main>{''.join(f'<h1>{h}</h1>' for h in h1)}{in_body}<p>{body}</p><p>{TEMPLATE}</p></main>"
                "<footer>footer text</footer></body></html>")

    def page(self, path, expect=(), sitemap="a", status=200, headers=None, delay=0, **html):
        """Add a page to the site and its sitemap. `expect` lists the detectors that must
        fire for it; a page added without `expect` must produce no finding at all."""
        content = self.html(path, **html)
        self.route(path, lambda n: (status, headers or {}, content, delay(n) if callable(delay) else delay))
        if sitemap:
            self.sitemaps[sitemap].append(path)
        self.expected |= {(d, path) for d in ([expect] if isinstance(expect, str) else expect)}


def seeded_site():
    """~90 pages: clean ones of every type, plus one page per defect the agent claims to
    detect, plus look-alikes that must NOT be reported."""
    s = FakeSite()
    P = "/product/acme/"
    for i in range(40):
        s.page(f"{P}P{i}")
    for i in range(6):
        s.page(f"/category/c{i}", sitemap="b")
        s.page(f"/blog/post{i}", sitemap="b", jsonld=("BreadcrumbList", "TechArticle"))
    s.page("/", sitemap="b", canonical=s.base)
    s.sitemaps["b"].append("/")                                       # listed twice: must not double count

    # --- facts -------------------------------------------------------------------------
    s.page(P + "gone", "not_200", status=404)
    s.page(P + "error", "not_200", status=500)
    s.page(P + "timeout", "not_200", delay=2)
    s.route(P + "moved", lambda n: (302, {"Location": P + "P1"}, "", 0))
    s.sitemaps["a"].append(P + "moved")
    s.expected.add(("redirected", P + "moved"))
    s.page(P + "noindex-meta", "noindex_in_sitemap", robots="NOINDEX, follow")
    s.page(P + "noindex-none", "noindex_in_sitemap", robots="none")
    s.page(P + "noindex-googlebot", "noindex_in_sitemap", head='<meta name="googlebot" content="noindex">')
    s.page(P + "noindex-header", "noindex_in_sitemap", headers={"X-Robots-Tag": "noindex"})
    s.page(P + "canon-other", "canonical_mismatch", canonical=s.base + P + "P2")
    s.page(P + "canon-slash", "canonical_mismatch", canonical=s.base + P + "canon-slash/")
    s.page(P + "canon-none", "canonical_missing", canonical=None)
    s.page(P + "canon-body", "canonical_outside_head", canonical=None,
           in_body=f'<link rel="canonical" href="{s.base}{P}canon-body">')
    s.page(P + "canon-multi", "canonical_multiple", head=f'<link rel="canonical" href="{s.base}{P}P3">')
    s.page(P + "no-title", "title_missing", title=None)
    s.page(P + "no-desc", "description_missing", description=None)
    s.page(P + "no-h1", "h1_missing", h1=[])
    s.page(P + "two-h1", "h1_multiple", h1=["two-h1", "another heading"])
    same = dict(title="Identical widget title on two pages | FakeSite",
                description="This exact description is shared by two different product pages, which is a real duplicate.")
    s.page(P + "dup-a", ("duplicate_title", "duplicate_description"), **same)
    s.page(P + "dup-b", **same)
    s.page(P + "no-ld", "jsonld_missing", jsonld=())
    s.page(P + "bad-ld", "jsonld_invalid", head='<script type="application/ld+json">{"@type": "Product",}</script>')
    s.page("/blog/no-article", "jsonld_missing", sitemap="b")
    s.page(P + "no-alt", "images_no_alt", in_body='<img src="/a.png"><img src="/b.png" alt="described">')
    s.page("/private/secret", sitemap="b")
    s.expected.add(("robots_blocked", "/private/"))

    # --- heuristics --------------------------------------------------------------------
    s.page(P + "long-title", "title_too_long", title="An extremely long product title that keeps going well past what any search result would show")
    s.page(P + "short-title", "title_too_short", title="Tiny | FakeSite")
    s.page(P + "long-desc", "description_too_long", description="word " * 40)
    s.page(P + "short-desc", "description_too_short", description="Too short to be useful.")
    s.page(P + "slow", "slow_ttfb", delay=0.35)
    s.page(P + "thin", "thin_outlier", body=body_words("thin", 20))
    s.page(P + "twin-a", "near_duplicate", body=body_words("twin"))
    s.page(P + "twin-b", body=body_words("twin", 295) + " five different closing words here")

    # --- look-alikes that are fine -------------------------------------------------------
    s.page(P + "cousin-a", body=body_words("cousin", 150) + " " + body_words("ca", 150))   # half shared: not a duplicate
    s.page(P + "cousin-b", body=body_words("cousin", 150) + " " + body_words("cb", 150))
    s.page(P + "near-a", body=body_words("near", 255) + " " + body_words("na", 45))        # ~77% shared: close, but
    s.page(P + "near-b", body=body_words("near", 255) + " " + body_words("nb", 45))        # under the 80% line
    s.page(P + "A%2FB", canonical=s.base + P + "A%2fB")                   # same URL, lower-case escape
    s.page(P + "X%2CY", canonical=s.base + P + "X,Y")                     # same URL, comma not escaped
    s.page(P + "canon-rel", canonical=P + "canon-rel")                    # relative canonical to itself
    s.page(P + "body-meta", title=None, description=None,                 # metadata streamed into <body>
           in_body='<title>body-meta widget by Acme Corp | FakeSite</title><meta name="description" '
                   'content="body-meta: metadata that arrives late in the document is still metadata, fine.">')
    s.page(P + "slow-once", delay=lambda n: 0.35 if n == 1 else 0)        # one cold response is not "slow"
    s.route(P + "throttle-once", lambda n, html=s.html(P + "throttle-once"):
            (429, {"Retry-After": "0"}, "", 0) if n == 1 else (200, {}, html, 0))
    s.route(P + "throttle-always", lambda n: (429, {"Retry-After": "0"}, "", 0))
    s.sitemaps["a"] += [P + "throttle-once", P + "throttle-always"]       # being rate-limited is not a page defect
    return s
