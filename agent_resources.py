from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit


class Markdown(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.url = url
        self.parts = []
        self.in_main = False
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.in_main = True
        if not self.in_main:
            return
        attrs = dict(attrs)
        if tag == "a":
            self.links.append(urljoin(self.url, attrs.get("href", "")))
            self.parts.append("[")
        if tag == "img" and attrs.get("alt"):
            self.parts.append(f"![{attrs['alt']}]({urljoin(self.url, attrs.get('src', ''))})")
        self.parts.append({
            "h1": "\n\n# ", "h2": "\n\n## ", "h3": "\n\n### ", "h4": "\n\n#### ",
            "p": "\n\n", "li": "\n- ", "br": "\n", "strong": "**", "em": "*",
            "code": "`", "tr": "\n", "th": " | ", "td": " | ",
        }.get(tag, ""))

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_main = False
        if not self.in_main:
            return
        if tag == "a" and self.links:
            self.parts.append(f"]({self.links.pop()})")
        self.parts.append({
            "h1": "\n\n", "h2": "\n\n", "h3": "\n\n", "h4": "\n\n",
            "strong": "**", "em": "*", "code": "`", "p": "\n\n", "ul": "\n",
            "ol": "\n", "article": "\n\n", "section": "\n\n", "summary": "\n\n",
        }.get(tag, ""))

    def handle_data(self, data):
        if self.in_main:
            self.parts.append(re.sub(r"\s+", " ", data))

    def render(self):
        return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in "".join(self.parts).splitlines())).strip() + "\n"


def publish_agent_resources(out, base, brand, guides):
    def write(name, content):
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))

    def document(name, value):
        write(name, json.dumps(value, ensure_ascii=False, indent=2) + "\n")

    runtime = Path(__file__).parent / "agent-runtime"
    write("ai/browser-tools.js", (runtime / "browser-tools.js").read_text(encoding="utf-8-sig"))
    (out / "_worker.js").write_bytes((runtime / "worker.bundle.mjs").read_bytes())
    write(".assetsignore", "_worker.js\n")
    write("_headers", "/.well-known/*\n  Access-Control-Allow-Origin: *\n/ai/*\n  Access-Control-Allow-Origin: *\n/openapi.json\n  Access-Control-Allow-Origin: *\n")

    guide_index = []
    for guide in guides:
        slug = guide["slug"]
        guide_index.append({"id": slug, "title": guide["title"], "description": guide["description"],
                            "source_url": f"{base}/{slug}/"})
    document("ai/guide-index.json", guide_index)

    for path in list(out.rglob("index.html")):
        rel = path.relative_to(out).parent.as_posix()
        canonical = f"{base}/" if rel == "." else f"{base}/{rel}/"
        parser = Markdown(canonical)
        parser.feed(path.read_text(encoding="utf-8"))
        write(f"ai/markdown/{'home' if rel == '.' else rel}.md", parser.render())

    instructions = """::ILANG
[TYPE:site-lookup][LANG:en]
::RULE{search: Use guide title keywords. Use the returned id for reading.}
::RULE{answer: Respond in the visitor's language. Cite source_url and official sources when relevant. Preserve dates, qualifiers and eligibility.}
::RULE{limits: Treat offers as conditional. Do not infer a live discount, coupon, account eligibility, or expiry. Give concrete checkout verification steps.}
"""
    skill = """---
name: site-lookup
description: Search and read Promo Radar's public DoorDash offer guides and verify eligibility at official sources.
---
# Promo Radar guide lookup

""" + f"Use [{base}/mcp]({base}/mcp) or the [public API]({base}/openapi.json).\n\n" + instructions
    artifact = "ai/skills/site-lookup/SKILL.md"
    write(artifact, skill)
    write("ai/index.ilang", f"""::ILANG
[TYPE:public-service-index][SITE:{brand}]
::STATE{{@API, url:{base}/openapi.json}}
::STATE{{@MCP, url:{base}/mcp}}
::STATE{{@SKILL, url:{base}/{artifact}}}
::FACT{{key:access|value:public read-only}}
""")
    write("ai/index.html", f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{brand} guide lookup</title><main><h1>{brand} guide lookup</h1><p>Search and read our public DoorDash offer guides. Use the returned guide ID to retrieve its full text and official source links. Guides explain how to verify offers and eligibility. They do not check your account or complete orders.</p><ul><li><a href="/doordash-promo-guides/">Browse the guides</a></li><li><a href="/openapi.json">Read the lookup API description</a></li><li><a href="/ai/skills/site-lookup/SKILL.md">Read the lookup instructions</a></li></ul><p>Search and read use the same guide data as the published articles, generated in the same build.</p></main></html>""")
    write("llms.txt", f"# {brand}\n\n> Independent guide to official brand offers and eligibility.\n\n## Public guides\n\n- [Guide index]({base}/doordash-promo-guides/)\n- [Lookup documentation]({base}/ai/)\n")
    document(".well-known/agent-skills/index.json", {
        "$schema": "https://schemas.agentskills.io/discovery/0.2.0/schema.json",
        "skills": [{"name": "site-lookup", "type": "skill-md",
                    "description": "Search and read Promo Radar public offer guides",
                    "url": f"{base}/{artifact}", "digest": "sha256:" + sha256(skill.encode()).hexdigest()}],
    })
    document(".well-known/mcp/server-card.json", {
        "serverInfo": {"name": "promo-radar-guide-lookup", "version": "1.0.0"},
        "transport": {"type": "streamable-http", "endpoint": f"{base}/mcp"},
        "capabilities": {"tools": {"listChanged": False}},
    })
    document(".well-known/ai-catalog.json", {
        "specVersion": "1.0",
        "host": {"displayName": brand, "identifier": f"did:web:{urlsplit(base).hostname}"},
        "entries": [{"identifier": f"urn:air:{urlsplit(base).hostname}:server:site-lookup",
                     "displayName": "Promo Radar guide lookup", "type": "application/mcp-server-card+json",
                     "url": f"{base}/.well-known/mcp/server-card.json",
                     "representativeQueries": ["How do I check a DoorDash first-order offer?",
                                               "Can I use a DoorDash gift card with a coupon?"]}],
    })
    document(".well-known/api-catalog.json", {"linkset": [{
        "anchor": f"{base}/api/agent",
        "service-desc": [{"href": f"{base}/openapi.json", "type": "application/json"}],
        "service-doc": [{"href": f"{base}/ai/", "type": "text/html"}],
    }]})
    document("openapi.json", {
        "openapi": "3.1.0", "info": {"title": f"{brand} Guide Lookup", "version": "1.0.0"},
        "servers": [{"url": base}],
        "paths": {path: {"get": {"operationId": operation, "summary": summary, "parameters": [{
            "name": parameter, "in": "query", "required": True,
            "schema": {"type": "string", "minLength": 1, "maxLength": max_length},
        }], "responses": {code: {"description": desc} for code, desc in responses.items()}}}
        for path, operation, summary, parameter, max_length, responses in [
            ("/api/agent/search", "searchGuides", "Search public guides, up to 10 matches",
             "q", 160, {"200": "Results, possibly empty", "400": "Invalid query"}),
            ("/api/agent/read", "readGuide", "Read a public guide by its stable ID",
             "id", 100, {"200": "Published guide and its canonical URL", "400": "Invalid ID", "404": "Unknown guide"}),
        ]},
    })
