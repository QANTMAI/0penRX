"""Guard: the per-drug static pages + sitemap stay in sync with catalog.js.

build_drug_pages.py emits one crawlable page per drug at drugs/<slug>/index.html
plus sitemap.xml. If the catalog changes without regenerating, search engines
and AI crawlers index stale data. This test fails CI when that happens.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "data"))

import build_drug_pages  # noqa: E402
from build_drug_pages import CATALOG_PATH, build, load_catalog  # noqa: E402

CATALOG = load_catalog(CATALOG_PATH)
FILES = build(CATALOG)


def test_every_drug_has_a_page():
    for d in CATALOG:
        assert f"drugs/{d['slug']}/index.html" in FILES


def test_pages_and_sitemap_in_sync():
    stale = []
    for rel, content in FILES.items():
        p = REPO / rel
        if not p.exists() or p.read_text(encoding="utf-8") != content:
            stale.append(rel)
    assert not stale, (
        f"stale per-drug pages — run: python data/build_drug_pages.py ({stale[:5]})"
    )


def test_no_orphan_pages():
    valid = {f"drugs/{d['slug']}/index.html" for d in CATALOG}
    drugs_dir = REPO / "drugs"
    if drugs_dir.is_dir():
        for slug_dir in drugs_dir.iterdir():
            if (slug_dir / "index.html").exists():
                rel = f"drugs/{slug_dir.name}/index.html"
                assert rel in valid, f"orphan drug page (slug not in catalog): {rel}"


def test_sitemap_lists_homepage_drugs_and_privacy():
    sitemap = FILES["sitemap.xml"]
    locs = set(re.findall(r"<loc>(.*?)</loc>", sitemap))
    assert "https://0penrx.org/" in locs
    assert "https://0penrx.org/privacy/" in locs
    assert "https://0penrx.org/compare-platforms/" in locs
    assert "https://0penrx.org/uninsured-guide/" in locs
    for d in CATALOG:
        assert f"https://0penrx.org/drugs/{d['slug']}/" in locs
    # homepage + every drug + the standalone content pages
    assert len(locs) == len(CATALOG) + 1 + len(build_drug_pages.CONTENT_PAGES)


def test_each_page_has_canonical_and_valid_jsonld():
    for d in CATALOG:
        h = FILES[f"drugs/{d['slug']}/index.html"]
        assert f'rel="canonical" href="https://0penrx.org/drugs/{d["slug"]}/"' in h
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)
        assert m, f"no JSON-LD in {d['slug']} page"
        graph = json.loads(m.group(1))
        types = {b["@type"] for b in graph}
        assert "Drug" in types and "BreadcrumbList" in types
        assert f'id="drugpage" data-slug="{d["slug"]}"' in h


def test_every_drug_page_is_linked_from_another_drug_page():
    for d in CATALOG:
        link = f'href="/drugs/{d["slug"]}/"'
        assert any(
            link in FILES[f"drugs/{x['slug']}/index.html"]
            for x in CATALOG
            if x is not d
        ), f"no drug page links to {d['slug']}"


def test_pages_show_the_price_date_and_claim_no_stock():
    for d in CATALOG:
        h = FILES[f"drugs/{d['slug']}/index.html"]
        assert f'<time datetime="{d["verified"]}">' in h
        assert "schema.org/InStock" not in h


def test_hub_lists_every_direct_price():
    hub = FILES["manufacturer-direct-prices/index.html"]
    direct = [d for d in CATALOG if d["heroType"] == "ExternalLinkRouting"]
    assert hub.count('<th scope="row">') == len(direct)
    for d in direct:
        assert d["priceSource"].startswith("https://")
        assert f'href="/drugs/{d["slug"]}/"' in hub


def test_no_page_advertises_a_zero_percent_discount():
    """Drugs sold at list price (e.g. Insulin Lispro) must not say '0% off'."""
    at_list = [d for d in CATALOG if build_drug_pages.savpct(d) == 0]
    assert at_list, "expected at least one drug priced at list"
    for rel, content in FILES.items():
        assert not re.search(r"(?<!\d)0% off", content), rel
    index = (REPO / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"(?<!\d)0% off", index)
