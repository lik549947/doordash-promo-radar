# ILANG: scraper reads provider sources from .ilang/site.ilang; fetches only public official pages and records explicit offers.
# BOUNDARY: no login, anti-bot bypass, third-party coupon sites, or invented offer fields.
"""Fetch explicit Offer data from configured official pages."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib import robotparser
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).parent
CONFIG = ROOT / ".ilang" / "site.ilang"
OUT = ROOT / "data" / "offers.json"
MAX_BYTES = 2_000_000
TIMEOUT = 15


def read_providers():
    in_module = False
    providers = []
    for raw in CONFIG.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("::MODULE{PROVIDERS"):
            in_module = True
            continue
        if in_module and line.startswith("::MODULE{"):
            break
        if not in_module or not line or line.startswith("::") or line.startswith("ILANG"):
            continue
        parts = [part.strip() for part in line.split("|", 3)]
        if len(parts) == 4:
            providers.append(dict(zip(("slug", "name", "url", "source_url"), parts)))
    return providers


class JsonLdParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_jsonld = False
        self.current = []
        self.blocks = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script" and dict(attrs).get("type", "").lower() == "application/ld+json":
            self.in_jsonld = True
            self.current = []

    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.in_jsonld:
            self.blocks.append("".join(self.current))
            self.in_jsonld = False

    def handle_data(self, data):
        if self.in_jsonld:
            self.current.append(data)


def walk_json(value):
    if isinstance(value, dict):
        yield value
        graph = value.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                yield from walk_json(item)
        for key, item in value.items():
            if key != "@graph" and isinstance(item, (dict, list)):
                yield from walk_json(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk_json(item)


def type_names(value):
    raw = value.get("@type", [])
    return {str(item).rsplit("/", 1)[-1].lower() for item in (raw if isinstance(raw, list) else [raw])}


def fetch(provider):
    url = provider["source_url"]
    if not url:
        return [], "no_official_source_configured"
    source_parts = urlparse(url)
    provider_parts = urlparse(provider["url"])
    host = source_parts.hostname or ""
    official_host = provider_parts.hostname or ""
    if source_parts.scheme != "https" or provider_parts.scheme != "https":
        return [], "https_required"
    if host != official_host and not host.endswith("." + official_host):
        return [], "source_host_not_provider_host"
    robots_url = f"{urlparse(url).scheme}://{host}/robots.txt"
    robots = robotparser.RobotFileParser()
    robots.set_url(robots_url)
    try:
        robots.read()
    except (OSError, URLError, TimeoutError):
        return [], "robots_unavailable"
    if not robots.can_fetch("PromoRadarBot", url):
        return [], "disallowed_by_robots"
    request = Request(url, headers={"User-Agent": "PromoRadarBot/1.0 (+public official offer index)", "Accept": "text/html"})
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            if "text/html" not in response.headers.get("Content-Type", "").lower():
                return [], "source_not_html"
            html = response.read(MAX_BYTES + 1)
        if len(html) > MAX_BYTES:
            return [], "source_over_size_limit"
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        return [], "fetch_failed:" + type(exc).__name__

    parser = JsonLdParser()
    parser.feed(html.decode("utf-8", errors="replace"))
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    offers = []
    seen = set()
    for block in parser.blocks:
        try:
            data = json.loads(block)
        except (json.JSONDecodeError, ValueError):
            continue
        for item in walk_json(data):
            if "offer" not in type_names(item) or not item.get("name"):
                continue
            title = str(item["name"]).strip()
            price = item.get("price")
            currency = item.get("priceCurrency")
            valid_until = item.get("priceValidUntil")
            offer_url = item.get("url")
            availability = item.get("availability")
            if isinstance(item.get("offers"), dict):
                nested = item["offers"]
                price = price or nested.get("price")
                currency = currency or nested.get("priceCurrency")
                valid_until = valid_until or nested.get("priceValidUntil")
                offer_url = offer_url or nested.get("url")
                availability = availability or nested.get("availability")
            if isinstance(item.get("itemOffered"), dict):
                title = str(item["itemOffered"].get("name") or title).strip()
            if not offer_url:
                offer_url = url
            offer_parts = urlparse(str(offer_url))
            offer_host = offer_parts.hostname or ""
            if (offer_parts.scheme != "https" or
                    not (offer_host == official_host or offer_host.endswith("." + official_host))):
                offer_url = url
            key = (title.casefold(), str(price or ""), str(offer_url))
            if key in seen:
                continue
            seen.add(key)
            record = {"title": title, "offer_url": offer_url, "source_url": url, "fetched_at": fetched_at}
            if price not in (None, ""):
                record["price"] = str(price)
            if currency:
                record["currency"] = str(currency)
            if valid_until:
                record["valid_until"] = str(valid_until)
            if isinstance(availability, dict):
                availability = availability.get("@id") or availability.get("url")
            if availability:
                record["availability"] = str(availability)
            offers.append(record)
    return offers, "ok" if offers else "no_explicit_offer_jsonld"


def main():
    results = []
    for provider in read_providers():
        offers, status = fetch(provider)
        results.append({"provider": provider["slug"], "status": status, "offers": offers})
        time.sleep(1)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "providers": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {sum(len(row['offers']) for row in results)} explicit offers from {len(results)} configured providers")


if __name__ == "__main__":
    main()
