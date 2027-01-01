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
<meta name="twitter:card" content="summary"><meta name="google-site-verification" content="lFFA4NkEXxT8a9Qo1vXSj5MNmavE_8VyOF--YLMY-Ns"><link rel="icon" type="image/svg+xml" href="/favicon.svg"><link rel="stylesheet" href="/style.css">{schema}<script type="module" src="/ai/browser-tools.js"></script></head><body><header><a href="/" class="brand">Promo Radar</a><span>Official offers, source linked</span></header><main>{body}</main><footer><p>Independent project. Not affiliated with or endorsed by the brands listed.</p><p>Offers can change. Confirm eligibility and terms on the linked official page before purchase.</p><p>This site will display third-party ads, and some links may be affiliate links that earn us a commission if you make a purchase.</p><nav aria-label="Site information"><a href="/about/">About</a> · <a href="/privacy-policy/">Privacy Policy</a> · <a href="/contact/">Contact</a></nav></footer></body></html>'''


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
    references = dict(re.findall(r"^\[(\d+)\]:\s*(https://\S+)\s*$", text, re.M))
    def inline(value):
        rendered = esc(value)
        links = []

        def save_link(match):
            label, target = match.groups()
            parsed = urlparse(target)
            if not (target.startswith("/") or parsed.scheme == "https" or target in {
                "walmart-delivery-fee-comparison.csv", "costco-delivery-fee-comparison.csv",
                "sams-club-delivery-fee-comparison.csv", "kroger-delivery-fee-comparison.csv",
                "aldi-delivery-fee-comparison.csv", "instacart-fees-comparison.csv", "instacart-service-fee-comparison.csv", "instacart-delivery-fee-comparison.csv", "doordash-service-fee-comparison.csv",
                "target-delivery-fee-comparison.csv", "amazon-fresh-delivery-fee-comparison.csv", "whole-foods-delivery-fee-comparison.csv", "safeway-delivery-fee-comparison.csv", "meijer-delivery-fee-comparison.csv", "wegmans-delivery-fee-comparison.csv", "dominos-delivery-fee-comparison.csv", "pizza-hut-delivery-fee-comparison.csv", "costco-same-day-delivery-fee-comparison.csv"
            }):
                raise ValueError(f"Unsupported link in Walmart guide: {target}")
            download = ' download' if target.lower().endswith(".csv") else ""
            links.append(
                f'<a href="{esc(target)}"{download}>{esc(label)}</a>'
            )
            return f"\x00LINK{len(links) - 1}\x00"

        rendered = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", save_link, rendered)
        def save_reference(match):
            target = references.get(match.group(1))
            if not target:
                return match.group(0)
            links.append(f'<a href="{esc(target)}" aria-label="Official source {match.group(1)}">[{match.group(1)}]</a>')
            return f"\x00LINK{len(links) - 1}\x00"
        rendered = re.sub(r"\[(\d+)\]", save_reference, rendered)
        rendered = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", rendered)
        rendered = re.sub(
            r"\x00LINK(\d+)\x00",
            lambda match: links[int(match.group(1))],
            rendered,
        )
        return rendered

    lines = [line for line in text.splitlines() if not re.fullmatch(r"\[\d+\]:\s*https://\S+\s*", line.strip())]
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
        "mainEntity":[{"@type":"Question", "name":item[0], "acceptedAnswer":{"@type":"Answer", "text":re.sub(r"<[^>]+>", "", item[1])}} for item in guide["faqs"]]
    }
    article_schema = {"@context":"https://schema.org", "@type":"Article", "headline":guide["title"], "datePublished":guide["date"], "mainEntityOfPage":f'{base}/{guide["slug"]}/'}
    schema = faq_schema if guide.get("faq_schema") else article_schema
    video = ""
    video_info = {
        "doordash-promo-code": ("B6ZA4qoNP7s", "DoorDash Promo Code: Official Offers and How to Claim Them"),
        "doordash-promo-code-existing-users": ("2ISyMDaWqcE", "DoorDash Promo Code for Existing Users: How to Find Eligible Offers"),
        "doordash-dashpass-pickup-credit-not-showing": ("4SWYGCOp65s", "DashPass Pickup Credit Not Showing? Check These Three Places"),
    }.get(guide["slug"])
    if video_info:
        video_id, title = video_info
        video_title = esc(title)
        video = (
            '<figure style="margin:1em 0">'
            f'<iframe src="https://www.youtube.com/embed/{video_id}" '
            f'title="{video_title}" loading="lazy" '
            'style="display:block;width:100%;aspect-ratio:16/9;border:0" '
            'referrerpolicy="strict-origin-when-cross-origin" '
            'allow="encrypted-media; picture-in-picture" allowfullscreen></iframe>'
            f'<figcaption>{video_title}</figcaption></figure>'
        )
    faq_section = (
        f'<section><h2>Frequently asked questions</h2>{faqs}</section>' if faqs else ""
    )
    answer_list = ""
    if guide.get("answer_list"):
        answer_list = "<ul>" + "".join(f"<li>{item}</li>" for item in guide["answer_list"]) + "</ul>"
    answer_note = f'<p>{guide["answer"]}</p>'
    if guide["slug"] == "doordash-discount-code":
        offer_labels = (
            ("40% off one order", "Selected new DashPass members"),
            ("40% off up to three orders", "Eligible annual signup through the cart"),
            ("$12 Meal Box", "No code; participating restaurants"),
            ("Student DashPass", "Student verification required"),
        )
        summary = "".join(f'<li><strong>{label}</strong><small>{condition}</small></li>'
                          for label, condition in offer_labels)
        answer_list = (f'<ul class="offer-overview">{summary}</ul>'
                       f'<details class="offer-details"><summary>See eligibility, deadlines and sources</summary>'
                       f'{answer_list}{answer_note}</details>')
        answer_note = ""
    source_section = f'<section class="card"><h2>Official sources</h2><ul>{sources}</ul></section>' if sources else ""
    if guide["slug"].startswith("uber-eats/"):
        hub_path, hub_label = "/ubereats/", "Uber Eats official offers"
    else:
        hub_path, hub_label = "/doordash-promo-guides/", "DoorDash promo guides"
    hub_footer = hub_label if guide["slug"].startswith("uber-eats/") else "Browse all DoorDash promo guides"
    breadcrumbs = f'<a href="/">Home</a> / <a href="{hub_path}">{hub_label}</a>'
    footer_link = f'<p><a href="{hub_path}">{hub_footer}</a></p>'
    if guide["slug"] in {"uber-eats/referral-code", "uber-eats/is-uber-one-worth-it", "uber-eats/service-fee"}:
        breadcrumbs = '<a href="/">Home</a> / Uber Eats'
        footer_link = ""
    body = (f'<nav class="breadcrumbs">{breadcrumbs}</nav>'
        f'<h1>{esc(title)}</h1><section class="answer"><strong>Quick answer</strong>{answer_list}{answer_note}{guide.get("answer_table", "")}</section>'
        f'{comparison}{video}'
        f'{review_note}'
        f'{offer_table}{sections}{source_section}{faq_section}'
        f'{footer_link}')
    canonical = f'{base}/{guide["slug"]}/'
    return page(guide.get("seo_title", title + " | Promo Radar"),
                guide.get("seo_description", guide["description"]), canonical, body, schema,
                meta_description=guide.get("meta_description"))


def add_body_links(base, urls):
    manifest = ROOT / "data" / "body_links.json"
    public_paths = {url.removeprefix(base) for url in urls}
    paragraphs_by_source = {}
    for entry in json.loads(manifest.read_text(encoding="utf-8")):
        source, target = entry["source"], entry["target"]
        if source == target or not {source, target} <= public_paths:
            raise RuntimeError(f"Invalid body link: {source} -> {target}")
        link = f'<a href="{esc(target)}">{esc(entry["anchor"])}</a>'
        sentence = esc(entry["sentence"]).replace("{link}", link)
        paragraphs_by_source.setdefault(source, []).append(f"<p>{sentence}</p>")

    for source, paragraphs in paragraphs_by_source.items():
        page_path = OUT / source.strip("/") / "index.html"
        html = page_path.read_bytes()
        addition = ('<section aria-label="Related reading" data-body-links>' + "".join(paragraphs) + "</section>").encode("utf-8")
        if html.count(b"</main>") != 1:
            raise RuntimeError(f"Expected one main element for body links: {source}")
        page_path.write_bytes(html.replace(b"</main>", addition + b"</main>"))


def validate_homepage():
    homepage_html = (OUT / "index.html").read_text(encoding="utf-8")
    main = re.search(r"<main>(.*?)</main>", homepage_html, re.S)
    related = main and re.search(r"<section\b[^>]*\bdata-body-links\b[^>]*>(.*?)</section>", main[1], re.S)
    if not related:
        raise RuntimeError("Homepage is missing the related reading section")

    required = {
        "/doordash-late-delivery/": None,
        "/doordash-cancel-order-refund/": None,
        "/doordash-missing-item-refund/": None,
        "/about/": "how Promo Radar checks offers",
    }
    links = dict(re.findall(r'<a href="([^"]+)">([^<]+)</a>', related[1]))
    for path, anchor in required.items():
        if path not in links or (anchor and links[path] != anchor):
            raise RuntimeError(f"Homepage is missing the required body link: {path}")

    text = html.unescape(re.sub(r"<[^>]+>", " ", main[1]))
    if re.search(r"\b\d[\d,]*\s+(?:(?:door[dD]ash|topic|promo|published)\s+){0,3}(?:guides|articles|posts)\b", text, re.I):
        raise RuntimeError("Homepage copy must not state a guide count")


def validate_publication(base, urls, canonical_map):
    def page_exists(path):
        asset = path.removesuffix(".html") if path == "/dashpass-cost/comparison.html" else path
        return (OUT / asset.strip("/") / "index.html").is_file()

    for source, destination in canonical_map.items():
        if destination in canonical_map or not page_exists(destination):
            raise RuntimeError(f"Redirect destination has no generated page: {source} -> {destination}")
        if base + destination not in urls:
            raise RuntimeError(f"Redirect destination is absent from sitemap: {destination}")

    for url in urls:
        path = url.removeprefix(base)
        if not path.startswith("/") or not page_exists(path):
            raise RuntimeError(f"Sitemap URL has no generated page: {url}")

    if len(set(urls)) < MIN_INDEXABLE_PAGES:
        raise RuntimeError(f"Sitemap has {len(set(urls))} pages; at least {MIN_INDEXABLE_PAGES} required")


def main():
    (brand, base), providers = config()
    base = base.rstrip("/")
    data = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else {"providers": []}
    rows = {row["provider"]: row for row in data.get("providers", [])}
    # This directory is wholly generated. Clearing it prevents pages for removed
    # or expired offers from surviving a later build as stale, unlinked files.
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    if GUIDE_ART.is_dir():
        shutil.copytree(GUIDE_ART, OUT / "guide-art")
    shutil.copyfile(ROOT / "assets" / "favicon.svg", OUT / "favicon.svg")
    (OUT / "style.css").write_text("""*{box-sizing:border-box}body{margin:0;background:#f5f7fb;color:#172033;font:16px/1.6 system-ui,sans-serif}header,main,footer{max-width:1000px;margin:auto;padding:24px}header{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #dbe1eb}.brand{font-size:1.4rem;font-weight:750;color:#153a72;text-decoration:none}.intro,.card{background:white;border:1px solid #dbe1eb;border-radius:14px;padding:20px;margin:16px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}.card h2{margin-top:0}a{color:#1657a6}small,.muted{color:#5b6473}footer{font-size:.9rem;color:#5b6473;border-top:1px solid #dbe1eb}code{overflow-wrap:anywhere}.answer{background:#eaf3ff;border-left:5px solid #2672c9;padding:16px 20px;margin:18px 0;border-radius:8px}.answer p{margin:.4em 0}.breadcrumbs{font-size:.9rem;color:#5b6473}.guide-count{font-weight:650}details summary{cursor:pointer;font-weight:650}.table-scroll{overflow-x:auto}.offer-table{width:100%;border-collapse:collapse;text-align:left}.offer-table th,.offer-table td{border-bottom:1px solid #dbe1eb;padding:12px;vertical-align:top}.offer-table th{background:#edf2f8}.offer-table td:last-child{white-space:nowrap}.offer-table a{display:inline-block;margin:0 8px 6px 0}@media(max-width:640px){header,main,footer{padding:16px}header{display:block}header span{display:block;margin-top:4px;overflow-wrap:anywhere}.offer-table,.offer-table tbody,.offer-table tr,.offer-table td{display:block;width:100%}.offer-table thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)}.offer-table tr{border:1px solid #dbe1eb;border-radius:10px;margin:12px 0;background:#fff;padding:8px}.offer-table td{border:0;padding:8px 4px;overflow-wrap:anywhere}.offer-table td::before{content:attr(data-label);display:block;font-weight:700;color:#526076;margin-bottom:3px}.offer-table td:last-child{white-space:normal}}""", encoding="utf-8")
    with (OUT / "style.css").open("a", encoding="utf-8") as css:
        css.write("\n.guide-art{margin:18px 0 0}.guide-art img{display:block;width:100%;max-width:720px;height:auto;border-radius:10px}\n")
        css.write(".walmart-table td:last-child{white-space:normal}\n")
    with (OUT / "style.css").open("a", encoding="utf-8") as css:
        css.write("""
.home-intro h1{margin:0;font-size:clamp(1.8rem,4vw,2.6rem);line-height:1.1}
.home-intro h2{font-size:1.15rem;margin:12px 0 3px}
.home-intro p{margin:7px 0;line-height:1.45}
.offer-overview{list-style:none;padding:0;margin:8px 0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.offer-overview li{padding:8px 10px;background:#fff;border:1px solid #dbe1eb;border-radius:8px;line-height:1.35}
.offer-overview small{display:block;margin-top:3px}
.offer-details summary{min-height:44px;padding:10px 0;color:#1657a6}
.download-button{display:inline-flex;align-items:center;min-height:44px;background:#1657a6;color:white;font-weight:650;padding:8px 14px;border-radius:8px;text-decoration:none}
.download-button:hover,.download-button:focus-visible{text-decoration:underline}
.featured-guides{list-style:none;padding:0;margin:5px 0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px 9px}
.featured-guides a{display:flex;align-items:center;min-height:44px;padding:4px 8px;border-radius:6px;background:#eaf3ff;font-weight:650;line-height:1.25;overflow-wrap:anywhere}
.brand-source h3,.brand-source p{margin:0 0 8px}
@media(max-width:640px){main>h1{font-size:clamp(1.65rem,6vw,2rem);line-height:1.18;text-wrap:balance}.home-intro{padding:14px}.featured-guides{grid-template-columns:repeat(2,minmax(0,1fr))}}
""")

    brand_config = read_brand_guides(ROOT / "data" / "brand_offer_guides.json")
    brand_sources = brand_config["brands"]
    uber_guides = GUIDES.with_name("uber_eats_guides.json")
    uber_articles = json.loads(uber_guides.read_text(encoding="utf-8")) if uber_guides.is_file() else []
    all_active = []
    indexable_provider_urls = []
    for provider in providers:
        entry = rows.get(provider["slug"], {})
        offers = []
        for offer in entry.get("offers", []):
            until = offer.get("valid_until", "")
            try:
                if until and date.fromisoformat(until[:10]) < date.today():
                    continue
            except ValueError:
                pass
            offers.append(offer)
        all_active.extend((provider, offer) for offer in offers)
        source = provider["source_url"] or provider["url"]
        if offers:
            content = "".join(f'<article class="card"><h2>{esc(o["title"])}</h2>' + (f'<p>Price: {esc(o["price"])} {esc(o.get("currency", ""))}</p>' if o.get("price") else "") + (f'<p>Valid until: {esc(o["valid_until"])}</p>' if o.get("valid_until") else "") + f'<p><a href="{esc(o["offer_url"])}" rel="nofollow">View official offer</a></p><small>Source checked: {esc(o["fetched_at"])}</small></article>' for o in offers)
            schema_offers = []
            for offer in offers:
                schema_offer = {"@type": "Offer", "name": offer["title"], "url": offer["offer_url"]}
                if offer.get("price") and offer.get("currency"):
                    schema_offer["price"] = offer["price"]
                    schema_offer["priceCurrency"] = offer["currency"]
                if offer.get("valid_until"):
                    schema_offer["priceValidUntil"] = offer["valid_until"]
                if offer.get("availability"):
                    schema_offer["availability"] = offer["availability"]
                schema_offers.append(schema_offer)
            jsonld = {"@context": "https://schema.org", "@type": "Service", "name": provider["name"], "url": f'{base}/{provider["slug"]}/', "offers": schema_offers}
            body = f'<h1>{esc(provider["name"])} official offers</h1><p>Offers explicitly listed in the brand source linked below.</p>{content}<p><a href="{esc(source)}">Open official source</a></p>'
        else:
            jsonld = None
            body = f'<h1>{esc(provider["name"])} official offers</h1><section class="intro"><p>No current offer was verified from an official source by this update.</p><p><a href="{esc(source)}">Check {esc(provider["name"])} directly</a></p><p class="muted">This page does not claim that a coupon or discount is available.</p></section>'
        guide = brand_sources.get(provider["slug"])
        if guide:
            if not offers:
                body = f'<h1>{esc(provider["name"])} official offers</h1>'
            body += brand_guide(provider["name"], guide)
        is_uber_directory = provider["slug"] == "ubereats" and bool(uber_articles)
        if is_uber_directory:
            body = (
                '<h1>Uber Eats guides</h1><section class="card"><h2>Find the guide for your order</h2>'
                f'{guide_list(uber_articles, descriptions=True)}</section>'
                + (brand_guide(provider["name"], guide) if guide else "")
            )
        provider_url = f'{base}/{provider["slug"]}/'
        indexable = bool(offers or guide or is_uber_directory)
        if indexable:
            indexable_provider_urls.append(provider_url)
        (OUT / provider["slug"]).mkdir(parents=True, exist_ok=True)
        title = "Uber Eats Guides | Promo Radar" if is_uber_directory else f'{provider["name"]} Official Offers | Promo Radar'
        description = (
            "Find the Uber Eats guide for promo codes, eligibility, checkout, pickup and membership."
            if is_uber_directory else f'Official {provider["name"]} offer source and currently verified offers.'
        )
        (OUT / provider["slug"] / "index.html").write_text(
            page(title, description, provider_url, body, jsonld, noindex=not indexable),
            encoding="utf-8",
        )

    guides = json.loads(GUIDES.read_text(encoding="utf-8")) if GUIDES.exists() else []
    canonical_map = json.loads((ROOT / "canonical-map.json").read_text(encoding="utf-8"))
    guides = [guide for guide in guides if f'/{guide["slug"]}/' not in canonical_map]
    guide_cards = "".join(f'<article class="card"><h2><a href="/{g["slug"]}/">{esc(g["title"])}</a></h2><p>{esc(g["description"])}</p></article>' for g in guides)
    guide_links = "".join(
        f'<p><a href="/{esc(g["slug"])}/">{esc(g["home_anchor"])}</a> — {esc(g["title"])}</p>'
        for g in guides if g.get("home_anchor")
    )
    order_help = (
        '<section><h2>Orders and refunds</h2><ul>'
        '<li><a href="/doordash-cancel-order-refund/">Refunds after canceling a DoorDash order</a></li>'
        '<li><a href="/doordash-late-delivery/">How to report a late DoorDash delivery</a></li>'
        '</ul></section>'
    )
    hub_body = f'<h1>DoorDash promo code guides</h1><section class="intro"><p>Practical answers about finding, applying, and troubleshooting DoorDash offers. No unverified coupon codes are listed.</p><p class="guide-count">All DoorDash guides</p>{guide_links}</section>{order_help}<section class="grid">{guide_cards}</section>'
    (OUT / "doordash-promo-guides").mkdir(parents=True, exist_ok=True)
    (OUT / "doordash-promo-guides" / "index.html").write_text(page(f'DoorDash Promo Code Guides | {brand}', 'Practical guides to DoorDash promo codes, first orders, delivery fees, grocery, pickup, and DashPass.', f'{base}/doordash-promo-guides/', hub_body), encoding="utf-8")
    for guide in guides:
        folder = OUT / guide["slug"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text(render_guide(guide, base), encoding="utf-8")
        if filename := guide.get("comparison_file"):
            shutil.copyfile(ROOT / "guide_downloads" / guide["slug"] / filename, folder / filename)

    (OUT / "compare" ).mkdir(exist_ok=True)
    compare = '<h1>Compare verified offers</h1><p>Only offer information present in an official source is shown.</p>'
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
    if base == "https://officialofferlinks.com" and walmart_markdown.is_file() and walmart_csv.is_file():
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
    walmart_grocery_markdown = ROOT / "content" / "walmart-grocery-delivery-fee.md"
    if base == "https://officialofferlinks.com" and walmart_grocery_markdown.is_file():
        markdown = walmart_grocery_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Walmart grocery delivery fee guide is missing its title")
        walmart_grocery_title = title_match.group(1).strip()
        walmart_grocery_url = f"{base}/walmart-grocery-delivery-fee/"
        walmart_grocery_date = json.loads(
            (ROOT / "data" / "page_dates.json").read_text(encoding="utf-8")
        )["walmart-grocery-delivery-fee/index.html"]["date"]
        walmart_grocery_body = render_simple_markdown(markdown)
        walmart_grocery_schema = {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": walmart_grocery_title,
            "datePublished": walmart_grocery_date,
            "mainEntityOfPage": walmart_grocery_url,
        }
        walmart_grocery_folder = OUT / "walmart-grocery-delivery-fee"
        walmart_grocery_folder.mkdir(parents=True, exist_ok=True)
        (walmart_grocery_folder / "index.html").write_text(
            page(
                walmart_grocery_title,
                "Understand why a Walmart grocery delivery pending charge can differ from the final order total, and how to reconcile the fee lines.",
                walmart_grocery_url,
                walmart_grocery_body,
                walmart_grocery_schema,
            ),
            encoding="utf-8",
        )
        urls.append(walmart_grocery_url)
    costco_markdown = ROOT / "content" / "costco-delivery-fee.md"
    costco_csv = ROOT / "guide_downloads" / "costco-delivery-fee" / "costco-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and costco_markdown.is_file() and costco_csv.is_file():
        markdown = costco_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Costco delivery fee draft is missing its title")
        costco_title = title_match.group(1).strip()
        costco_url = f"{base}/costco-delivery-fee/"
        costco_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "costco-delivery-fee/index.html"
        ]["date"]
        costco_folder = OUT / "costco-delivery-fee"
        costco_folder.mkdir(parents=True, exist_ok=True)
        (costco_folder / "index.html").write_text(page(
            costco_title,
            "Compare Costco Same-Day and 2-Day delivery fees, waiver thresholds and per-item costs.",
            costco_url, render_simple_markdown(markdown),
            {"@context": "https://schema.org", "@type": "Article", "headline": costco_title,
             "datePublished": costco_date, "mainEntityOfPage": costco_url},
        ), encoding="utf-8")
        shutil.copyfile(costco_csv, costco_folder / costco_csv.name)
        urls.append(costco_url)
    sams_markdown = ROOT / "content" / "sams-club-delivery-fee.md"
    sams_csv = ROOT / "guide_downloads" / "sams-club-delivery-fee" / "sams-club-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and sams_markdown.is_file() and sams_csv.is_file():
        markdown = sams_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Sam's Club delivery fee draft is missing its title")
        sams_title = title_match.group(1).strip()
        sams_url = f"{base}/sams-club-delivery-fee/"
        sams_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "sams-club-delivery-fee/index.html"
        ]["date"]
        sams_folder = OUT / "sams-club-delivery-fee"
        sams_folder.mkdir(parents=True, exist_ok=True)
        (sams_folder / "index.html").write_text(page(
            sams_title,
            "Compare Sam's Club delivery fees for Club and Plus members, including standard and faster delivery.",
            sams_url, render_simple_markdown(markdown),
            {"@context": "https://schema.org", "@type": "Article", "headline": sams_title,
             "datePublished": sams_date, "mainEntityOfPage": sams_url},
        ), encoding="utf-8")
        shutil.copyfile(sams_csv, sams_folder / sams_csv.name)
        urls.append(sams_url)
    kroger_markdown = ROOT / "content" / "kroger-delivery-fee.md"
    kroger_csv = ROOT / "guide_downloads" / "kroger-delivery-fee" / "kroger-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and kroger_markdown.is_file() and kroger_csv.is_file():
        markdown = kroger_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Kroger delivery fee draft is missing its title")
        kroger_title = title_match.group(1).strip()
        kroger_url = f"{base}/kroger-delivery-fee/"
        kroger_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "kroger-delivery-fee/index.html"
        ]["date"]
        kroger_folder = OUT / "kroger-delivery-fee"
        kroger_folder.mkdir(parents=True, exist_ok=True)
        (kroger_folder / "index.html").write_text(page(
            kroger_title,
            "Compare Kroger delivery, Instacart, Express and conditional Boost delivery fees.",
            kroger_url, render_simple_markdown(markdown),
            {"@context": "https://schema.org", "@type": "Article", "headline": kroger_title,
             "datePublished": kroger_date, "mainEntityOfPage": kroger_url},
        ), encoding="utf-8")
        shutil.copyfile(kroger_csv, kroger_folder / kroger_csv.name)
        urls.append(kroger_url)
    aldi_markdown = ROOT / "content" / "aldi-delivery-fee.md"
    aldi_csv = ROOT / "guide_downloads" / "aldi-delivery-fee" / "aldi-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and aldi_markdown.is_file() and aldi_csv.is_file():
        markdown = aldi_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("ALDI delivery fee draft is missing its title")
        aldi_title = title_match.group(1).strip()
        aldi_url = f"{base}/aldi-delivery-fee/"
        aldi_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "aldi-delivery-fee/index.html"
        ]["date"]
        aldi_folder = OUT / "aldi-delivery-fee"
        aldi_folder.mkdir(parents=True, exist_ok=True)
        (aldi_folder / "index.html").write_text(page(
            aldi_title,
            "Compare ALDI delivery fees, membership conditions and checkout charges.",
            aldi_url, render_simple_markdown(markdown),
            {"@context": "https://schema.org", "@type": "Article", "headline": aldi_title,
             "datePublished": aldi_date, "mainEntityOfPage": aldi_url},
        ), encoding="utf-8")
        shutil.copyfile(aldi_csv, aldi_folder / aldi_csv.name)
        urls.append(aldi_url)
    fees_markdown = ROOT / "content" / "instacart-fees.md"
    fees_csv = ROOT / "guide_downloads" / "instacart-fees" / "instacart-fees-comparison.csv"
    if base == "https://officialofferlinks.com" and fees_markdown.is_file() and fees_csv.is_file():
        markdown = fees_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Instacart fees draft is missing its title")
        title = title_match.group(1).strip()
        url = f"{base}/instacart-fees/"
        folder = OUT / "instacart-fees"
        folder.mkdir(parents=True, exist_ok=True)
        # Normalize reference definitions for the controlled Markdown renderer.
        markdown = re.sub(r'^(\[\d+\]:\s*https://\S+)\s+"[^"]+"\s*$', r'\1', markdown, flags=re.M)
        body = render_simple_markdown(markdown)
        body = '<style>.fee-guide a[aria-label^="Official source"]{display:inline-block;min-width:24px;min-height:24px;text-align:center;margin:0 3px}</style><article class="fee-guide">' + body + '</article>'
        body = body.replace('<a href="instacart-fees-comparison.csv" download>', '<a class="download-button" href="instacart-fees-comparison.csv" download>', 1)
        published = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))["instacart-fees/index.html"]["date"]
        (folder / "index.html").write_text(page(
            title, "Compare Instacart fees, membership prices and checkout charges with a downloadable table.",
            url, body, {"@context": "https://schema.org", "@type": "Article", "headline": title,
                        "datePublished": published, "mainEntityOfPage": url},
        ), encoding="utf-8")
        shutil.copyfile(fees_csv, folder / fees_csv.name)
        urls.append(url)
    instacart_markdown = ROOT / "content" / "instacart-service-fee.md"
    instacart_csv = ROOT / "guide_downloads" / "instacart-service-fee" / "instacart-service-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and instacart_markdown.is_file() and instacart_csv.is_file():
        markdown = instacart_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Instacart service fee draft is missing its title")
        instacart_title = title_match.group(1).strip()
        instacart_url = f"{base}/instacart-service-fee/"
        instacart_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "instacart-service-fee/index.html"
        ]["date"]
        instacart_folder = OUT / "instacart-service-fee"
        instacart_folder.mkdir(parents=True, exist_ok=True)
        (instacart_folder / "index.html").write_text(page(
            instacart_title,
            "Compare Instacart service fees, membership conditions and checkout charges.",
            instacart_url, render_simple_markdown(markdown) + '<p><a href="/instacart-fees/">Compare all Instacart fees</a></p>',
            {"@context": "https://schema.org", "@type": "Article", "headline": instacart_title,
             "datePublished": instacart_date, "mainEntityOfPage": instacart_url},
        ), encoding="utf-8")
        shutil.copyfile(instacart_csv, instacart_folder / instacart_csv.name)
        urls.append(instacart_url)
    delivery_markdown = ROOT / "content" / "instacart-delivery-fee.md"
    delivery_csv = ROOT / "guide_downloads" / "instacart-delivery-fee" / "instacart-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and delivery_markdown.is_file() and delivery_csv.is_file():
        markdown = delivery_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Instacart delivery fee draft is missing its title")
        title = title_match.group(1).strip()
        url = f"{base}/instacart-delivery-fee/"
        published = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))["instacart-delivery-fee/index.html"]["date"]
        folder = OUT / "instacart-delivery-fee"
        folder.mkdir(parents=True, exist_ok=True)
        body = render_simple_markdown(markdown)
        body = body.replace('<a href="instacart-delivery-fee-comparison.csv" download>', '<a class="download-button" href="instacart-delivery-fee-comparison.csv" download>', 1)
        (folder / "index.html").write_text(page(
            title, "Compare Instacart delivery charges, eligibility and dated membership terms.",
            url, '<article class="fee-guide">' + body + '</article>',
            {"@context": "https://schema.org", "@type": "Article", "headline": title,
             "datePublished": published, "mainEntityOfPage": url},
        ), encoding="utf-8")
        shutil.copyfile(delivery_csv, folder / delivery_csv.name)
        urls.append(url)
    doordash_markdown = ROOT / "content" / "doordash-service-fee.md"
    doordash_csv = ROOT / "guide_downloads" / "doordash-service-fee" / "doordash-service-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and doordash_markdown.is_file() and doordash_csv.is_file():
        markdown = doordash_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("DoorDash service fee draft is missing its title")
        doordash_title = title_match.group(1).strip()
        doordash_url = f"{base}/doordash-service-fee/"
        doordash_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "doordash-service-fee/index.html"
        ]["date"]
        doordash_folder = OUT / "doordash-service-fee"
        doordash_folder.mkdir(parents=True, exist_ok=True)
        body = render_simple_markdown(markdown)
        download = '<p><a class="download-button" href="doordash-service-fee-comparison.csv" download>Download fee comparison (CSV)</a></p>'
        body = body.replace("</table></div>", "</table></div>" + download, 1)
        source_links = [
            ("DoorDash fee help", "https://help.doordash.com/en-us/consumers/article/what-fees-do-i-pay"),
            ("2023 fee announcement", "https://about.doordash.com/en-us/news/transparency-and-affordability"),
            ("2026 fee update", "https://about.doordash.com/en-us/news/updating-our-fee-structure"),
            ("DashPass help", "https://help.doordash.com/en-us/consumers/article/what-is-dashpass"),
            ("Receipt help", "https://help.doordash.com/en-us/consumers/article/how-do-i-receive-a-receipt-for-my-order"),
        ]
        body += '<section><h2>Official sources</h2><ul>' + "".join(
            f'<li><a href="{esc(url)}">{esc(label)}</a></li>' for label, url in source_links
        ) + '</ul></section>'
        (doordash_folder / "index.html").write_text(page(
            doordash_title,
            "Compare DoorDash service fees, membership conditions and checkout charges.",
            doordash_url, body,
            {"@context": "https://schema.org", "@type": "Article", "headline": doordash_title,
             "datePublished": doordash_date, "mainEntityOfPage": doordash_url},
        ), encoding="utf-8")
        shutil.copyfile(doordash_csv, doordash_folder / doordash_csv.name)
        urls.append(doordash_url)
    whole_foods_markdown = ROOT / "content" / "whole-foods-delivery-fee.md"
    whole_foods_csv = ROOT / "guide_downloads" / "whole-foods-delivery-fee" / "whole-foods-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and whole_foods_markdown.is_file() and whole_foods_csv.is_file():
        markdown = whole_foods_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Whole Foods delivery fee draft is missing its title")
        title = title_match.group(1).strip()
        url = f"{base}/whole-foods-delivery-fee/"
        folder = OUT / "whole-foods-delivery-fee"
        folder.mkdir(parents=True, exist_ok=True)
        body = render_simple_markdown(markdown)
        body = body.replace('<a href="whole-foods-delivery-fee-comparison.csv" download>', '<a class="download-button" href="whole-foods-delivery-fee-comparison.csv" download>', 1)
        published = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))["whole-foods-delivery-fee/index.html"]["date"]
        (folder / "index.html").write_text(page(
            title, "Compare Whole Foods delivery fees and grocery subscriptions, with checkout checks.",
            url, body, {"@context": "https://schema.org", "@type": "Article", "headline": title,
                        "datePublished": published, "mainEntityOfPage": url},
        ), encoding="utf-8")
        shutil.copyfile(whole_foods_csv, folder / whole_foods_csv.name)
        urls.append(url)
    amazon_fresh_markdown = ROOT / "content" / "amazon-fresh-delivery-fee.md"
    amazon_fresh_csv = ROOT / "guide_downloads" / "amazon-fresh-delivery-fee" / "amazon-fresh-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and amazon_fresh_markdown.is_file() and amazon_fresh_csv.is_file():
        markdown = amazon_fresh_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Amazon Fresh delivery fee draft is missing its title")
        title = title_match.group(1).strip()
        url = f"{base}/amazon-fresh-delivery-fee/"
        folder = OUT / "amazon-fresh-delivery-fee"
        folder.mkdir(parents=True, exist_ok=True)
        body = render_simple_markdown(markdown)
        body = body.replace('<a href="amazon-fresh-delivery-fee-comparison.csv" download>', '<a class="download-button" href="amazon-fresh-delivery-fee-comparison.csv" download>', 1)
        published = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))["amazon-fresh-delivery-fee/index.html"]["date"]
        (folder / "index.html").write_text(page(
            title, "Compare Amazon Fresh delivery fees by membership and basket size, with checkout checks.",
            url, body, {"@context": "https://schema.org", "@type": "Article", "headline": title,
                        "datePublished": published, "mainEntityOfPage": url},
        ), encoding="utf-8")
        shutil.copyfile(amazon_fresh_csv, folder / amazon_fresh_csv.name)
        urls.append(url)
    target_markdown = ROOT / "content" / "target-delivery-fee.md"
    target_csv = ROOT / "guide_downloads" / "target-delivery-fee" / "target-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and target_markdown.is_file() and target_csv.is_file():
        markdown = target_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Target delivery fee draft is missing its title")
        target_title = title_match.group(1).strip()
        target_url = f"{base}/target-delivery-fee/"
        target_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "target-delivery-fee/index.html"
        ]["date"]
        target_folder = OUT / "target-delivery-fee"
        target_folder.mkdir(parents=True, exist_ok=True)
        (target_folder / "index.html").write_text(page(
            target_title, "Compare Target same-day delivery fees, membership conditions and checkout charges.",
            target_url, render_simple_markdown(markdown),
            {"@context": "https://schema.org", "@type": "Article", "headline": target_title,
             "datePublished": target_date, "mainEntityOfPage": target_url},
        ), encoding="utf-8")
        shutil.copyfile(target_csv, target_folder / target_csv.name)
        urls.append(target_url)
    safeway_markdown = ROOT / "content" / "safeway-delivery-fee.md"
    safeway_csv = ROOT / "guide_downloads" / "safeway-delivery-fee" / "safeway-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and safeway_markdown.is_file() and safeway_csv.is_file():
        markdown = safeway_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Safeway delivery fee draft is missing its title")
        safeway_title = title_match.group(1).strip()
        safeway_url = f"{base}/safeway-delivery-fee/"
        safeway_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "safeway-delivery-fee/index.html"
        ]["date"]
        safeway_folder = OUT / "safeway-delivery-fee"
        safeway_folder.mkdir(parents=True, exist_ok=True)
        body = render_simple_markdown(markdown)
        body = body.replace('<a href="safeway-delivery-fee-comparison.csv" download>', '<a class="download-button" href="safeway-delivery-fee-comparison.csv" download>', 1)
        (safeway_folder / "index.html").write_text(page(
            safeway_title, "Compare Safeway delivery fees, forU+ eligibility and checkout charges.",
            safeway_url, body,
            {"@context": "https://schema.org", "@type": "Article", "headline": safeway_title,
             "datePublished": safeway_date, "mainEntityOfPage": safeway_url},
        ), encoding="utf-8")
        shutil.copyfile(safeway_csv, safeway_folder / safeway_csv.name)
        urls.append(safeway_url)
    meijer_markdown = ROOT / "content" / "meijer-delivery-fee.md"
    meijer_csv = ROOT / "guide_downloads" / "meijer-delivery-fee" / "meijer-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and meijer_markdown.is_file() and meijer_csv.is_file():
        markdown = meijer_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Meijer delivery fee draft is missing its title")
        meijer_title = title_match.group(1).strip()
        meijer_url = f"{base}/meijer-delivery-fee/"
        meijer_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "meijer-delivery-fee/index.html"
        ]["date"]
        meijer_folder = OUT / "meijer-delivery-fee"
        meijer_folder.mkdir(parents=True, exist_ok=True)
        body = render_simple_markdown(markdown)
        body = body.replace('<a href="meijer-delivery-fee-comparison.csv" download>', '<a class="download-button" href="meijer-delivery-fee-comparison.csv" download>', 1)
        (meijer_folder / "index.html").write_text(page(
            meijer_title, "Compare Meijer and Shipt delivery routes, membership fees and checkout conditions.",
            meijer_url, body,
            {"@context": "https://schema.org", "@type": "Article", "headline": meijer_title,
             "datePublished": meijer_date, "mainEntityOfPage": meijer_url},
        ), encoding="utf-8")
        shutil.copyfile(meijer_csv, meijer_folder / meijer_csv.name)
        urls.append(meijer_url)
    wegmans_markdown = ROOT / "content" / "wegmans-delivery-fee.md"
    wegmans_csv = ROOT / "guide_downloads" / "wegmans-delivery-fee" / "wegmans-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and wegmans_markdown.is_file() and wegmans_csv.is_file():
        markdown = wegmans_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Wegmans delivery fee draft is missing its title")
        wegmans_title = title_match.group(1).strip()
        wegmans_url = f"{base}/wegmans-delivery-fee/"
        wegmans_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "wegmans-delivery-fee/index.html"
        ]["date"]
        wegmans_folder = OUT / "wegmans-delivery-fee"
        wegmans_folder.mkdir(parents=True, exist_ok=True)
        body = render_simple_markdown(markdown)
        body = body.replace('<a href="wegmans-delivery-fee-comparison.csv" download>', '<a class="download-button" href="wegmans-delivery-fee-comparison.csv" download>', 1)
        (wegmans_folder / "index.html").write_text(page(
            wegmans_title, "Compare Wegmans standard delivery, linked Instacart+ and pickup charges, with a downloadable fee table and checkout steps.",
            wegmans_url, body,
            {"@context": "https://schema.org", "@type": "Article", "headline": wegmans_title,
             "datePublished": wegmans_date, "mainEntityOfPage": wegmans_url},
        ), encoding="utf-8")
        shutil.copyfile(wegmans_csv, wegmans_folder / wegmans_csv.name)
        urls.append(wegmans_url)
    dominos_markdown = ROOT / "content" / "dominos-delivery-fee.md"
    dominos_csv = ROOT / "guide_downloads" / "dominos-delivery-fee" / "dominos-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and dominos_markdown.is_file() and dominos_csv.is_file():
        markdown = dominos_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Domino's delivery fee draft is missing its title")
        dominos_title = title_match.group(1).strip()
        dominos_url = f"{base}/dominos-delivery-fee/"
        dominos_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "dominos-delivery-fee/index.html"
        ]["date"]
        dominos_folder = OUT / "dominos-delivery-fee"
        dominos_folder.mkdir(parents=True, exist_ok=True)
        body = render_simple_markdown(markdown)
        body = body.replace('<a href="dominos-delivery-fee-comparison.csv" download>', '<a class="download-button" href="dominos-delivery-fee-comparison.csv" download>', 1)
        (dominos_folder / "index.html").write_text(page(
            dominos_title, "Compare Domino's local delivery charges, carryout conditions and checkout steps.",
            dominos_url, body,
            {"@context": "https://schema.org", "@type": "Article", "headline": dominos_title,
             "datePublished": dominos_date, "mainEntityOfPage": dominos_url},
        ), encoding="utf-8")
        shutil.copyfile(dominos_csv, dominos_folder / dominos_csv.name)
        urls.append(dominos_url)
    pizza_hut_markdown = ROOT / "content" / "pizza-hut-delivery-fee.md"
    pizza_hut_csv = ROOT / "guide_downloads" / "pizza-hut-delivery-fee" / "pizza-hut-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and pizza_hut_markdown.is_file() and pizza_hut_csv.is_file():
        markdown = pizza_hut_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Pizza Hut delivery fee draft is missing its title")
        pizza_hut_title = title_match.group(1).strip()
        pizza_hut_url = f"{base}/pizza-hut-delivery-fee/"
        pizza_hut_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "pizza-hut-delivery-fee/index.html"
        ]["date"]
        pizza_hut_folder = OUT / "pizza-hut-delivery-fee"
        pizza_hut_folder.mkdir(parents=True, exist_ok=True)
        body = render_simple_markdown(markdown)
        body = body.replace('<a href="pizza-hut-delivery-fee-comparison.csv" download>', '<a class="download-button" href="pizza-hut-delivery-fee-comparison.csv" download>', 1)
        (pizza_hut_folder / "index.html").write_text(page(
            pizza_hut_title, "Compare Pizza Hut delivery and carryout charges, local offer terms and checkout steps.",
            pizza_hut_url, body,
            {"@context": "https://schema.org", "@type": "Article", "headline": pizza_hut_title,
             "datePublished": pizza_hut_date, "mainEntityOfPage": pizza_hut_url},
        ), encoding="utf-8")
        shutil.copyfile(pizza_hut_csv, pizza_hut_folder / pizza_hut_csv.name)
        urls.append(pizza_hut_url)
    costco_same_day_markdown = ROOT / "content" / "costco-same-day-delivery-fee.md"
    costco_same_day_csv = ROOT / "guide_downloads" / "costco-same-day-delivery-fee" / "costco-same-day-delivery-fee-comparison.csv"
    if base == "https://officialofferlinks.com" and costco_same_day_markdown.is_file() and costco_same_day_csv.is_file():
        markdown = costco_same_day_markdown.read_text(encoding="utf-8")
        title_match = re.search(r"^#\s+(.+)$", markdown, re.M)
        if not title_match:
            raise RuntimeError("Costco Same-Day delivery fee draft is missing its title")
        costco_same_day_title = title_match.group(1).strip()
        costco_same_day_url = f"{base}/costco-same-day-delivery-fee/"
        costco_same_day_date = json.loads((ROOT / "data" / "page_dates.json").read_text(encoding="utf-8"))[
            "costco-same-day-delivery-fee/index.html"
        ]["date"]
        costco_same_day_folder = OUT / "costco-same-day-delivery-fee"
        costco_same_day_folder.mkdir(parents=True, exist_ok=True)
        body = render_simple_markdown(markdown)
        body = body.replace('<a href="costco-same-day-delivery-fee-comparison.csv" download>', '<a class="download-button" href="costco-same-day-delivery-fee-comparison.csv" download>', 1)
        (costco_same_day_folder / "index.html").write_text(page(
            costco_same_day_title, "Check Costco Same-Day delivery pricing, priority and long-distance fees, and checkout steps.",
            costco_same_day_url, body,
            {"@context": "https://schema.org", "@type": "Article", "headline": costco_same_day_title,
             "datePublished": costco_same_day_date, "mainEntityOfPage": costco_same_day_url},
        ), encoding="utf-8")
        shutil.copyfile(costco_same_day_csv, costco_same_day_folder / costco_same_day_csv.name)
        urls.append(costco_same_day_url)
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

