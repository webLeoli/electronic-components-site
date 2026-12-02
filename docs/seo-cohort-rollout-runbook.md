# SEO Cohort Rollout Runbook

This is the production procedure for reducing catalogue crawl dilution without
blindly noindexing the FPGA core. Every writer defaults to dry-run and every
state-changing run creates a local rollback snapshot.

## Fixed policy for the first experiment

- Core (`Product.isProgrammableLogic=true`): quality score >=48.
- Non-core: quality score >=75.
- GSC protection: clicks >0 or impressions >=5.
- Manual `indexOverride` wins in either direction.
- Consolidated duplicates always lose and continue to 301.

Measured on 2026-08-31:

- current product sitemap/indexable set: 544,422;
- proposed cohort: 104,380;
- core retained: 68,456;
- non-core retained: 35,924;
- GSC-protected retained: 444;
- proposed removals from discovery: 440,056;
- proposed restorations: 14.

## 0. Preflight

```bash
python scripts/gsc-export.py \
  --client /secure/path/gsc-oauth-client.json \
  --site sc-domain:fpgacenter.com --days 480
python scripts/build-gsc-product-evidence.py
node scripts/apply-seo-index-cohorts.mjs
```

The last command must say `mode: dry-run`. Stop if the proposed cohort differs
materially from the measured 104K baseline without an explained data change.

## 1. Deploy storage only

Back up PostgreSQL, then apply:

```bash
npx prisma migrate deploy
npx prisma generate
```

The migration copies current `indexable` into `sitemapEligible`, so deploying
the schema alone does not change public robots or sitemap membership.

## 2. Import evidence and start the matched pilot

```bash
node scripts/apply-seo-index-cohorts.mjs --apply-evidence
node scripts/seo-sitemap-pilot.mjs
node scripts/seo-sitemap-pilot.mjs \
  --plan=output/gsc/pilots/sitemap-pilot-....json --apply
```

The first pilot contains 5,000 treatment and 5,000 matched controls from the
weakest non-core score band. Treatment pages leave the sitemap only. Meta robots,
content, URLs, canonical tags and internal links remain unchanged. The other
714K products preserve legacy behaviour because `sitemapEligible=NULL` falls
back to `indexable`.

Deploy the application build, clear Next data caches, then verify:

```bash
curl -fsS https://fpgacenter.com/sitemap.xml
curl -fsS https://fpgacenter.com/sitemap/products-1.xml
```

Expected first-pilot product count: current count minus exactly 5,000. A larger
change means stop and rollback.

Resubmit the existing sitemap index in Search Console. Do not submit each child
sitemap separately and do not request indexing for thousands of products.

## 3. Twenty-eight-day measurement gate

Leave meta robots unchanged for 28 complete finalized GSC days. Generate reports
on finalized day 7, 14 and 28:

```bash
python scripts/gsc-pilot-report.py \
  --plan=output/gsc/pilots/sitemap-pilot-....json
```

Proceed only if all are true:

- priority URLs remain URL Inspection `PASS`;
- core FPGA impressions do not decline more than 20%;
- impressions per 1,000 submitted product URLs improve;
- no sitemap parse/fetch errors;
- Googlebot 5xx rate remains normal;
- RFQ volume has not materially declined.

Rollback sitemap discovery immediately if core impressions fall >20% for seven
finalized days and there is no external ranking event:

```bash
node scripts/seo-sitemap-pilot.mjs \
  --plan=output/gsc/pilots/sitemap-pilot-....json --rollback
```

## 4. Scale sitemap cohorts only after the pilot

If treatment and control show no material organic loss, and priority-page crawl
allocation improves, repeat at 20K and then 50K. Never jump from 5K to 440K.

## 5. Apply meta noindex only after two successful sitemap cohorts

```bash
node scripts/apply-seo-index-cohorts.mjs --apply-index
```

This changes `Product.indexable`; product pages outside the cohort emit
`noindex,follow`. They remain available to users and are not deleted.

Do not change URLs, redirects, canonical rules, titles, and indexing criteria in
the same 14-day window. One controlled variable at a time is required to know
whether the intervention worked.

## 6. Weekly maintenance

1. Refresh the GSC export.
2. Rebuild `product-evidence.json`.
3. Run the cohort command in dry-run.
4. Review newly protected and newly excluded counts.
5. Apply evidence/sitemap first; apply index changes only on the agreed cadence.

Legacy global-threshold writers are blocked while
`seo_cohort_policy_active=true`, because they would erase FPGA/GSC protection.
