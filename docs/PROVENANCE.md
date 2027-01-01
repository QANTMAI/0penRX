# 0penRX — Data provenance

0penRX is a **cash-pay** prescription price-transparency tool. This document records where each class of data comes from and its verification status, so every figure on the site is auditable. Guiding rule: **no fabricated values.** Where a value can't be verified to a credible source, the UI says so ("None available at this time") rather than inventing one.

## 1. Live data (fetched at runtime, authoritative)

These are pulled live in the browser from public government/FDA APIs on every drug detail view — not stored, never stale:

| Field | Source | Endpoint |
|---|---|---|
| Drug identity / RxCUI | NLM RxNorm | `rxnav.nlm.nih.gov/REST` |
| Search autocomplete | NLM RxTerms | `clinicaltables.nlm.nih.gov/api/rxterms` |
| NDC / labeler / dosage form / ingredients | openFDA Drug NDC | `api.fda.gov/drug/ndc.json` |
| Label interactions | openFDA Label | `api.fda.gov/drug/label.json` |
| Shortages | openFDA | `api.fda.gov/drug/shortages.json` |
| Recalls | openFDA Enforcement | `api.fda.gov/drug/enforcement.json` |
| Adverse-event reports | openFDA FAERS | `api.fda.gov/drug/event.json` |
| Generic acquisition cost (NADAC) | CMS Medicaid NADAC | `data.medicaid.gov` datastore |

All are HTTPS, CORS-open, and require no key. NADAC is the authoritative per-unit acquisition cost; it is the basis for the "fair price" reference.

## 2. Coupon / pharmacy-card data (curated — cash-pay only)

**Only one pharmacy card is presented as a cash-pay coupon: the universal GoodRx-network discount card.** Research (primary sources below) established that the manufacturer programs we previously listed are **not** usable by cash-paying / uninsured patients, so they are routed to their official program page instead of shown as a copyable cash coupon.

| BIN | Program | Cash-pay usable? | Disposition | Source |
|---|---|---|---|---|
| **015995** | GoodRx universal discount network (PCN GDC · Group MAHA · Member RXFINDER) | ✅ Yes — universal published codes, no insurance needed | Shown as the cash coupon card | goodrx.com discount-card / coupon pages |
| **600426** | AbbVie "At Your Service" (Alphagan P, Combigan) | ❌ No | Routed → savewithays.com | savewithays.com T&C #3: *"This offer is not valid for cash-paying patients"* (also excludes Medicare/Medicaid) |
| **601341** | Humira Complete Savings Card | ❌ No (commercial insurance only) | Routed → myAbbVie Assist (the uninsured patient-assistance program) | humira.com/humira-complete/cost-and-copay: *"Available to patients with commercial insurance…"*; abbvie.com patient-assistance for the uninsured route |
| **610020** | EMD Serono fertility (Gonal-F, Cetrotide, Ovidrel) | Self-pay program, but per-patient enrollment (no universal copyable card) | Routed → fertilityinstantsavings.com | EMD Serono "Fertility Instant Savings" — for out-of-pocket/self-pay patients |

Single source of truth: `assets/app.js` `BIN_INFO` and `data/build_coupons.py` `BIN_MAP` — kept in lockstep and enforced in CI by `data/tests/test_cross_language_consistency.py`, which fails the build if the two drift or if a real code ever appears where the authoritative side has none.

Routing URLs (`PARTNER_URL` in both files) were each verified to resolve (HTTP 200 / loaded in a real browser).

## 3. Curated brand / reference prices

The 90-drug catalog (`assets/catalog.js`) carries **reference** cash-pay prices and WAC list prices. These are hand-curated snapshots, labeled throughout the UI as *"reference — verify before use,"* not a live retail quote. WAC list is the manufacturer wholesale price (savings-% baseline only, not a consumer price).

### If a price cannot be verified, it does not ship (owner ruling, 2026-07-16)

"Reference" is not a licence to publish a number nobody can source. A price must
correspond to a route a patient can actually take — a published programme price, a
discount-card price, or a documented cash price. If it matches none of them, the entry
is **corrected or removed**, not softened with a caveat.

Applied on 2026-07-16 after an audit found the card's *"manufacturer program · reference"*
label attached to prices no programme charges:

| Drug | Was | Ruling |
|---|---|---|
| `synthroid` | $18.75 | **Corrected → $29.50.** The Synthroid Delivers Program publishes $29.50/30 tablets ($54/60, $75/90) and takes no insurance. $18.75 appears nowhere in it. |
| `rydapt` | $2,908.64 | **Removed.** No cash-pay price exists: the Novartis co-pay programme is $25 and commercial-insurance only; NPAF supplies it free to income-qualified uninsured patients; real uninsured cash is roughly list (~$13,108/56 capsules). $2,908.64 was none of those and could not be sourced. |
| `tabrecta` | $2,649.92 | **Removed.** Same programme, same reasoning. |

### Gap closed — every price is now sourced (2026-07-17)

The catalog previously had **no per-entry price source**, so no price was verifiable from
the repo alone. That gap is closed: every one of the 84 entries now carries a **`priceSource`**
(schema in `docs/SCHEMA.md`), and `catalog-validator.js` **errors** on a missing one — no price
ships untraceable.

The full `ExternalLinkRouting` sweep (all 47, verified against primary manufacturer sources)
found the "odd cents look computed" hypothesis was mostly **wrong** — most odd-cent figures are
real published prices ($156.63 AstraZeneca Direct, $93.30 Sanofi "Cash Paying Benefit", $743 BMS
self-pay, $1,073.10 TrumpRx). Outcome:

- **Corrected (7):** janumet/janumet-xr/januvia $336.06/$285.74 → **$84.57** (Merck Cash-Pay
  Gateway); anoro/incruse/arnuity → GSK "Direct to You" prices; wegovy $199 → **$349** (ongoing,
  not the intro).
- **Relabelled (9):** the price was right but attributed to a free PAP or an insured-only copay
  card — AZ ×4 → AstraZeneca Direct, Merck ×3 → Merck Cash-Pay Gateway, humira-pen + mayzent →
  TrumpRx.
- **Removed (6):** invokamet/invokamet-xr/invokana (J&J withMe insured-only), jentadueto/
  jentadueto-xr (BI insured-only), humira-syringe (TrumpRx pen-only). No published cash price
  exists for an uninsured patient.

The 43 BIN-routed (`GenericCashCoupon`) entries carry `priceSource: goodrx-network` — their
price *is* a GoodRx-network reference by construction.

**Time-sensitive:** the Novo/Lilly intro prices (Ozempic/Wegovy $199) expire **2026-12-31**;
several others are dated. Prices were verified 2026-07-17 and warrant a re-audit before then.

Each catalog entry carries integrity metadata, validated at page load by `assets/catalog-validator.js`:

| Field | Values | Meaning |
|---|---|---|
| `status` | `active` · `limited` · `archived` | `limited` = program closing / shortage / restricted access; `archived` = effectively off-market. Rendered as a badge in the detail card. |
| `eligibility` | `cash-pay` · `insured-only` · `medicare-only` · `mixed` · `income-qualified` | Anything other than `cash-pay` shows a warning that the listed price is **not** redeemable by an uninsured cash payer. |
| `priceNote` | string · null | Dose-tier or expiry caveat (e.g. *"starting dose; up to $449/mo"*, *"introductory price — verify availability"*). |
| `verified` | `YYYY-MM-DD` | Date the entry was last manually audited. The 12-hour sentinel and the validator flag any entry older than 90 days. |

The validator fails loud (console errors) on: missing required fields, `price > retail`, a `savings` value that disagrees with `round((retail−price)/retail×100)` by more than 2 points, an unknown `status`/`eligibility`, or a stale `verified` date.

**Re-verification: 2026-09-21** — every entry older than 90 days (74 of 85) was re-checked against a primary source, matching both the price and the list price to the cent for the configuration the catalog shows. GoodRx-network prices were checked on TrumpRx.gov, which names GoodRx as its pricing source for Pfizer and Amgen (GoodRx itself serves a CAPTCHA to automated clients, which was not bypassed); the rest on the manufacturer's own program page or PDF; status claims against FDA's drug shortage list, NDC Directory and Drugs@FDA. Corrections: Otezla ($5,133.82 → $3,353.93), Lovenox ($20.88 → $25.36), Zepbound KwikPen list price ($1,086.37 → $499, per Lilly's WAC disclosure and TrumpRx), Xarelto ($197 is a J&J Direct cash price, not Medicare-only), Wegovy pill pricing, Zepbound refill terms, Trulicity/Nicotrol/Viracept status, and Januvia/Janumet/Farxiga generic availability.

**Re-verification: 2026-10-19** — all 11 entries last verified in July 2026 were re-checked against a primary source. Unchanged: Humira Pen ($950 / $6,922.62 on TrumpRx; AbbVie's own program-update page confirms myAbbVie Assist stopped accepting new Humira patients on July 1, 2026) and Ozempic ($199 × 2 fills through Dec 31, 2026, then $349, and $499 for 2 mg, on NovoCare and TrumpRx). Corrections from manufacturer/TrumpRx sources: Alphagan P ($49.30 generic discount-card price → $45 brand TrumpRx cash price for 0.1%, list $194.44) and Combigan ($23.88 → $10 brand TrumpRx cash price, list $204.13) — AbbVie's TrumpRx terms make both prices cash-only, so the old notes calling them insured-only copay cards were wrong; Eliquis ($346 → $345 on BMS Patient Connect's Direct-to-Patient program; BMS cut the list price from $606 to $346 in January 2026, so the old 43% savings no longer held). GoodRx-network entries were checked on GoodRx.com itself (prices dated 10/19/26), loaded in an ordinary browser session that was not challenged — no CAPTCHA was solved or bypassed. Convention: `price`/`retail` are GoodRx's national headline pair — "as low as $X … average retail price of $Y for the most common version" — after confirming that GoodRx's default configuration is the version the `priceNote` names; where a page has no headline (montelukast) the per-dosage table row for that version is used. Companion (subscription) prices and ZIP-specific pharmacy prices are not used. GoodRx corrections: warfarin retail $15.36 → $15.69; metformin $6.99 / $22.84 → $7.32 / $26.05; montelukast retail $96.15 → $95.30; fluticasone/salmeterol $54.54 / $304.97 → $55.95 / $347.24; Jardiance retail $478.38 → $472.02 (and the 25 mg strength is also $249, not higher); Xyosted retail reference $782.99 → $854.00 (its $199 XYOSTED4YOU price is confirmed on xyosted.com, program terms now issued by Halozyme). Farxiga's note now cites generic dapagliflozin at $19.52 for 30 × 10 mg on GoodRx (was "$21–$80"); the $35 AstraZeneca Direct price was re-confirmed. Trulicity: openFDA's shortage endpoint returns no dulaglutide records (control query for liraglutide returns current shortages), so it is still not in shortage.

**Re-verification: 2026-12-29** — 77 of 85 entries re-checked. Price and list price were matched to the cent, for the exact form/strength/quantity the catalog shows, against the per-variant data TrumpRx.gov embeds in each drug page (its "Original price" is stated to be WAC), or, where TrumpRx differs (GSK adds its $25 shipping; Synthroid Delivers), against the maker's own page. FDA shortage and discontinuation status was checked for every entry via openFDA. Corrections: **Janumet / Janumet XR** list price $660 → $330 (TrumpRx WAC; CMS NADAC of about $5.28/tablet × 60 agrees), so savings 87% → 74%; **Insulin Lispro** list price $298 → $25 — the old figure was Humalog's WAC, a different product; Lilly's own list price for the vial is $25, so savings 92% → 0%; **Lovenox** → `limited` (Sanofi's FDA notice of 2026-10-20 ends US manufacture of all presentations); **Lopid** → `limited` (Pfizer's FDA notice of 2026-02-10 covers the 60-tablet bottle, and Lopid is absent from the NDC Directory and DailyMed). Notes updated: Farxiga/Xigduo XR (AZ&Me support ends 2026-12-31, no extensions — azandmeapp.com), Humira (no renewals — abbvie.com), Foundayo (2.5/5.5 mg reduced prices end 2027-03-31 — Lilly terms), Ozempic/Wegovy (list price $675 from 2027-01-01 — Novo Nordisk release), Xarelto (leaves Medicare negotiation 2027-01-01) and Eliquis ($237.25 Medicare price for 2027), both from CMS's 2026-12-21 price file, plus Synthroid, Xeljanz and Cleocin. **Not stamped:** Lovenox ($25.36 confirmed in Sanofi's PDF, but its $74.42 comparison price has no source and NADAC, about $27 per 10-pack, suggests it is too high) and the seven entries verified 2026-10-19 whose GoodRx/manufacturer prices were not re-read.

**Re-verification: 2027-01-01** — Ozempic and Wegovy pens (issue #206). List price **$1,027.51 / $1,349.02 → $675** for both: Novo Nordisk's 2026-02-24 release sets WAC at $675 for all doses effective 2027-01-01, so savings 66% / 74% → 48%. Self-pay price unchanged at $349: the same release says the cut has no impact on direct-to-patient prices, and NovoCare and wegovy.com still list $349 as the ongoing price. The $199 two-fill introductory price required a prescription received by 2026-12-31 (NovoCare pharmacy terms), so it is no longer quoted. On 2027-01-01 TrumpRx still showed the old list prices and the expired offer, and NovoCare still said pricing is "to be updated after December 31, 2026", so `priceReviewBy` is set to 2027-01-15 for a second check.

Why many Pfizer entries show exactly 50% (or 60/80/85%) savings: Pfizer's GoodRx prices are set as a fixed percentage off list price (Pfizer: 33% to more than 93% off, commonly 50%). TrumpRx.gov shows the same list price as "Original Price", so these round ratios are real, not derived.

**Last full audit: 2026-06-17** — a 5-agent web-research pass over all 86 drugs corrected 42 entries (discontinuations, INN suffixes, program-name fixes, dose-tier price notes, eligibility flags). See git history for the itemized changelog.

**Verification spot-checks** (as of the 2026-06-17 audit — read live from GoodRx in a real browser; matched the then-current catalog exactly):

- Premarin Vaginal Cream — **$236.65** ✓
- Wegovy (semaglutide tablet) — **$149** ✓
- Xeljanz — **$1,518** ✓

GoodRx product pages were also confirmed to resolve for every catalog slug (including dosage-form variants and redirects, e.g. `alphagan` → `alphagan-p`).

**Seed provenance** — the catalog was originally seeded in mid-2026 from the
federal MFN drug-price portal, which has since gone offline. No price relies on
that seed today: the 2026-06-17 five-agent audit re-verified every entry against
current manufacturer program pages and GoodRx-network prices, and later
additions carry their own per-entry sources (see PR history).

**2026-07-06 addendum** — six drugs added with fetched-source verification (Jardiance, metformin, fluticasone/salmeterol, montelukast, Eliquis, warfarin — see PR #96 for per-drug sources), bringing the catalog to 92; Ozempic and Humira entries re-verified against manufacturer notices (PR #88). The Wegovy spot-check above reflects the June catalog; the current entry is Wegovy® Pen at $199 (NovoCare new-patient price through Dec 31, 2026).

## 4. AWP benchmark — compendia landscape (reference context)

0penRX does **not** redistribute licensed Average Wholesale Price (AWP) data — AWP is a proprietary, manufacturer-reported benchmark, not a public feed. We document the landscape here so the term is used accurately anywhere it appears on the site.

As of 2025–2026 there are four recognized U.S. drug-pricing compendia. **Three publish AWP; one (FDB) does not:**

| Compendia | Owner | Publishes AWP? |
|---|---|---|
| **Medi-Span (Price Rx)** | Wolters Kluwer | ✅ Yes — dominant for PBMs/payers |
| **Micromedex RED BOOK** | Merative (Francisco Partners) | ✅ Yes — dominant for PBMs/payers |
| **Gold Standard Drug Database** | Elsevier | ✅ Yes — less used in payer contracts |
| **FDB MedKnowledge** | Hearst Health | ❌ No — WAC & clinical data only |

**First DataBank permanently ceased publishing AWP on September 26, 2011**, following the *New England Carpenters Health Benefit Fund v. First DataBank, Inc. & McKesson Corp.* settlement (the suit alleged FDB/McKesson inflated the WAC→AWP markup from 1.20× to 1.25× on 400+ branded drugs; FDB settled for $2.7M, McKesson for $350M). Any source describing FDB as a current AWP publisher — including a 2025 *JMCP* primer that still lists it — predates or overlooks this exit; rely on the settlement record and the HHS OIG 2011 report instead. AWP, where published, is a **manufacturer-reported** figure, not an average of actual wholesale transactions.

Sources:
- HHS OIG (2011), *Replacing Average Wholesale Price in Medicaid* — https://oig.hhs.gov/reports/all/2011/replacing-average-wholesale-price-medicaid-drug-payment-policy/
- Mesoblast/Ryoncil compendia listing, GlobeNewswire (Mar 13, 2025) — names all four current major compendia
- Wolters Kluwer Medi-Span · Merative RED BOOK · Elsevier Gold Standard product pages (2024–2025)

## 5. IRA Medicare-negotiated prices (Maximum Fair Price)

The Inflation Reduction Act of 2022 (P.L. 117-169) created the Medicare Drug Price Negotiation Program. CMS negotiates a **Maximum Fair Price (MFP)** directly with manufacturers for high-spend Medicare drugs. This is a **new category of government-published price**, distinct from AWP/WAC/ASP: it is a federally negotiated ceiling, not a market-reported or manufacturer-set benchmark.

Statutory publication duties (**42 U.S.C. § 1320f-4**):
- **§ 1320f-4(a)(1)** — publish the MFP by Nov 30, two years before the price-applicability year. *(For IPAY 2026: CMS published Aug 15, 2024, ahead of the Nov 30, 2024 deadline.)*
- **§ 1320f-4(a)(2)** — publish an explanation for each MFP by **March 1** of the prior year. *(For IPAY 2026: the March 1, 2025 deadline — CMS met it.)*

**First 10 negotiated drugs — MFP effective January 1, 2026** (per 30-day equivalent):

| Drug | Generic | MFP (2026) | In 0penRX catalog |
|---|---|---|---|
| Eliquis | apixaban | $231 | — |
| Jardiance | empagliflozin | $197 | — |
| **Xarelto** | rivaroxaban | $197 | ✅ (flagged `mixed` / Medicare price) |
| **Januvia** | sitagliptin | $113 | ✅ |
| **Farxiga** | dapagliflozin | $178 | ✅ (flagged `limited`) |
| Entresto | sacubitril/valsartan | $295 | — |
| **Enbrel** | etanercept | $2,355 | ✅ |
| Imbruvica | ibrutinib | $9,319 | — |
| Stelara | ustekinumab | $4,695 | — |
| Fiasp/NovoLog | insulin aspart | $119 | — |

The MFP is a **Medicare Part D price only** — it is not a cash-pay or commercial price, and 0penRX labels any catalog entry whose listed figure derives from an IRA-negotiated price accordingly (see Xarelto's `eligibility: mixed` note). The authoritative dataset is published by CMS at:
`https://www.cms.gov/initiatives/medicare-prescription-drug-affordability/overview/medicare-drug-price-negotiation-program/selected-drugs-negotiated-prices`

Legal status (June 2026): all manufacturer challenges have failed; the Supreme Court declined certiorari on May 18, 2026. Round 2 (15 drugs, incl. Ozempic/Wegovy) was announced Nov 25, 2025, effective Jan 1, 2027.

Sources:
- 42 U.S.C. § 1320f-4 — https://www.law.cornell.edu/uscode/text/42/1320f-4
- CMS Fact Sheet, IPAY 2026 Negotiated Prices — https://www.cms.gov/newsroom/fact-sheets/medicare-drug-price-negotiation-program-negotiated-prices-initial-price-applicability-year-2026
- KFF FAQ on the IRA Drug Price Negotiation Program — https://www.kff.org/medicare/faqs-about-the-inflation-reduction-acts-medicare-drug-price-negotiation-program/

> **Note:** The March 1, 2025 deadline is sometimes attributed to a Commonwealth Fund (2023) article. The underlying fact is correct, but cite the **statute (§ 1320f-4(a)(2)) and CMS fact sheets** directly — the specific Commonwealth Fund article could not be independently verified.

## 6. Known limitation (honest)

There is **no free, legal, real-time retail-price API** (GoodRx requires a partner key; Mark Cuban Cost Plus has no public API). Until a licensed live-price feed is wired in, retail prices remain curated reference snapshots and the live, authoritative figures are the NADAC acquisition cost and the FDA identity/safety data in §1. No price is fabricated to fill that gap.
