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


HOME_BRANDS = ("doordash", "ubereats", "subway", "dominos")


def guide_list(guides, *, descriptions=False):
    rows = []
    for guide in guides:
        path = escape(guide["path"] if "path" in guide else f'/{guide["slug"]}/', quote=True)
        title = escape(guide["title"])
        detail = f' — {escape(guide["description"])}' if descriptions else ""
        rows.append(f'<li><a href="{path}">{title}</a>{detail}</li>')
    return f'<ul>{"".join(rows)}</ul>' if rows else ""


def homepage(brand, providers, sources, guides_by_brand):
    cards = []
    for provider in providers:
        slug = provider["slug"]
        if slug not in HOME_BRANDS:
            continue
        name = escape(provider["name"])
        entry = sources.get(slug)
        official = (
            f'<p>{escape(entry["summary"])}</p><p>{source_link(entry)}</p>'
            if entry else ""
        )
        directory = (
            '<p><a href="/doordash-promo-guides/">Browse DoorDash guides</a></p>'
            if slug == "doordash" else ""
        )
        children = guide_list(guides_by_brand.get(slug, ()))
        cards.append(
            f'<article class="card brand-source"><h3><a href="/{slug}/">{name}</a></h3>'
            f'{official}{directory}{children}</article>'
        )
    return (
        f'<section class="intro home-intro"><h1>{escape(brand)}</h1>'
        '<p>Find official offers and check which ones apply to your order. '
        'Guides cite brand sources. We never guess codes or prices.</p>'
        '<h2>Check an offer before you pay</h2>'
        '<p>Check the official terms for expiry, location, eligibility and minimum spend. '
        'Apply the offer and verify your checkout total.</p></section>'
        '<section aria-labelledby="brand-heading"><h2 id="brand-heading">Food delivery and pickup guides</h2>'
        f'<div class="grid">{"".join(cards)}</div></section>'
    )
