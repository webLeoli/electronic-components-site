import copy
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from seo_agent import cli, db as dbm
from seo_agent.config import Config

ROOT = Path(__file__).parent.parent


@pytest.fixture
def cfg(tmp_path):
    cfg = Config(ROOT / "config.yaml")
    for key, value in list(cfg.items()):
        cfg[key] = copy.deepcopy(value)
    cfg.root = tmp_path
    return cfg


@pytest.fixture
def conn():
    return dbm.connect(":memory:")


@pytest.fixture
def no_sleep(monkeypatch):
    """Skip the crawler's politeness delays and retry back-offs (the fake servers pause
    with their own timer, so simulated slowness is unaffected)."""
    monkeypatch.setattr(time, "sleep", lambda seconds: None)


def point_at(cfg, site, **rules):
    """Aim a config at a local fake site and crawl every page of every type."""
    cfg["site"].update(base_url=site.base, sitemap=site.base + "/sitemap.xml", brand="fakesite")
    cfg["page_types"] = [{"name": "product", "pattern": "^/product/"}, {"name": "category", "pattern": "^/category/"},
                         {"name": "blog", "pattern": "^/blog/"}, {"name": "static", "pattern": ".*"}]
    cfg["crawl"].update(sample={}, timeout=0.5, delay_ms=0, concurrency=3)
    cfg["rules"]["required_jsonld"] = {"product": ["BreadcrumbList"], "category": ["BreadcrumbList"],
                                       "blog": ["BreadcrumbList", "Article"]}
    cfg["rules"].update(rules)
    cfg.compile()
    return cfg


def run(cfg, steps):
    cli.run(SimpleNamespace(config=None, steps=steps, limit=None), cfg)
    conn = dbm.connect(cfg.path("db_path"))
    return conn, dbm.latest_run(conn, "findings")


def found(conn, run_id, base):
    """{(detector, path)} for a run: the shape the seeded expectations are written in."""
    return {(r["detector"], r["url"].replace(base, "") or "/")
            for r in conn.execute("SELECT detector, url FROM findings WHERE run_id=?", (run_id,))}
