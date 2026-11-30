const context = document.modelContext ?? navigator.modelContext;
if (context?.registerTool) {
  const registration = new AbortController();
  addEventListener("pagehide", event => {
    if (!event.persisted) registration.abort();
  });
  async function lookup(path, name, value) {
    const query = new URLSearchParams({ [name]: value });
    const response = await fetch(path + "?" + query);
    return { content: [{ type: "text", text: JSON.stringify(await response.json()) }],
      ...(response.ok ? {} : { isError: true }) };
  }
  const options = { signal: registration.signal };
  context.registerTool({
    name: "search_guides",
    description: "::ILANG\n::ACTION{search: Find public DoorDash guides by keywords.}",
    inputSchema: { type: "object", properties: { q: { type: "string", maxLength: 160 } }, required: ["q"] },
    execute: ({ q }) => lookup("/api/agent/search", "q", q),
  }, options);
  context.registerTool({
    name: "read_guide",
    description: "::ILANG\n::ACTION{read: Read a public guide by ID. Cite the source URL and retain offer qualifiers.}",
    inputSchema: { type: "object", properties: { id: { type: "string", maxLength: 100 } }, required: ["id"] },
    execute: ({ id }) => lookup("/api/agent/read", "id", id),
  }, options);
}
