# FPGACenter GSC SEO Drop Diagnosis — 2026-08-31

## Executive finding

The loss is a ranking re-evaluation, not a technical deindexing event.

- The cliff begins on 2026-07-20, immediately after the widely observed but
  unconfirmed Google ranking volatility on July 18–19.
- The five highest-impression URLs inspected through the Google URL Inspection
  API all pass: submitted and indexed, crawling allowed, fetch successful, and
  Google canonical equal to the declared canonical.
- The affected surface is site-wide, led by product pages. It is not isolated
  to one query, device, country, template, or broken redirect.
- The site was still in discovery/testing: the 28 days before the cliff yielded
  only 38 clicks. The large percentage loss should not be mistaken for the loss
  of an established traffic base.

## Measured impact

Comparison windows:

- Before: 2026-06-22 through 2026-07-19
- After: 2026-07-20 through 2026-08-16

| Metric | Before | After | Change |
| --- | ---: | ---: | ---: |
| Clicks | 38 | 4 | -89.5% |
| Impressions | 8,778 | 560 | -93.6% |
| URLs receiving impressions | 3,719 | 189 | -94.9% |
| Product impressions | 6,608 | 186 | -97.2% |
| Manufacturer impressions | 1,470 | 134 | -90.9% |
| Blog impressions | 155 | 46 | -70.3% |
| Category impressions | 95 | 51 | -46.3% |

The latest finalized 28-day slice (2026-08-01 through 2026-08-28) shows a small
rebound to 861 impressions and 5 clicks, but not a recovery.

## What is ruled out

- No site-wide `noindex`.
- No robots.txt block affecting Googlebot.
- No Googlebot/user response mismatch in sampled requests.
- No canonical-to-home or cross-domain canonical error.
- No sitemap parse errors or warnings.
- No global 404/5xx condition.
- Encoded slash product numbers work through the public proxy.
- Host and protocol normalization work.
- Alias redirects resolve in one permanent hop in sampled cases.

The Search Console sitemap record was downloaded by Google on 2026-08-30 and
reports zero warnings and zero errors.

## Primary cause and risk

The catalogue contains 719,342 products. The current production quality policy
uses a threshold of 48 and exposes 544,422 product URLs as indexable. Page-level
data quality is too weak for that scale:

- only 383 products have a datasheet;
- descriptions are overwhelmingly generated from one template;
- representative package images are not unique product evidence;
- many records have incomplete specifications;
- the domain is young in Search Console (first impressions in May 2026);
- the pre-drop visibility was spread over thousands of low-volume, unrelated
  part-number URLs rather than a stable topical demand base.

Current score distribution:

| Minimum quality score | Eligible products |
| ---: | ---: |
| 48 | 544,422 |
| 55 | 470,573 |
| 60 | 375,681 |
| 65 | 264,147 |
| 70 | 131,297 |
| 75 | 40,169 |
| 80 | 18 |

The existing policy therefore labels 75.7% of the entire catalogue indexable,
even though the strongest useful cohort is much smaller. Google largely ignored
the submitted surface and then removed most of its provisional visibility.

## Recovery plan

### Phase 1 — freeze and measure (now)

1. Keep URL, canonical, redirect, and sitemap routing stable.
2. Do not bulk-touch `updatedAt` or sitemap `lastmod`.
3. Continue only the focused FPGA/CPLD editorial schedule.
4. Run the GSC export weekly and compare route groups.
5. Preserve all current manufacturer and product redirects for at least a year.

### Phase 2 — controlled index-quality experiment

Do not flip 500,000 URLs in one unobserved operation. Use a measured cohort:

1. Select score >=75 products (40,169 URLs) as the priority cohort.
2. Preserve any lower-scoring product that earned a click or meaningful
   impressions in GSC, until manually reviewed.
3. First remove weak products from discovery/internal prominence and publish a
   priority product sitemap for the cohort.
4. Measure Googlebot crawl allocation and cohort impressions for 14 days.
5. Only then apply `noindex,follow` to the clearly weak remainder in batches.

The threshold change must be previewed with the existing dry-run and blast-radius
guard. It must not be applied directly from this report.

### Phase 3 — make the retained pages defensible

For retained products, prioritize data that is verifiable and differs by part:

- manufacturer datasheet/source URL;
- real product or lot photograph where available;
- ordering-code decode;
- lifecycle evidence and checked date;
- package, temperature, and speed-grade distinctions;
- valid substitutes plus non-substitution warnings;
- stock provenance and last-verified timestamp;
- inspection evidence and traceability;
- links from the relevant family guide and manufacturer hub.

Do not generate longer paraphrases of the same catalogue template. That increases
word count without increasing information value.

### Phase 4 — topical recovery

Concentrate new authority on the domain's defensible subject:

- Xilinx/AMD FPGA families;
- Altera FPGA families;
- Lattice FPGA/CPLD families;
- Microchip/Microsemi programmable logic;
- speed/package/temperature ordering codes;
- obsolescence, counterfeit detection, inspection, and sourcing.

Each guide should link to a curated family hub and a small set of qualified
products. Generic analogue and commodity-IC expansion should not lead the
recovery period.

## Success criteria

Evaluate recovery on 28-day rolling windows, not daily noise:

- indexed/inspected priority URLs remain PASS;
- Googlebot recrawls retained product pages more frequently;
- impressions per submitted product increase;
- non-brand FPGA/CPLD queries grow;
- manufacturer and family hubs gain impressions independently of `site:` tests;
- clicks and RFQs grow without re-expanding the indexable URL count.

## Local evidence files

Generated outputs are intentionally stored under the Git-ignored `output/gsc/`
directory. OAuth tokens must remain there and must never be committed.

- `daily.csv`
- `pages.csv`
- `queries.csv`
- `page_query.csv`
- `country_device.csv`
- `periods/*.csv`
- `url-inspection-top20.json` (when a complete inspection run is available)

