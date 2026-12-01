# Promo Radar

Promo Radar is an independent index of offer information found on official US brand pages. It does not claim endorsement by the brands listed. Confirm eligibility and current terms at the linked source.

The starting brand is DoorDash, chosen from the user's supplied keyword list. The initial provider set is DoorDash, Uber Eats, Subway, Domino's, The Home Depot, Target, Walgreens, and Amazon. Search-volume figures supplied by the user are planning inputs only; they are not displayed as verified offer data.

## Data and updates

`.ilang/site.ilang` is the single source of truth for providers and official source URLs. `scraper.py` reads explicit Schema.org Offer records from configured official pages only. A page without a configured official source, a page without explicit offer data, or a failed request yields no published offer. It does not invent codes, prices, currencies, or expiry dates. The scraper does not log in, bypass bot checks, or fetch third-party coupon sites.

`build.py` renders the static site to `site/`. The GitHub Actions workflow attempts a refresh every six hours and can also be run manually. GitHub may delay scheduled workflows and automatically disable schedules for inactive public repositories, so this is an update attempt rather than an uptime guarantee.

Affiliate URLs are not configured. Pages link to official brand sources until a real approved affiliate URL is added. No commission is claimed.

## Local build

```powershell
python scraper.py
python build.py
python -m unittest discover -s tests
```

Cloudflare Pages build command: `python build.py`  
Build output directory: `site`

## Project configuration

Site rules use the I-Lang protocol, described at [ilang.ai](https://ilang.ai), in `.ilang/site.ilang`.

## Production releases

Read `canonical-map.json` before every deployment. Keep each mapped source
out of the page generator and sitemap. Use the configured Worker entry to
return a permanent 301 directly to its destination, dropping any query string.
The recovered article HTML is retained in `preserved-guides/`. Verify the
three redirects, target responses, sitemap and live asset inventory before
and after routing traffic. Use the live Worker and asset inventory as the
release baseline when a checkout is behind production.

Run `./publish.ps1` from a clean checkout of `origin/main` with Wrangler
authenticated to Cloudflare. It runs the same mandatory checks as
`python build.py` before uploading the candidate Worker version. Use
`./publish.ps1 -Mode deploy` for a direct release with the same checks.
The build fails if the sitemap has fewer than 23 distinct page URLs,
any sitemap URL has no generated HTML, or any canonical-map destination
has no generated and indexed page. Inspect the uploaded preview before
routing a candidate into production.
