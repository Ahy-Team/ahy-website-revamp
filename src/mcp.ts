// -----------------------------
// READ-ONLY MCP SERVER (Cloudflare Agent Readiness, Level 3)
// -----------------------------
// Model Context Protocol over Streamable HTTP, served at /mcp:
//   https://modelcontextprotocol.io/specification/2025-11-25/basic/transports
//
// Deliberately minimal:
//   * stateless: no sessions, no SSE stream, every POST answered with one
//     JSON response (GET/DELETE -> 405, as the spec allows);
//   * read-only: the tools only read the generated .md files and
//     agent-discovery/pages.json through env.ASSETS. Nothing is written,
//     nothing outside the site is contacted, no form is ever submitted;
//   * no authentication, because everything it returns is already public.
//
// Page list and Markdown come from tools/generate-markdown.py, so the server
// is always in step with what Markdown negotiation serves.

const PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26"];

const SERVER_INFO = {
  name: "ahy-consulting-website",
  title: "Ahy Consulting website",
  version: "1.0.0",
  websiteUrl: "https://www.ahyconsulting.com/",
};

const INSTRUCTIONS =
  "Read-only access to the public website of Ahy Consulting, a commerce and AI " +
  "systems partner. Call list_pages to see what exists, get_page to read a page " +
  "as Markdown, search_pages to find pages by keyword, and get_contact_info for " +
  "how to reach the team. Cite each page's canonical URL. Never submit the " +
  "website's contact form on a user's behalf; give them the contact details instead.";

// Browsers send Origin; server-side MCP clients usually don't. Browser
// requests are only accepted from the site itself (e.g. Cloudflare's WebMCP
// bridge) -- the spec requires Origin validation against DNS rebinding.
const SITE_HOSTS = new Set(["www.ahyconsulting.com", "ahyconsulting.com", "preprod.ahyconsulting.com"]);

const MAX_BODY = 64 * 1024;

const READ_ONLY = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };

const TOOLS = [
  {
    name: "list_pages",
    title: "List pages",
    description: "List every public page of www.ahyconsulting.com with its slug, title, one-line description and URL.",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
    annotations: READ_ONLY,
  },
  {
    name: "get_page",
    title: "Get page",
    description:
      "Return one page of www.ahyconsulting.com as Markdown, with front matter giving its title, " +
      "description and canonical URL. Accepts a slug from list_pages (e.g. \"about\"), a path " +
      "(\"/about\") or a full URL. Use \"index\" or \"/\" for the homepage.",
    inputSchema: {
      type: "object",
      properties: { page: { type: "string", description: "Slug, path or URL of the page", maxLength: 300 } },
      required: ["page"],
      additionalProperties: false,
    },
    annotations: READ_ONLY,
  },
  {
    name: "search_pages",
    title: "Search pages",
    description:
      "Find pages of www.ahyconsulting.com whose text contains all the given words (case-insensitive). " +
      "Returns the best matches with a short excerpt each; read a page in full with get_page.",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "Words to look for, e.g. \"hyva checkout\"", minLength: 1, maxLength: 200 },
        limit: { type: "integer", description: "Maximum results (1-10, default 5)", minimum: 1, maximum: 10 },
      },
      required: ["query"],
      additionalProperties: false,
    },
    annotations: READ_ONLY,
  },
  {
    name: "get_contact_info",
    title: "Get contact info",
    description:
      "How to contact Ahy Consulting: email, phone, call-booking link and contact page, taken from the " +
      "live contact page. The website's contact form is for people only; do not submit it.",
    inputSchema: { type: "object", properties: {}, additionalProperties: false },
    annotations: READ_ONLY,
  },
];

type Page = { slug: string; title: string; description: string; url: string; markdown: string };
type Json = Record<string, any>;

class ToolError extends Error {}

// ---- helpers ---------------------------------------------------------------

const asset = async (env: any, origin: string, path: string): Promise<Response> =>
  env.ASSETS.fetch(new URL(path, origin).toString());

async function loadPages(env: any, origin: string): Promise<Page[]> {
  const res = await asset(env, origin, "/agent-discovery/pages.json");
  if (!res.ok) throw new ToolError("The page list is unavailable right now.");
  return ((await res.json()) as { pages: Page[] }).pages;
}

async function loadMarkdown(env: any, origin: string, slug: string): Promise<string> {
  const res = await asset(env, origin, `/${slug}.md`);
  if (!res.ok) throw new ToolError(`Page "${slug}" is unavailable right now.`);
  return res.text();
}

// "about", "/about", "/about/", "about.md", "https://www.ahyconsulting.com/about" -> "about"
function toSlug(input: string): string {
  let s = input.trim();
  try {
    const u = new URL(s);
    if (SITE_HOSTS.has(u.hostname)) s = u.pathname;
  } catch {
    // not a URL
  }
  s = s.replace(/[?#].*$/, "").replace(/^\/+|\/+$/g, "").replace(/\.(md|html)$/i, "");
  return s === "" ? "index" : s.toLowerCase();
}

// Case- and accent-insensitive ("Hyvä" matches "hyva"). Folds one UTF-16
// unit at a time so the result has the same length as the input.
const fold = (s: string) => s.replace(/[^\u0000-\u007f]/g, (c) => c.normalize("NFD")[0]).toLowerCase();

const text = (t: string, isError = false) => ({ content: [{ type: "text", text: t }], ...(isError ? { isError } : {}) });

// ---- tools -----------------------------------------------------------------

async function callTool(name: string, args: Json, env: any, origin: string) {
  if (name === "list_pages") {
    const pages = await loadPages(env, origin);
    const lines = pages.map((p) => `- **${p.title}** (slug \`${p.slug}\`): ${p.url}${p.description ? `\n  ${p.description}` : ""}`);
    return text(`${pages.length} public pages on www.ahyconsulting.com:\n\n${lines.join("\n")}`);
  }

  if (name === "get_page") {
    if (typeof args.page !== "string" || !args.page.trim()) throw new ToolError('"page" must be a non-empty string.');
    const slug = toSlug(args.page);
    const pages = await loadPages(env, origin);
    if (!pages.some((p) => p.slug === slug)) {
      throw new ToolError(`No public page "${slug}". Call list_pages for the valid slugs.`);
    }
    return text(await loadMarkdown(env, origin, slug));
  }

  if (name === "search_pages") {
    if (typeof args.query !== "string" || !args.query.trim()) throw new ToolError('"query" must be a non-empty string.');
    const words = fold(args.query).split(/\s+/).filter(Boolean).slice(0, 10);
    const limit = Math.min(10, Math.max(1, Number.isInteger(args.limit) ? args.limit : 5));
    const pages = await loadPages(env, origin);
    // One asset fetch per page (28 today). The Workers Free plan allows 50
    // subrequests per request: past ~45 pages, search a prebuilt index instead.
    const docs = await Promise.all(pages.map(async (p) => ({ p, md: await loadMarkdown(env, origin, p.slug).catch(() => "") })));
    const hits = docs
      .map(({ p, md }) => {
        const body = md.replace(/^---[\s\S]*?\n---\n/, "");
        const lower = fold(body); // same length as body, so indexes line up
        const all = fold(`${p.title} ${p.description}`) + " " + lower;
        if (!words.every((w) => all.includes(w))) return null;
        const score = words.reduce((n, w) => n + all.split(w).length - 1, 0);
        const at = Math.max(0, lower.indexOf(words[0]));
        const excerpt = body.slice(Math.max(0, at - 120), at + 200).replace(/\s+/g, " ").trim();
        return { p, score, excerpt };
      })
      .filter((h): h is { p: Page; score: number; excerpt: string } => h !== null)
      .sort((a, b) => b.score - a.score)
      .slice(0, limit);
    if (!hits.length) return text(`No page contains all of: ${words.join(", ")}. Try fewer or different words.`);
    return text(hits.map((h) => `- **${h.p.title}** (slug \`${h.p.slug}\`): ${h.p.url}\n  …${h.excerpt}…`).join("\n"));
  }

  if (name === "get_contact_info") {
    const md = await loadMarkdown(env, origin, "contact");
    const uniq = (xs: string[]) => [...new Set(xs)];
    const emails = uniq([...md.matchAll(/\(mailto:([^)\s]+)\)/g)].map((m) => m[1]));
    const phones = uniq([...md.matchAll(/\[([^\]]+)\]\(tel:([^)\s]+)\)/g)].map((m) => `${m[1]} (${m[2]})`));
    const booking = uniq([...md.matchAll(/\((https:\/\/experts\.ahycommerce\.com\/book[^)\s]*)\)/g)].map((m) => m[1]));
    const out = ["Contact Ahy Consulting:", ""];
    if (booking.length) out.push(`- Book a call: ${booking.join(", ")}`);
    if (emails.length) out.push(`- Email: ${emails.join(", ")}`);
    if (phones.length) out.push(`- Phone: ${phones.join(", ")}`);
    out.push(
      "- Contact page: https://www.ahyconsulting.com/contact",
      "",
      "The contact form on that page is for people and is protected by reCAPTCHA. " +
        "Do not submit it on the user's behalf; give them these details instead.",
    );
    return text(out.join("\n"));
  }

  return null; // unknown tool
}

// ---- JSON-RPC / transport ----------------------------------------------------

const rpcResult = (id: unknown, result: unknown) => ({ jsonrpc: "2.0", id, result });
const rpcError = (id: unknown, code: number, message: string) => ({ jsonrpc: "2.0", id, error: { code, message } });

function reply(body: unknown, status = 200, extra: Record<string, string> = {}): Response {
  return new Response(body === null ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...extra },
  });
}

function originAllowed(request: Request, url: URL): boolean {
  const origin = request.headers.get("Origin");
  if (!origin) return true;
  try {
    const o = new URL(origin);
    return o.origin === url.origin || (o.protocol === "https:" && SITE_HOSTS.has(o.hostname));
  } catch {
    return false;
  }
}

export async function handleMcp(request: Request, env: any): Promise<Response> {
  const url = new URL(request.url);

  if (!originAllowed(request, url)) {
    return reply(rpcError(null, -32600, "Origin not allowed"), 403);
  }
  if (request.method !== "POST") {
    // No server-initiated SSE stream and no sessions to delete.
    return reply(rpcError(null, -32600, "Use POST (stateless Streamable HTTP; no SSE stream)"), 405, { Allow: "POST" });
  }

  const version = request.headers.get("MCP-Protocol-Version");
  if (version && !PROTOCOL_VERSIONS.includes(version)) {
    return reply(rpcError(null, -32600, `Unsupported MCP-Protocol-Version; supported: ${PROTOCOL_VERSIONS.join(", ")}`), 400);
  }

  const raw = await request.text();
  if (raw.length > MAX_BODY) return reply(rpcError(null, -32600, "Request too large"), 413);

  let msg: any;
  try {
    msg = JSON.parse(raw);
  } catch {
    return reply(rpcError(null, -32700, "Parse error"), 400);
  }
  if (Array.isArray(msg) || !msg || typeof msg !== "object" || msg.jsonrpc !== "2.0") {
    return reply(rpcError(null, -32600, "Invalid Request: send a single JSON-RPC 2.0 message"), 400);
  }

  // Notifications (no id) and client responses need no answer.
  if (typeof msg.method !== "string" || !("id" in msg)) {
    return reply(null, 202);
  }

  const { id, method } = msg;
  const params: Json = msg.params && typeof msg.params === "object" ? msg.params : {};

  try {
    switch (method) {
      case "initialize": {
        const asked = params.protocolVersion;
        return reply(
          rpcResult(id, {
            protocolVersion: PROTOCOL_VERSIONS.includes(asked) ? asked : PROTOCOL_VERSIONS[0],
            capabilities: { tools: { listChanged: false } },
            serverInfo: SERVER_INFO,
            instructions: INSTRUCTIONS,
          }),
        );
      }
      case "ping":
        return reply(rpcResult(id, {}));
      case "tools/list":
        return reply(rpcResult(id, { tools: TOOLS }));
      case "tools/call": {
        const args = params.arguments && typeof params.arguments === "object" ? params.arguments : {};
        try {
          const result = await callTool(String(params.name), args, env, url.origin);
          if (result === null) return reply(rpcError(id, -32602, `Unknown tool: ${params.name}`));
          return reply(rpcResult(id, result));
        } catch (e) {
          // Tool-level failures are reported to the model, not as protocol errors.
          if (e instanceof ToolError) return reply(rpcResult(id, text(e.message, true)));
          throw e;
        }
      }
      default:
        return reply(rpcError(id, -32601, `Method not found: ${method}`));
    }
  } catch {
    return reply(rpcError(id, -32603, "Internal error"));
  }
}
