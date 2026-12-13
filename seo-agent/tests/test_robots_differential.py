"""The robots.txt matcher against an independent implementation (Protego, the parser
Scrapy uses, which follows Google's published matching rules)."""
import random
from pathlib import Path

from protego import Protego

from seo_agent.fetch import Robots

BASE = "https://fpgacenter.com"


def agree(text, agent, url):
    ours = Robots(text, agent).blocking_rule(url) is None
    theirs = Protego.parse(text).can_fetch(url, agent)
    return ours == theirs, ours, theirs


def test_live_robots_file_on_realistic_urls():
    text = (Path(__file__).parent / "fixtures" / "robots-live.txt").read_text()
    paths = ["/", "/product/altera/EPM1270GT144C4", "/product/texas-instruments/REG101NA-2.5%2F250",
             "/product/micron-technology/MT61M512M32KPA-14%20N%3AC", "/admin/", "/admin/login", "/api/rfq", "/data/x.json",
             "/search", "/search?q=fpga", "/rfq", "/rfq?part=XC7Z020", "/tools/fpga-part-number-decoder",
             "/tools/fpga-part-number-decoder?pn=5SGXEA7", "/category/sram", "/category/sram?page=2",
             "/category/sram?sort=asc", "/category/sram?page=2&order=desc", "/category/sram?status=active",
             "/category/sram?mount=smd&stock=1", "/blog/x?_rsc=abc", "/blog/x?utm=1&_rsc=abc", "/category/sort=1"]
    checked = 0
    for agent in ("Googlebot", "Bingbot", "OAI-SearchBot", "PerplexityBot", "SomeOtherBot"):
        for path in paths:
            same, ours, theirs = agree(text, agent, BASE + path)
            assert same, (agent, path, ours, theirs)
            checked += 1
    assert checked == 115
    assert Robots(text, "Googlebot").blocking_rule(BASE + "/category/sram?sort=asc") == "/*?*sort="


class ProtegoRanking(Robots):
    """Our matcher with Protego's one known deviation from Google: Protego escapes `?` to
    `%3F` inside patterns before measuring their length, which makes such rules win ties
    they would lose under Google's rule ("length of the pattern as written")."""

    @staticmethod
    def specificity(pattern):
        return len(pattern.replace("?", "%3F"))


PATHS = ["/", "/a", "/a/", "/a/b", "/a/b/c", "/ab", "/abc", "/admin/x", "/x.html", "/x.html?y=1", "/a/x.html",
         "/b/q/c", "/b/c", "/a?x=1", "/a/b?sort=1", "/a/q?p=1&sort=2", "/zzz", "/a/b/", "/a/c/d/"]
PLAIN = ["/", "/a", "/a/", "/a/b", "/ab", "/admin/", "/x.html", "/*", "/a*", "/*/b", "/*.html", "/*.html$",
         "/a$", "/b/*/c", "/a/b$", "*", "/a/*/"]
WITH_QUERY = PLAIN + ["/a/*?*sort=", "/*?", "/a?x=1", "/*?*sort=", "/a/b?"]


def random_cases(seed, pieces, rounds=400):
    rng = random.Random(seed)
    for _ in range(rounds):
        text = ""
        for agent in rng.choice([["*"], ["Googlebot"], ["*", "Googlebot"], ["Googlebot", "*"],
                                 ["Googlebot", "*", "Googlebot"], ["*", "Otherbot", "*"]]):
            rules = [(rng.choice(["Allow", "Disallow"]), rng.choice(pieces)) for _ in range(rng.randint(1, 6))]
            text += f"User-agent: {agent}\n" + "".join(f"{k}: {v}\n" for k, v in rules) + "\n"
        for path in PATHS:
            yield text, "https://x.example" + path


def test_random_rule_sets_agree_exactly():
    checked = 0
    for text, url in random_cases(7, PLAIN):
        same, ours, theirs = agree(text, "Googlebot", url)
        assert same, (text, url, ours, theirs)
        checked += 1
    assert checked == 7600


def test_rules_with_query_strings_differ_only_by_protegos_ranking_quirk():
    differ = checked = 0
    for text, url in random_cases(11, WITH_QUERY):
        theirs = Protego.parse(text).can_fetch(url, "Googlebot")
        assert (ProtegoRanking(text, "Googlebot").blocking_rule(url) is None) == theirs, (text, url)
        differ += (Robots(text, "Googlebot").blocking_rule(url) is None) != theirs
        checked += 1
    assert checked == 7600 and 0 < differ < 76          # under 1% of cases, all explained above


def test_google_semantics_where_the_two_differ():
    # Both rules match /a/b?sort=1. As written, "/a/b" (4 chars) is longer than "/*?" (3),
    # so under Google's rule the Allow wins.
    text = "User-agent: *\nDisallow: /*?\nAllow: /a/b\n"
    assert Robots(text, "Googlebot").blocking_rule("https://x.example/a/b?sort=1") is None
    # Equal length ("/*?" and "/a/"): the least restrictive rule wins.
    text = "User-agent: *\nDisallow: /*?\nAllow: /a/\n"
    assert Robots(text, "Googlebot").blocking_rule("https://x.example/a/q?p=1") is None
    assert Robots(text, "Googlebot").blocking_rule("https://x.example/b?p=1") == "/*?"
