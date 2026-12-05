from html import escape
import json


def read_brand_guides(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {"brands": {}}


def source_link(entry):
    return f'<a href="{escape(entry["url"], quote=True)}">{escape(entry["label"])}</a>'


def checked_date(checked):
    return f'<time datetime="{checked}">{checked}</time>'


def brand_guide(name, entry):
    checked = entry.get("checked")
    checked_note = f'<p>Official source checked {checked_date(checked)}.</p>' if checked else ""
    steps = "".join(f"<li>{escape(step)}</li>" for step in entry["steps"])
    reference = (
        f' <a href="{escape(entry["reference"], quote=True)}">Official shopping help</a>.'
        if entry.get("reference") else ""
    )
    return (
        f'<section class="intro"><h2>How to check {escape(name)} offers</h2>'
        f'<p>{source_link(entry)}. {escape(entry["summary"])}{reference}</p>'
        f'{checked_note}<ol>{steps}</ol></section>'
    )


FEATURED = (
    ("doordash-discount-code", "Current DoorDash discounts"),
    ("doordash-promo-code", "Find a promo code"),
    ("doordash-deals", "Compare DoorDash deals"),
    ("doordash-promo-code-existing-users", "Existing-user offers"),
    ("doordash-first-order-promo", "First-order offers"),
    ("doordash-free-delivery-promo", "Free delivery &amp; fees"),
    ("doordash-promo-code-not-working", "Rejected code"),
    ("doordash-coupon-code-vs-gift-card", "Coupon or gift card?"),
)


def homepage(brand, guides, providers, sources):
    available = {g["slug"] for g in guides}
    links = "".join(f'<li><a href="/{slug}/">{label}</a></li>' for slug, label in FEATURED if slug in available)
    topics = (
        f'<nav aria-labelledby="guide-heading"><h2 id="guide-heading">DoorDash guides</h2>'
        f'<ul class="featured-guides">{links}</ul>'
        '<p class="all-guides"><a href="/doordash-promo-guides/">Browse all DoorDash guides</a></p></nav>'
        if links else ""
    )
    cards = []
    for provider in providers:
        slug = provider["slug"]
        entry = sources.get(slug)
        name = escape(provider["name"])
        if not entry:
            if provider.get("source_url"):
                destination = escape(provider["source_url"], quote=True)
                cards.append(f'<article class="card brand-source"><h3>{name}</h3><p><a href="{destination}">Official offers</a></p></article>')
            continue
        checked = entry.get("checked")
        checked_note = f' <span class="muted">· Source checked {checked_date(checked)}</span>' if checked else ""
        article = entry.get("guide")
        path = article if article in available else slug
        cards.append(
            f'<article class="card brand-source"><h3>{name}</h3><p>{escape(entry["summary"])}</p>'
            f'<p>{source_link(entry)}{checked_note}</p>'
            f'<p><a href="/{path}/">How to check {name} offers</a></p></article>'
        )
    latest = "".join(
        f'<p><a href="/{escape(g["slug"])}/">{escape(g["home_anchor"])}</a> — {escape(g["title"])}</p>'
        for g in guides if g.get("home_anchor")
    )
    brand_section = (
        '<section aria-labelledby="brand-heading"><h2 id="brand-heading">Official offers by brand</h2>'
        f'<div class="grid">{"".join(cards)}</div></section>' if cards else ""
    )
    return (
        f'<section class="intro home-intro"><h1>{escape(brand)}</h1>'
        '<p>Find official offers and check which ones apply to your order. '
        'Guides cite brand sources. We never guess codes or prices.</p>'
        f'{topics}'
        '<h2>Check an offer before you pay</h2>'
        '<p>Check the official terms for expiry, location, eligibility and minimum spend. '
        'Apply the offer and verify your checkout total.</p>'
        f'</section>{latest}{brand_section}'
    )
