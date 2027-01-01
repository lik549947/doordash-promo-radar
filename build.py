Warning: truncated output (original token count: 10455)
Total output lines: 678

# ILANG: build reads .ilang/site.ilang and data/offers.json to render a static, source-linked website.
# BOUNDARY: only real source data is rendered; absent price/expiry values remain absent.
"""Build Promo Radar's static pages with the Python standard library."""

from __future__ import annotations

from agent_resources import publish_agent_resources
from homepage import HOME_BRANDS, brand_guide, guide_list, homepage, read_brand_guides

import html
import json
import re
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).parent
CONFIG = ROOT / ".ilang" / "site.ilang"
DATA = ROOT / "data" / "offers.json"
GUIDES = ROOT / "data" / "doordash_guides.json"
GUIDE_ART = ROOT / "guide_art"
OUT = ROOT / "site"
MIN_INDEXABLE_PAGES = 23


def config():
    text = CONFIG.read_text(encoding="utf-8")
    brand = re.search(r"brand:\s*([^,]+)", text)
    base = re.search(r"base_url:\s*([^}\s]+)", text)
    in_module, providers = False, []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("::MODULE{PROVIDERS"):
            in_module = True
            continue
        if in_module and line.startswith("::MODULE{"):
            break
        if in_module and line and not line.startswith("::"):
            parts = [part.strip() for part in line.split("|", 3)]
            if len(parts) == 4:
                providers.append(dict(zip(("slug", "name", "url", "source_url"), parts)))
    return (brand.group(1).strip() if brand else "Promo Radar", base.group(1) if base else ""), providers


def esc(value):
    return html.escape(str(value), quote=True)


def safe_slug(value):
    return re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-") or "offer"


def page(title, description, canonical, body, jsonld=None, noindex=False, *, meta_description=None):
    schema = ""
    if jsonld:
        schema = '<script type="application/ld+json">' + json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/") + "</script>"
    robots = '<meta name="robots" content="noindex,follow">' if noindex else '<meta name="robots" content="index,follow">'
    return f'''<!doctype html>
<html lang="en-US"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title><meta name="description" content="{esc(meta_description if meta_description is not None else description)}"><link rel="canonical" href="{esc(canonical)}">
{robots}<meta property="og:type" content="website"><meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(description)}"><meta property="og:url" content="{esc(canonical)}">
<meta name="twitter:card" content="summary"><meta name="google-site-verification" content="lFFA4NkEXxT8a9Qo1vXSj5MNmavE_8VyOF--YLMY-Ns"><link rel="stylesheet" href="/style.css">{schema}<script type="module" src="/ai/browser-tools.js"></script></head><body><header><a href="/" class="brand">Promo Radar</a><span>Official offers, source linked</span></header><main>{body}</main><footer><p>Independent project. Not affiliated with or endorsed by the brands listed.</p><p>Offers can change. Confirm eligibility and terms on the linked official page before purchase.</p><p>This site will display third-party ads, and some links may be affiliate links that earn us a commission if you make a purchase.</p><nav aria-label="Site information"><a href="/about/">About</a> · <a href="/privacy-policy/">Privacy Policy</a> · <a href="/contact/">Contact</a></nav></footer></body></html>'''


def published_date_html(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError(f"Expected a publication date in YYYY-MM-DD format, got {value!r}")
    return f'<p class="muted publication-date">Published <time datetime="{esc(value)}">{esc(value)}</time></p>'


def add_publication_date(path, value):
    markup = path.read_text(encoding="utf-8")
    markup, count = re.subn(
        r"</h1>", lambda heading: heading[0] + published_date_html(value),
        markup, count=1, flags=re.IGNORECASE,
    )
    if count != 1:
        raise ValueError(f"Publication date has no heading in {path}")
    path.write_text(markup, encoding="utf-8")


def render_simple_markdown(text):
    """Render the small, controlled Markdown subset used by the Walmart guide."""
    def inline(value):
        rendered = esc(value)
        links = []

        def save_link(match):
            label, target = match.groups()
            parsed = urlparse(target)
            if not (target.startswith("/") or parsed.scheme == "https" or target == "walmart-delivery-fee-comparison.csv"):
                raise ValueError(f"Unsupported link in Walmart guide: {target}")
            download = ' download' if target.lower().endswith(".csv") else ""
            links.append(
                f'<a href="{esc(target)}"{download}>{esc(label)}</a>'
            )
            return f"\x00LINK{len(links) - 1}\x00"

        rendered = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", save_link, rendered)
        rendered = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", rendered)
        rendered = re.sub(
            r"\x00LINK(\d+)\x00",
            lambda match: links[int(match.group(1))],
            rendered,
        )
        return rendered

    lines = text.splitlines()
    output, paragraph, list_tag, table_rows = [], [], None, []

    def close_list():
        nonlocal list_tag
        if list_tag:
            output.append(f"</{list_tag}>")
            list_tag = None

    def flush_paragraph():
        if paragraph:
            output.append(f'<p>{inline(" ".join(paragraph))}</p>')
            paragraph.clear()

    def flush_table():
        if not table_rows:
            return
        rows = [[cell.strip() for cell in row.strip().strip("|").split("|")] for row in table_rows]
        header, body = rows[0], [row for row in rows[2:] if row]
        head = "<thead><tr>" + "".join(f"<th scope=\"col\">{inline(cell)}</th>" for cell in header) + "</tr></thead>"
        rendered_rows = []
        for row in body:
            cells = "".join(
                f'<td data-label="{esc(header[index])}">{inline(cell)}</td>'
                for index, cell in enumerate(row)
            )
            rendered_rows.append(f"<tr>{cells}</tr>")
        output.append(
            '<div class="table-scroll"><table class="offer-table walmart-table">'
            + head + "<tbody>" + "".join(rendered_rows) + "</tbody></table></div>"
        )
        table_rows.clear()

    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            flush_paragraph()
            close_list()
            flush_table()
        elif line.startswith("|"):
            flush_paragraph()
            close_list()
            table_rows.append(line)
        elif line.startswith("# ") or line.startswith("## "):
            flush_paragraph()
            close_list()
            flush_table()
            level = 1 if line.startswith("# ") else 2
            output.append(f"<h{level}>{inline(line[level + 1:])}</h{level}>")
        elif re.match(r"^\d+\.\s+", line):
            flush_paragraph()
            flush_table()
            if list_tag != "ol":
                close_list()
                output.append("<ol>")
                list_tag = "ol"
            output.append(f"<li>{inline(re.sub(r'^\d+\.\s+', '', line))}</li>")
        elif line.startswith("- "):
            flush_paragraph()
            flush_table()
            if list_tag != "ul":
                close_list()
                output.append("<ul>")
                list_tag = "ul"
            output.append(f"<li>{inline(line[2:])}</li>")
        else:
            close_list()
            flush_table()
            paragraph.append(line)
        index += 1
    flush_paragraph()
    close_list()
    flush_table()
    return "".join(output)


def render_guide(guide, base):
    title = guide.get("page_title", guide["title"])
    comparison = ""
    if guide.get("comparison_file"):
        comparison = (f'<p><a href="./{esc(guide["comparison_file"])}">'
                      'Open the printable code comparison</a></p>')
    comparison_download = ""
    if guide.get("comparison_file", "").endswith(".csv"):
        comparison = ""
        comparison_download = (f'<p><a class="download-button" href="./{esc(guide["comparison_file"])}" download>'
                      'Download the DoorDash deals comparison (CSV)</a></p>')
    sources = "".join(f'<li><a href="{esc(url)}" rel="nofollow">{esc(label)}</a></li>' for label, url in guide["sources"])
    figures = []
    illustration_format = guide.get("illustration_format", "webp")
    if illustration_format not in {"webp", "svg"}:
        raise ValueError(f"Unsupported illustration format: {illustration_format}")
    for index, description in enumerate(guide.get("illustrations", []), start=1):
        filename = f'{guide["slug"]}-{index}.{illustration_format}'
        figures.append(
            f'<figure class="guide-art"><img src="/guide-art/{esc(filename)}" '
            f'alt="{esc(description)}" width="960" height="640" loading="lazy"></figure>'
        )
    sections = "".join(
        f'<section class="card"><h2>{esc(title)}</h2>'
        f'{comparison_download if index == 0 else ""}{content}'
        f'{figures[index] if index < len(figures) else ""}</section>'
        for index, (title, content) in enumerate(guide["sections"])
    ) + "".join(figures[len(guide["sections"]):])
    faqs = "".join(
        f'<details class="card"><summary>{esc(item[0])}</summary><p>{item[1]}' +
        (" " + " ".join(f'<a href="{esc(url)}" rel="nofollow">[{esc(label)}]</a>' for label, url in item[2]) if len(item) > 2 else "") +
        "</p></details>" for item in guide["faqs"]
    )
    checked = guide.get("checked_at")
    checkout = guide.get("checkout_verified_at")
    source_review = (f'Public sources checked: <time datetime="{esc(checked)}">{esc(checked)}</time>.'
                     if checked else "Public-source review date not recorded.")
    if checked and guide["slug"] == "uber-eats/delivery-fee":
        source_review = (f'See the official Uber sources below, checked on '
                         f'<time datetime="{esc(checked)}">{esc(checked)}</time>.')
    checkout_review = (f' Checkout verified: <time datetime="{esc(checkout)}">{esc(checkout)}</time>.'
                       if checkout else " No checkout test recorded.")
    review_note = f'<p class="muted">{source_review}{checkout_review}</p>'
    offer_table = ""
    if guide.get("offer_rows"):
        heads = "<thead><tr><th>Offer</th><th>How to qualify</th><th>Official source</th><th>Source checked</th></tr></thead>"
        rows = []
        for item in guide["offer_rows"]:
            refs = " ".join(f'<a href="{esc(url)}" rel="nofollow">{esc(label)}</a>' for label, url in item["sources"])
            row_checked = item.get("checked_at")
            rows.append(
                '<tr>' +
                f'<td data-label="Offer">{item["offer"]}</td>' +
                f'<td data-label="How to qualify">{item["conditions"]}</td>' +
                f'<td data-label="Official source">{refs}</td>' +
                f'<td data-label="Source checked">{esc(row_checked) if row_checked else "Not recorded"}</td>' +
                '</tr>'
            )
        offer_table = '<section class="card"><h2>Official DoorDash offers and terms</h2><div class="table-scroll"><table class="offer-table">' + heads + '<tbody>' + "".join(rows) + '</tbody></table></div></section>'
    faq_schema = {
        "@context":"https://schema.org", "@type":"FAQPage",
        "m…4455 tokens truncated…mpare = '<h1>Compare verified offers</h1><p>Only offer information present in an official source is shown.</p>'
    if all_active:
        compare += '<ul>' + ''.join(f'<li>{esc(p["name"])}: <a href="{esc(o["offer_url"])}">{esc(o["title"])}</a></li>' for p,o in all_active) + '</ul>'
    else:
        compare += '<p>No explicit offers were extracted in the latest update.</p>'
    (OUT / "compare" / "index.html").write_text(page(f'Compare Official Offers | {brand}', 'Compare only source-verified official offers.', f'{base}/compare/', compare, {"@context":"https://schema.org","@type":"ItemList","itemListElement":[{"@type":"ListItem","position":i,"url":o["offer_url"],"name":o["title"]} for i,(_,o) in enumerate(all_active,1)]} if all_active else None, noindex=not all_active), encoding="utf-8")
    deal_urls = []
    for i,(provider, offer) in enumerate(all_active,1):
        slug = safe_slug(offer["title"])
        folder = OUT / "deals" / provider["slug"] / slug
        folder.mkdir(parents=True, exist_ok=True)
        canonical = f'{base}/deals/{provider["slug"]}/{slug}/'
        offer_schema = {"@context":"https://schema.org","@type":"Offer","name":offer["title"],"url":offer["offer_url"]}
        if offer.get("price") and offer.get("currency"):
            offer_schema["price"] = offer["price"]
            offer_schema["priceCurrency"] = offer["currency"]
        if offer.get("valid_until"):
            offer_schema["priceValidUntil"] = offer["valid_until"]
        if offer.get("availability"):
            offer_schema["availability"] = offer["availability"]
        body = f'<h1>{esc(offer["title"])}</h1><p>Brand: <a href="/{provider["slug"]}/">{esc(provider["name"])}</a></p>' + (f'<p>Price: {esc(offer["price"])} {esc(offer.get("currency", ""))}</p>' if offer.get("price") else "") + (f'<p>Valid until: {esc(offer["valid_until"])}</p>' if offer.get("valid_until") else "") + f'<p><a href="{esc(offer["offer_url"])}">Check the official offer and terms</a></p><small>Source checked: {esc(offer["fetched_at"])}</small>'
        (folder / "index.html").write_text(page(f'{offer["title"]} | {brand}', f'Official offer from {provider["name"]}; confirm current eligibility at source.', canonical, body, offer_schema), encoding="utf-8")
        deal_urls.append(canonical)
    info_pages = (
        (
            "about", "About", "How Promo Radar finds and maintains official offer links.",
            """<p>Promo Radar is an independent guide to offers from U.S. brands. We link to official sources and publish practical guides for finding offers and checking eligibility. Confirm current terms with the brand before you order.</p>
<p>Promo Radar is maintained by independent editors. <a href="/contact/">Contact the site owner</a> to report an outdated link or suggest a correction.</p>""",
        ),
        (
            "privacy-policy", "Privacy Policy", "How Promo Radar handles email, cookies, advertising, and affiliate links.",
            """<h2>Advertising and cookies</h2>
<p>This site will display third-party ads. Third-party advertising services may use cookies or similar technologies to deliver ads, measure their performance, and personalize them. You can manage or clear cookies in your browser settings.</p>
<h2>Affiliate links</h2>
<p>Promo Radar uses affiliate links where an approved program link is available. When you make a qualifying purchase through an affiliate link, we may earn a commission. The retailer or affiliate network may use cookies to attribute the purchase. External sites handle your information under their own privacy policies.</p>
<h2>Email</h2>
<p>If you email us, we use your email address and the information you share to respond. For privacy questions, <a href="/contact/">contact the site owner</a>.</p>""",
        ),
        (
            "contact", "Contact", "Contact the Promo Radar site owner about links, corrections, or privacy.",
            """<p>For broken offer links, corrections, or privacy questions, email the Promo Radar site owner at <a href="mailto:like60946@gmail.com">like60946@gmail.com</a>.</p>
<p>If you are reporting a problem with a guide or link, include the Promo Radar page address and a short description.</p>""",
        ),
    )
    info_urls = []
    for slug, title, description, content in info_pages:
        canonical = f"{base}/{slug}/"
        body = f'<section class="intro"><h1>{title}</h1>{content}</section>'
        folder = OUT / slug
        folder.mkdir()
        (folder / "index.html").write_text(page(f"{title} | {brand}", description, canonical, body), encoding="utf-8")
        info_urls.append(canonical)

    urls = [base + "/", f'{base}/doordash-promo-guides/'] + [f'{base}/{g["slug"]}/' for g in guides] + indexable_provider_urls + ([base + "/compare/"] if all_active else []) + deal_urls + info_urls
    archived_doordash = []
    refund_source = GUIDES.with_name("dashpass-pickup-refund.json")
    if refund_source.is_file():
        article = json.loads(refund_source.read_text(encoding="utf-8"))
        slug = article["slug"]
        title = article["title"]
        canonical = f"{base}/{slug}/"
        first, *remaining = article["paragraphs"]
        paragraphs = "".join(f"<p>{esc(text)}</p>" for text in remaining)
        body = (f'<h1>{esc(title)}</h1><article>'
                f'<p class="answer">{esc(first)}</p>'
                '<p class="muted">Public-source review date not recorded. No checkout test recorded.</p>'
                f'{paragraphs}'
                '<figure class="guide-art"><img src="/guide-art/dashpass-pickup-refund-not-received-1.webp" '
                'alt="Check the receipt for the refund amount and date, then check your card and DoorDash credit balance separately." '
                'width="960" height="640" loading="lazy"></figure></article>')
        folder = OUT / slug
        folder.mkdir()
        (folder / "index.html").write_text(
            page(title, article["description"], canonical, body), encoding="utf-8"
        )
        add_publication_date(folder / "index.html", article["date"])
        archived_doordash.append(article)
        urls.append(canonical)

    for canonical_path in dict.fromkeys(canonical_map.values()):
        archive = ROOT / "preserved-guides" / canonical_path.strip("/") / "index.html"
        if archive.is_file():
            target = OUT / canonical_path.strip("/") / "index.html"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(archive, target)
            title = re.search(r"<h1[^>]*>(.*?)</h1>", archive.read_text(encoding="utf-8"), re.S)
            if title:
                archived_doordash.append({
                    "slug": canonical_path.strip("/"),
                    "title": html.unescape(re.sub(r"<[^>]+>", "", title[1])),
                })
            canonical_url = base + canonical_path
            if canonical_url not in urls:
                urls.append(canonical_url)
    for guide in uber_articles:
        target = OUT / guide["slug"]
        target.mkdir(parents=True, exist_ok=True)
        (target / "index.html").write_text(render_guide(guide, base), encoding="utf-8")
        urls.append(f'{base}/{guide["slug"]}/')
    cost_source = CONFIG.parent.parent / "preserved-guides" / "dashpass-cost"
    if cost_source.is_dir():
        cost_target = OUT / "dashpass-cost"
        (cost_target / "comparison").mkdir(parents=True)
        shutil.copyfile(cost_source / "index.html", cost_target / "index.html")
        shutil.copyfile(cost_source / "comparison.html", cost_target / "comparison" / "index.html")
        urls.extend((base + "/dashpass-cost/", base + "/dashpass-cost/comparison.html"))
        archived_doordash.append({"slug": "dashpass-cost", "title": "DashPass Cost: Compare Plans and Net Savings"})
    comparisons = [
        {"path": f'/{g["slug"]}/{g["comparison_file"]}', "title": f'{g["title"]} — printable comparison'}
        for g in guides if g.get("comparison_file", "").endswith(".html")
    ]
    if cost_source.is_dir():
        comparisons.append({"path": "/dashpass-cost/comparison.html", "title": "DashPass Cost — printable comparison"})
    home_body = homepage(brand, providers, brand_sources, {
        "doordash": [*guides, *archived_doordash, *comparisons],
        "ubereats": uber_articles,
    })
    listed = [p for p in providers if p["slug"] in HOME_BRANDS]
    (OUT / "index.html").write_text(page(
        f"{brand} | Official Offers and Promo Guides",
        "Find official brand offers and check eligibility and checkout totals with source-linked Promo Radar guides.",
        base + "/", home_body, {"@context": "https://schema.org", "@type": "ItemList",
                                 "itemListElement": [
                                     {"@type": "ListItem", "position": i,
                                      "url": f'{base}/{p["slug"]}/', "name": p["name"]}
                                     for i, p in enumerate(listed, 1)]}), encoding="utf-8")
    walmart_markdown = ROOT / "content" / "walmart-delivery-fee.md"
    walmart_csv = ROOT / "guide_downloads" / "walmart-delivery-fee" / "walmart-delivery-fee-comparison.csv"
    if walmart_markdown.is_file() and walmart_csv.is_file():
        markdown = walmart_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Walmart delivery fee draft is missing its title")
        walmart_title = title_match.group(1).strip()
        walmart_url = f"{base}/walmart-delivery-fee/"
        walmart_body = render_simple_markdown(markdown)
        walmart_schema = {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": walmart_title,
            "datePublished": "2027-01-01",
            "mainEntityOfPage": walmart_url,
        }
        walmart_folder = OUT / "walmart-delivery-fee"
        walmart_folder.mkdir(parents=True, exist_ok=True)
        (walmart_folder / "index.html").write_text(
            page(
                walmart_title,
                "Walmart delivery charges by fulfillment path, speed, order minimum, membership and location.",
                walmart_url,
                walmart_body,
                walmart_schema,
            ),
            encoding="utf-8",
        )
        shutil.copyfile(walmart_csv, walmart_folder / walmart_csv.name)
        urls.append(walmart_url)
    urls = [url for url in urls if url.removeprefix(base) not in canonical_map]
    validate_publication(base, urls, canonical_map)
    add_body_links(base, urls)
    validate_homepage()
    sitemap = '<?xml version="1.0" encoding="UTF-8"?>\n'
    sitemap += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    sitemap += "".join(f'<url><loc>{esc(url)}</loc></url>' for url in urls) + '</urlset>\n'
    (OUT / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    (OUT / "robots.txt").write_text(f'User-agent: *\nAllow: /\nContent-Signal: search=yes, ai-train=no\nSitemap: {base}/sitemap.xml\n', encoding="utf-8")
    publish_agent_resources(OUT, base, brand, guides)
    publication_dates = GUIDES.with_name("page_dates.json")
    if publication_dates.is_file():
        for path, entry in json.loads(publication_dates.read_text(encoding="utf-8")).items():
            add_publication_date(OUT / path, entry["date"])
    for article in guides + uber_articles:
        add_publication_date(OUT / article["slug"] / "index.html", article["date"])
    for archive in (ROOT / "preserved-guides").glob("*.md"):
        shutil.copyfile(archive, OUT / "ai" / "markdown" / archive.name)
    print(f"Built {len(urls)} indexable URLs ({len(guides)} DoorDash guides); generated {len(all_active)} offers")


if __name__ == "__main__":
    main()

