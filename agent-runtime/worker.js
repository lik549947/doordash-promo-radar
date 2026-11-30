import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { WebStandardStreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/webStandardStreamableHttp.js";
import { z } from "zod/v4";

const instructions = "::ILANG\n::RULE{answer: Use the visitor's language, preserve eligibility and dates, and cite source_url.}";
const headers = { "Access-Control-Allow-Origin": "*" };
const json = (body, status = 200) => Response.json(body, { status, headers });
const searchSchema = z.string().trim().min(1).max(160);
const idSchema = z.string().max(100).regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/);

async function fetchAsset(env, url, path) {
  return env.ASSETS.fetch(new URL(path, url));
}

async function index(env, url) {
  const response = await fetchAsset(env, url, "/ai/guide-index.json");
  if (!response.ok) throw new Error("Guide index unavailable");
  return response.json();
}

async function search(env, url, query) {
  const terms = query.toLowerCase().match(/[a-z0-9]+/g) ?? [];
  if (!terms.length) return [];
  return (await index(env, url)).filter(({ title, description }) => {
    const text = (title + " " + description).toLowerCase();
    return terms.every(term => text.includes(term));
  }).slice(0, 10);
}

async function read(env, url, id) {
  const guide = (await index(env, url)).find(entry => entry.id === id);
  if (!guide) return null;
  const source = await fetchAsset(env, url, "/ai/markdown/" + id + ".md");
  if (!source.ok) throw new Error("Guide content unavailable");
  return { ...guide, markdown: await source.text() };
}

const mcpText = (value, isError = false) => ({
  content: [{ type: "text", text: JSON.stringify(value) }],
  ...(isError ? { isError: true } : {}),
});

async function serveMcp(request, env) {
  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: {
      ...headers, "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type, Accept, MCP-Protocol-Version",
    } });
  }
  const server = new McpServer({ name: "promo-radar-guide-lookup", version: "1.0.0" });
  server.registerTool("search_guides", {
    description: "::ILANG\n::ACTION{search: Find public DoorDash guides by keywords. Use result IDs to read guides.}",
    inputSchema: { q: searchSchema }, annotations: { readOnlyHint: true },
  }, async ({ q }) => mcpText({ results: await search(env, request.url, q) }));
  server.registerTool("read_guide", {
    description: instructions,
    inputSchema: { id: idSchema }, annotations: { readOnlyHint: true },
  }, async ({ id }) => {
    const guide = await read(env, request.url, id);
    return guide ? mcpText(guide) : mcpText({ error: "guide_not_found" }, true);
  });
  const transport = new WebStandardStreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
  await server.connect(transport);
  const response = await transport.handleRequest(request);
  const result = new Response(response.body, response);
  result.headers.set("Access-Control-Allow-Origin", "*");
  result.headers.set("Cache-Control", "no-store");
  return result;
}

function wantsMarkdown(request) {
  const accept = request.headers.get("Accept") ?? "";
  const quality = type => Math.max(0, ...accept.split(",").map(entry => {
    const [media, ...params] = entry.trim().toLowerCase().split(";");
    if (media !== type) return 0;
    const q = params.find(p => p.trim().startsWith("q="));
    return q ? Number(q.trim().slice(2)) || 0 : 1;
  }));
  return quality("text/markdown") > 0 && quality("text/markdown") >= quality("text/html");
}

function discover(response, markdown = false) {
  const result = new Response(response.body, response);
  const vary = result.headers.get("Vary");
  if (!vary?.split(",").some(field => field.trim().toLowerCase() === "accept")) {
    result.headers.set("Vary", vary ? vary + ", Accept" : "Accept");
  }
  result.headers.set("Cache-Control", "no-store");
  if (markdown) result.headers.set("Content-Type", "text/markdown; charset=utf-8");
  result.headers.append("Link", '</.well-known/api-catalog>; rel="api-catalog", </openapi.json>; rel="service-desc", </ai/>; rel="service-doc"');
  return result;
}

export default {
  async fetch(request, env) {
    const { pathname, searchParams } = new URL(request.url);
    if (pathname === "/mcp") return serveMcp(request, env);
    if (pathname === "/api/agent/search" || pathname === "/api/agent/read") {
      if (request.method !== "GET") return json({ error: "method_not_allowed" }, 405);
      if (pathname.endsWith("/search")) {
        const query = searchSchema.safeParse(searchParams.get("q"));
        if (!query.success) return json({ error: "invalid_query" }, 400);
        return json({ results: await search(env, request.url, query.data) });
      }
      const id = idSchema.safeParse(searchParams.get("id"));
      if (!id.success) return json({ error: "invalid_id" }, 400);
      const guide = await read(env, request.url, id.data);
      return guide ? json(guide) : json({ error: "guide_not_found" }, 404);
    }
    if (pathname === "/.well-known/api-catalog") {
      const asset = await fetchAsset(env, request.url, "/.well-known/api-catalog.json");
      return new Response(request.method === "HEAD" ? null : asset.body, {
        status: asset.status, headers: { ...headers, "Content-Type": "application/linkset+json" },
      });
    }
    if (/^\/(?:[a-z0-9-]+\/)*$/.test(pathname) && (request.method === "GET" || request.method === "HEAD")) {
      if (wantsMarkdown(request)) {
        const slug = pathname === "/" ? "home" : pathname.slice(1, -1);
        const md = await fetchAsset(env, request.url, "/ai/markdown/" + slug + ".md");
        if (md.ok && !md.headers.get("Content-Type")?.includes("text/html")) {
          return discover(new Response(request.method === "HEAD" ? null : md.body), true);
        }
      }
      const html = await env.ASSETS.fetch(request);
      return discover(html);
    }
    return env.ASSETS.fetch(request);
  },
};
