"""Generate one static, crawlable page per catalog drug at /drugs/<slug>/.

Each page has its own URL, <title>, meta, canonical, Open Graph, and JSON-LD
(Drug + Offer + BreadcrumbList), with the full detail baked into static HTML so
search engines and no-JS AI crawlers can index/cite it. On load, app.js detects
`#drugpage` and replaces the static fallback with the exact interactive modal
body + live FDA data — so a per-drug page and the home-page pop-out look
identical to a user.

Source of truth is assets/catalog.js. Regenerates drugs/<slug>/index.html for
every drug and rewrites sitemap.xml. CI (test_drug_pages.py) fails on drift.

Usage:
    python data/build_drug_pages.py            # (re)generate all pages + sitemap
    python data/build_drug_pages.py --check     # exit 1 if anything is stale
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys

_DATA_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_DATA_DIR)
CATALOG_PATH = os.path.join(_REPO_ROOT, "assets", "catalog.js")
DRUGS_DIR = os.path.join(_REPO_ROOT, "drugs")
SITEMAP = os.path.join(_REPO_ROOT, "sitemap.xml")
SITE = "https://0penrx.org"
TODAY = "2026-12-28"  # sitemap lastmod; bump on regeneration

MONTHS = "January February March April May June July August September October November December".split()

sys.path.insert(0, _DATA_DIR)
from build_coupons import PARTNER_URL, load_catalog  # noqa: E402

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; img-src 'self' data:; connect-src 'self' "
    "https://rxnav.nlm.nih.gov https://api.fda.gov https://data.medicaid.gov "
    "https://clinicaltables.nlm.nih.gov https://openrx-api.onrender.com; "
    "base-uri 'self'; object-src 'none'; form-action 'self'; upgrade-insecure-requests"
)

# Mirror of the GoodRx slug overrides in assets/app.js (a few dosage-form slugs
# resolve to a bare GoodRx page).
GOODRX_SLUG = {
    "humira-pen": "humira",
    "humira-syringe": "humira",
    "orencia-sc": "orencia",
    "premarin-vc": "premarin-vaginal-cream",
    "zepbound-kwikpen": "zepbound",
}


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def _clean(s: str) -> str:
    return (s or "").replace("®", "").replace("™", "").strip()


def money(n) -> str:
    return f"${float(n):.2f}"


def savpct(d) -> int:
    return (
        round((1 - d["price"] / d["retail"]) * 100) if d["retail"] > d["price"] else 0
    )


def long_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{MONTHS[int(m) - 1]} {int(d)}, {y}"


def checked_html(d) -> str:
    """Visible price date and source. Mirrored by checkedHTML() in assets/app.js."""
    src = d.get("priceSource") or ""
    if src.startswith("https://"):
        host = re.sub(r"^https://(www\.)?", "", src).split("/")[0]
        source = f'<a href="{esc(src)}" target="_blank" rel="noopener noreferrer">{esc(host)} ↗</a>'
    else:
        source = f'<a href="{esc(goodrx_url(d))}" target="_blank" rel="noopener noreferrer">GoodRx ↗</a>'
    return (
        f'<p class="note-sm">Price checked <time datetime="{d["verified"]}">{long_date(d["verified"])}</time>. '
        f"Source: {source}. Drug class: {esc(d['pharmClass'])}.</p>"
    )


def dailymed_url(d) -> str:
    token = re.split(r"[\s(]", d["name"].replace("®", "").replace("™", "").strip())[0]
    return f"https://dailymed.nlm.nih.gov/dailymed/search.cfm?query={token}"


def goodrx_url(d) -> str:
    return f"https://www.goodrx.com/{GOODRX_SLUG.get(d['slug'], d['slug'])}"


def description(d) -> str:
    # Search engines show ~160 chars of a description (Bing flags longer), so
    # compose to <=160 with graceful degradation: drop the generic name first,
    # then the retail comparison — the drug name and price always stay.
    name, gen = _clean(d["name"]), d["generic"]
    if d.get("priceBasis") == "medicare-negotiated":
        tail = "Not a cash price. Live FDA data, shortages and recalls — 0penRX."
        variants = [
            f"{name} ({gen}) Medicare Part D negotiated price {money(d['price'])}. {tail}",
            f"{name} Medicare Part D negotiated price {money(d['price'])}. {tail}",
        ]
    else:
        tail = "Live FDA data, the free GoodRx card and savings programs. Verify before use."
        # At (or a rounding error from) list price there is no discount to advertise.
        off = (
            f"{savpct(d)}% off {money(d['retail'])} retail"
            if savpct(d) > 0
            else "about the list price"
        )
        variants = [
            f"{name} ({gen}) cash price without insurance: {money(d['price'])} — {off}. {tail}",
            f"{name} cash price without insurance: {money(d['price'])} — {off}. {tail}",
            f"{name} cash price without insurance: {money(d['price'])}. {tail}",
        ]
    return next((v for v in variants if len(v) <= 160), variants[-1])


# ── Static fallback (what crawlers/no-JS read; JS replaces it with the live view)
def detail_static(d) -> str:
    ext = d["heroType"] == "ExternalLinkRouting"
    p = []
    p.append(f'<h1 class="p-name">{esc(d["name"])}</h1>')
    p.append(
        f'<div class="p-sub">{esc(d["generic"])} · {esc(_clean(d["company"]))} · {esc(d["category"])}</div>'
    )
    hero_sub = (
        "Medicare Part D price · not a cash price"
        if d.get("priceBasis") == "medicare-negotiated"
        else f"{'manufacturer direct' if ext else 'GoodRx cash-pay'} · reference"
    )
    sav_block = (
        f'<div><div class="p-hero-vs" style="color:var(--good);font-weight:700">{savpct(d)}% savings</div>'
        f'<div class="p-hero-vs">vs {money(d["retail"])} list or average retail</div></div>'
        if d["retail"] > d["price"] and d.get("priceBasis") != "medicare-negotiated"
        else ""
    )
    p.append(
        f'<div class="p-hero"><div><div class="p-big">{money(d["price"])}</div>'
        f'<div class="p-hero-sub">{hero_sub}</div></div>{sav_block}</div>'
    )
    if d.get("status") == "limited":
        p.append('<span class="status-badge status-limited">Limited Access</span>')
    elif d.get("status") == "archived":
        p.append(
            '<span class="status-badge status-archived">Archived · Verify Availability</span>'
        )
    if d.get("priceNote"):
        p.append(f'<p class="price-note">{esc(d["priceNote"])}</p>')
    p.append(checked_html(d))
    elig = d.get("eligibility")
    warn = {
        "insured-only": "⚠ Requires commercial insurance — not available to cash-pay patients",
        "medicare-only": "⚠ Medicare Part D beneficiaries only",
        "mixed": "⚠ Pricing channel varies — see price note for details",
    }.get(elig)
    if warn:
        p.append(f'<p class="eligibility-warn">{warn}</p>')
    if not ext and d.get("bin") == "015995":
        p.append('<h2 class="label">Cash discount card</h2>')
        p.append(
            f'<div class="coupon"><div class="coupon-t">GoodRx cash-discount network <span class="row-price">{money(d["price"])}</span></div>'
            '<div class="cfields">'
            '<div class="cf"><div class="cf-l">BIN</div><div class="cf-v">015995</div></div>'
            '<div class="cf"><div class="cf-l">PCN</div><div class="cf-v">GDC</div></div>'
            '<div class="cf"><div class="cf-l">Group</div><div class="cf-v">MAHA</div></div>'
            '<div class="cf"><div class="cf-l">Member</div><div class="cf-v">RXFINDER</div></div>'
            "</div></div>"
        )
        p.append(
            '<p class="note-sm">Free, no signup. The cheapest card varies by drug &amp; pharmacy — price-check '
            '<a href="https://www.singlecare.com/prescription-discount-card" target="_blank" rel="noopener noreferrer">SingleCare ↗</a>, '
            '<a href="https://www.wellrx.com/prescription-discount-card/" target="_blank" rel="noopener noreferrer">ScriptSave WellRx ↗</a> and '
            '<a href="https://perks.optum.com/discount-card" target="_blank" rel="noopener noreferrer">Optum Perks ↗</a> too.</p>'
        )
    elif ext and d.get("partner"):
        url = PARTNER_URL.get(d["partner"], "")
        link = (
            f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer" class="btn btn-sec">Continue to {esc(d["partner"])} →</a>'
            if url
            else ""
        )
        p.append(
            '<div class="coupon"><div class="coupon-t">Manufacturer direct program</div>'
            f'<p style="font-size:var(--t-sm);color:var(--text-2);margin-bottom:.6rem">{esc(d["partner"])} manages this medication directly — eligibility and checkout on their site.</p>'
            f"{link}</div>"
        )
    p.append(
        f'<div class="p-acts"><a href="{esc(dailymed_url(d))}" target="_blank" rel="noopener noreferrer" class="btn btn-pri">FDA label ↗</a>'
        f'<a href="{esc(goodrx_url(d))}" target="_blank" rel="noopener noreferrer" class="btn btn-sec">GoodRx ↗</a></div>'
    )
    p.append(
        '<p class="note-sm">More ways to save: <a href="/coupon-guide/">Coupon Guide</a> · '
        '<a href="/coupon-guide/#store-programs">Walmart $4 program</a> · <a href="/compare-platforms/">Compare Platforms</a> · '
        '<a href="/uninsured-guide/">Uninsured Guide</a></p>'
    )
    p.append(
        '<div class="disclaimer-box">Cash-pay only. Reference prices and coupon codes — verify with the pharmacy before use. '
        "Discount-card prices vary by pharmacy and location, so the price at your counter may differ. "
        "Do not combine with Medicare, Medicaid, or any government health program.</div>"
    )
    return "\n          ".join(p)


def jsonld(d) -> str:
    url = f"{SITE}/drugs/{d['slug']}/"
    graph = [
        {
            "@context": "https://schema.org",
            "@type": "Drug",
            "name": d["name"],
            "alternateName": d["generic"],
            "manufacturer": {
                "@type": "Organization",
                "name": _clean(d.get("company", "")),
            },
            "description": description(d),
            "url": url,
            "offers": {
                "@type": "Offer",
                "price": f"{d['price']:.2f}",
                "priceCurrency": "USD",
                "url": url,
                "description": "Medicare Part D negotiated price — not a cash-pay price"
                if d.get("priceBasis") == "medicare-negotiated"
                else "cash-pay reference price — verify before use",
            },
        },
        {
            "@context": "https://schema.org",
            "@type": "MedicalWebPage",
            "name": f"{_clean(d['name'])} — cash-pay price and FDA data",
            "url": url,
            "dateModified": max(d["verified"], TODAY),
            "about": {
                "@type": "Drug",
                "name": _clean(d["name"]),
                "alternateName": d["generic"],
            },
            "publisher": {"@type": "Organization", "name": "0penRX", "url": f"{SITE}/"},
        },
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": 1,
                    "name": "0penRX",
                    "item": f"{SITE}/",
                },
                {
                    "@type": "ListItem",
                    "position": 2,
                    "name": _clean(d["name"]),
                    "item": url,
                },
            ],
        },
    ]
    # Escape HTML-significant chars so catalog text can never break out of the
    # <script type="application/ld+json"> block (defense-in-depth XSS).
    body = json.dumps(graph, ensure_ascii=False, separators=(",", ":"))
    return body.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def page_title(d) -> str:
    # Match the query language people actually search ("<drug> cost without
    # insurance", "<drug> cash price") — but only where it is TRUE for the
    # drug's price class; Medicare-negotiated and insurance-gated prices must
    # never be titled as cash prices (docs/PRICING_MODEL.md).
    name = _clean(d["name"])
    if d.get("priceBasis") == "medicare-negotiated":
        return f"{name} Medicare-negotiated price — 0penRX"
    if d.get("eligibility") == "insured-only":
        return f"{name} copay card price (insurance required) — 0penRX"
    if d.get("eligibility") == "medicare-only":
        return f"{name} Medicare-only price — 0penRX"
    title = f"{name} cash price without insurance — {money(d['price'])} — 0penRX"
    # Bing flags titles >70 chars; long product names drop the query tail.
    if len(title) > 70:
        title = f"{name} cash price — {money(d['price'])} — 0penRX"
    return title


def related_html(d, catalog) -> str:
    # Static links between drug pages. A category lists all of its drugs, and every
    # list continues with at least 1 more from this drug's own place in the catalog, so every page
    # gets links from others (starting at the top each time left 21 pages with none).
    i = next((n for n, x in enumerate(catalog) if x["slug"] == d["slug"]), 0)
    ring = catalog[i + 1 :] + catalog[:i]
    sibs = [x for x in ring if x.get("category") == d.get("category")]
    sibs += [x for x in ring if x not in sibs][: max(1, 4 - len(sibs))]
    links = "".join(
        f'<li><a href="/drugs/{x["slug"]}/">{esc(x["name"])}</a> '
        f'<span class="rel-gen">{esc(x["generic"])}</span></li>'
        for x in sibs
    )
    return f"""<nav class="rel-links" aria-label="Related medications">
    <h2 class="label">Related medications</h2>
    <ul>{links}</ul>
    <p class="note-sm"><a class="inline-link" href="/">Browse all cash-pay prices</a> · <a class="inline-link" href="/{HUB}">Prices direct from drug makers</a> · <a class="inline-link" href="/compare-platforms/">Amazon vs Costco vs GoodRx vs Walmart</a> · <a class="inline-link" href="/uninsured-guide/">Uninsured guide</a></p>
  </nav>"""


def page_html(d, total: int, catalog=None) -> str:
    return shell(
        page_title(d),
        description(d),
        f"{SITE}/drugs/{d['slug']}/",
        jsonld(d),
        f"""<a class="drug-back" href="/">← All {total} medications</a>
<main id="main-content" class="drug-page-wrap">
  <article class="drug-page" id="drugpage" data-slug="{esc(d["slug"])}">
          {detail_static(d)}
  </article>
  {related_html(d, catalog or [])}
</main>""",
    )


# ── Hub: every catalog price that comes from a drug maker's own program or TrumpRx
HUB = "manufacturer-direct-prices/"


def hub_page(catalog) -> str:
    direct = [d for d in catalog if d["heroType"] == "ExternalLinkRouting"]
    direct = sorted(direct, key=lambda d: _clean(d["name"]).lower())
    url = f"{SITE}/{HUB}"
    title = f"Drug prices direct from manufacturers: {len(direct)} cash prices — 0penRX"
    desc = (
        f"Cash prices for {len(direct)} brand-name drugs bought direct from the maker or TrumpRx, "
        "without insurance. Each has its program, source, and date checked."
    )
    first, last = min(d["verified"] for d in direct), max(d["verified"] for d in direct)
    rows = "".join(
        f'<tr><th scope="row"><a class="inline-link" href="/drugs/{d["slug"]}/">{esc(_clean(d["name"]))}</a><br><span class="rel-gen">{esc(d["generic"])}</span></th>'
        f"<td><strong>{money(d['price'])}</strong></td><td>{esc(_clean(d['partner']))}</td>"
        f"<td>{esc(d.get('priceNote') or 'The program page states the quantity.')}</td>"
        f'<td><a class="inline-link" href="{esc(d["priceSource"])}" target="_blank" rel="noopener noreferrer">Source ↗</a><br><time datetime="{d["verified"]}">{long_date(d["verified"])}</time></td></tr>'
        for d in direct
    )
    graph = [
        {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "name": title,
            "url": url,
            "description": desc,
            "dateModified": TODAY,
            "publisher": {"@type": "Organization", "name": "0penRX", "url": f"{SITE}/"},
        },
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": 1,
                    "name": "0penRX",
                    "item": f"{SITE}/",
                },
                {
                    "@type": "ListItem",
                    "position": 2,
                    "name": "Manufacturer-direct prices",
                    "item": url,
                },
            ],
        },
    ]
    ld = json.dumps(graph, ensure_ascii=False, separators=(",", ":"))
    ld = ld.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return shell(
        title,
        desc,
        url,
        ld,
        f"""<a class="drug-back" href="/">← All {len(catalog)} medications</a>
<main id="main-content" class="hub-wrap">
  <h1 class="p-name">Drug prices direct from manufacturers</h1>
  <p>Some drug makers sell to people without insurance at a set cash price. This page lists {len(direct)} of those prices, from the makers' own programs and from TrumpRx, the federal direct-pay website. They were checked between {long_date(first)} and {long_date(last)}.</p>
  <p>A direct price isn't always the lowest one. If a generic exists, compare it with a <a class="inline-link" href="/coupon-guide/">discount card</a> before you fill. Most of these programs can't be combined with Medicare, Medicaid, or other insurance.</p>
  <div class="hub-scroll" role="region" aria-label="Manufacturer-direct prices" tabindex="0"><table class="hub-table"><thead><tr><th scope="col">Drug</th><th scope="col">Cash price</th><th scope="col">Program</th><th scope="col">What it covers</th><th scope="col">Source and date checked</th></tr></thead><tbody>{rows}</tbody></table></div>
  <h2 class="label">How the prices are checked</h2>
  <p>Each price is read from the source linked in its row, and the date is the day it was read. Prices change, and some offers end. Confirm the price with the program or pharmacy before you pay. 0penRX doesn't sell medicine and isn't affiliated with any of these companies.</p>
</main>""",
    )


def shell(title, desc, url, ld, body) -> str:
    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="0penRX">
<meta property="og:image" content="{SITE}/assets/og-image.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="{SITE}/assets/og-image.png">
<meta name="theme-color" content="#017a72">
<link rel="icon" type="image/svg+xml" href="/assets/favicon.svg">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="preconnect" href="https://openrx-api.onrender.com" crossorigin>
<link rel="preconnect" href="https://api.fda.gov" crossorigin>
<link rel="preload" href="/assets/fonts/instrument-serif-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/fonts/dm-sans-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/assets/styles.css">
<script type="application/ld+json">{ld}</script>
</head>
<body>
<a class="skip-link" href="#main-content">Skip to content</a>
<header class="hdr">
  <div class="hdr-in">
    <a href="/" class="logo" aria-label="0PENRX home">
      <svg width="27" height="27" viewBox="0 0 40 40" fill="none" aria-hidden="true">
        <circle cx="20" cy="20" r="17.4" stroke="var(--primary)" stroke-width="3.7" fill="none"/>
        <path d="M12.6 10.8 V27 M12.6 10.8 H18.7 a4.8 4.8 0 0 1 0 9.6 H12.6 M16.8 20.4 L24 29" stroke="var(--primary)" stroke-width="3.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
        <path d="M22 20.6 L30 29.4 M30 20.6 L22 29.4" stroke="var(--primary)" stroke-width="3.5" fill="none" stroke-linecap="round"/>
      </svg>
      <span class="logo-txt">0PENRX<span class="logo-tag">Zero middlemen. Open prices. Your Rx.</span></span>
    </a>
    <nav class="nav" aria-label="Sections">
      <a class="ntab" href="/">Browse</a>
      <a class="ntab" href="/data-sources/">Data Sources</a>
      <a class="ntab" href="/coupon-guide/">Coupon Guide</a>
      <a class="ntab" href="/compare-platforms/">Compare Platforms</a>
      <a class="ntab" href="/uninsured-guide/">Uninsured Guide</a>
    </nav>
    <div class="hdr-r">
      <form class="hdr-search" action="/" method="get" role="search">
        <svg class="hdr-search-ico" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>
        <input class="hdr-search-in" type="search" name="q" placeholder="Search any drug…" aria-label="Search medications">
      </form>
      <button class="icon-btn" data-theme-toggle aria-label="Toggle light/dark theme"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg></button>
    </div>
  </div>
</header>
{body}
<footer>
  <div class="foot">
    <div class="foot-top">
      <div class="foot-brand">
        <span class="foot-logo">0PENRX</span>
        <span class="foot-tag">Zero middlemen. Open prices. Your Rx.</span>
      </div>
      <nav class="foot-links" aria-label="Live data sources">
        <span class="foot-links-l">Live data</span>
        <a href="https://rxnav.nlm.nih.gov" target="_blank" rel="noopener noreferrer">NLM RxNorm</a>
        <a href="https://open.fda.gov" target="_blank" rel="noopener noreferrer">openFDA</a>
        <a href="https://data.medicaid.gov/datasets?keyword=nadac" target="_blank" rel="noopener noreferrer">CMS NADAC</a>
      </nav>
    </div>
    <div class="foot-legal">
      <p>0penRX is for information only — not medical, legal, insurance, pharmacy, or pricing advice — and is independent, not affiliated with, endorsed by, or sponsored by any manufacturer, PBM, pharmacy, insurer, trade group, coupon network, or government agency. Prices, coupons, and availability change; verify with the pharmacy, manufacturer, or program before use. Cash-pay prices only.</p>
    </div>
    <div class="foot-copy">&copy; 2026 <a href="https://qantm.ai" target="_blank" rel="noopener noreferrer">QANTM AI</a>. All rights reserved. · <a href="/privacy/">Privacy</a> · <a href="/compare-platforms/">Compare Platforms</a> · <a href="/uninsured-guide/">Uninsured Guide</a> · <a href="/data-sources/">Data Sources</a> · <a href="/coupon-guide/">Coupon Guide</a> · <a href="/{HUB}">Manufacturer-Direct Prices</a></div>
  </div>
</footer>
<script src="/assets/config.js"></script>
<script type="module" src="/assets/app.js"></script>
</body>
</html>
"""


# Standalone content pages (not per-drug). Each entry is
# (path, lastmod, priority). Hand-authored HTML lives in the repo; the sitemap
# is generated here so these stay listed. Keep in sync with the actual files.
CONTENT_PAGES = [
    ("coupon-guide/", TODAY, "0.9"),
    (HUB, TODAY, "0.9"),
    ("data-sources/", TODAY, "0.7"),
    ("compare-platforms/", "2026-07-07", "0.9"),
    ("uninsured-guide/", "2026-07-07", "0.9"),
    ("privacy/", TODAY, "0.5"),
]


def build(catalog):
    """Return {relative_path: contents} for every drug page + sitemap.xml."""
    files = {}
    for d in catalog:
        files[os.path.join("drugs", d["slug"], "index.html")] = page_html(
            d, len(catalog), catalog
        )
    files[os.path.join(HUB.rstrip("/"), "index.html")] = hub_page(catalog)
    # sitemap: homepage + every drug page + the standalone content pages.
    # Each entry is (loc, lastmod, priority).
    entries = (
        [(f"{SITE}/", TODAY, "1.0")]
        + [(f"{SITE}/drugs/{d['slug']}/", TODAY, "0.8") for d in catalog]
        + [(f"{SITE}/{path}", lastmod, prio) for path, lastmod, prio in CONTENT_PAGES]
    )
    urls = "\n".join(
        f"  <url>\n    <loc>{loc}</loc>\n    <lastmod>{lastmod}</lastmod>\n"
        f"    <changefreq>weekly</changefreq>\n    <priority>{prio}</priority>\n  </url>"
        for loc, lastmod, prio in entries
    )
    files["sitemap.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}\n</urlset>\n"
    )
    return files


def main():
    ap = argparse.ArgumentParser(description="Generate per-drug static pages + sitemap")
    ap.add_argument("--check", action="store_true", help="exit 1 if any file is stale")
    args = ap.parse_args()

    catalog = load_catalog(CATALOG_PATH)
    files = build(catalog)

    if args.check:
        stale = []
        for rel, content in files.items():
            path = os.path.join(_REPO_ROOT, rel)
            if (
                not os.path.exists(path)
                or open(path, encoding="utf-8").read() != content
            ):
                stale.append(rel)
        # also flag orphan drug pages (slug removed from catalog)
        valid = {os.path.join("drugs", d["slug"], "index.html") for d in catalog}
        if os.path.isdir(DRUGS_DIR):
            for slug in os.listdir(DRUGS_DIR):
                rel = os.path.join("drugs", slug, "index.html")
                if os.path.exists(os.path.join(_REPO_ROOT, rel)) and rel not in valid:
                    stale.append(f"{rel} (orphan)")
        if stale:
            print("Stale per-drug pages — run: python data/build_drug_pages.py")
            for s in stale[:10]:
                print(f"  {s}")
            sys.exit(1)
        print(f"All {len(catalog)} drug pages + sitemap in sync.")
        return

    for rel, content in files.items():
        path = os.path.join(_REPO_ROOT, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
    print(f"Wrote {len(catalog)} drug pages + sitemap.xml.")


if __name__ == "__main__":
    main()
