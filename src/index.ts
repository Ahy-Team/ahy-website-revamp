import { handleMcp } from "./mcp";

// -----------------------------
// AGENT DISCOVERY (Cloudflare Agent Readiness, Levels 2 and 3)
// -----------------------------
// Public URL -> [source file under site/, Content-Type]. Served by the Worker
// rather than as plain assets because:
//   * /.well-known/api-catalog has no extension, so the asset router can't
//     give it the RFC 9727 media type;
//   * a site/auth.md would also be picked up by Markdown negotiation as the
//     (non-existent) page /auth;
//   * the asset router can't serve /.well-known/* or the media types below.
const SKILLS = "/agent-discovery/agent-skills";
const SERVER_CARD = "/agent-discovery/mcp-server-card.json";
const DISCOVERY: Record<string, [string, string]> = {
  "/.well-known/api-catalog": [
    "/agent-discovery/api-catalog.json",
    'application/linkset+json; profile="https://www.rfc-editor.org/info/rfc9727"',
  ],
  "/auth.md": ["/agent-discovery/auth.md", "text/markdown; charset=utf-8"],
  // Agent Skills discovery (index.json is written by tools/generate-markdown.py).
  "/.well-known/agent-skills/index.json": [`${SKILLS}/index.json`, "application/json"],
  "/.well-known/agent-skills/ahy-consulting-website/SKILL.md": [
    `${SKILLS}/ahy-consulting-website/SKILL.md`,
    "text/markdown; charset=utf-8",
  ],
  // MCP Server Card: /mcp/server-card is the location the current spec
  // (SEP-2127) recommends; /.well-known/mcp/server-card.json is the earlier
  // draft's location, which Cloudflare's Agent Readiness scanner checks.
  "/mcp/server-card": [SERVER_CARD, "application/mcp-server-card+json"],
  "/.well-known/mcp/server-card.json": [SERVER_CARD, "application/json"],
};

// Pages with no generated .md (keep in sync with EXCLUDE_PAGES in
// tools/generate-markdown.py).
const NO_MARKDOWN = new Set(["/404", "/oldservices"]);

// Cloudflare serves .txt, .md and .xml files without a charset, so browsers
// (and agents that trust the header) fall back to Windows-1252 and garble
// UTF-8: "—" shows as "â€”", "Hyvä" as "HyvÃ¤". Every file here is UTF-8.
function withUtf8(res: Response): Response {
  const type = res.headers.get("Content-Type") || "";
  if (!/^(text\/(plain|markdown|xml)|application\/xml)\b/i.test(type) || /charset=/i.test(type)) {
    return res;
  }
  const out = new Response(res.body, res);
  out.headers.set("Content-Type", `${type}; charset=utf-8`);
  return out;
}

// RFC 8288 Link header for HTML pages: points agents at the machine-readable
// resources (API catalog, OpenAPI, page index, this page's Markdown).
function agentLinks(url: URL): string {
  const o = url.origin;
  const page = url.pathname === "/" ? "/index" : url.pathname.replace(/\/+$/, "");
  const links = [
    `<${o}/.well-known/api-catalog>; rel="api-catalog"`,
    `<${o}/openapi.json>; rel="service-desc"; type="application/vnd.oai.openapi+json"`,
    `<${o}/llms.txt>; rel="describedby"; type="text/plain"`,
  ];
  if (!NO_MARKDOWN.has(page)) {
    links.push(`<${o}${page}.md>; rel="alternate"; type="text/markdown"`);
  }
  return links.join(", ");
}

export default {
  async fetch(request: Request, env: any): Promise<Response> {
    const url = new URL(request.url);

    const discovery = DISCOVERY[url.pathname];
    if (discovery && (request.method === "GET" || request.method === "HEAD")) {
      const src = await env.ASSETS.fetch(new URL(discovery[0], url.origin).toString());
      if (src.ok) {
        const headers = new Headers(src.headers);
        headers.set("Content-Type", discovery[1]);
        headers.set("Access-Control-Allow-Origin", "*");
        headers.set("Access-Control-Expose-Headers", "ETag");
        headers.set("Link", `<${url.origin}/.well-known/api-catalog>; rel="api-catalog"`);
        return new Response(request.method === "HEAD" ? null : src.body, { status: 200, headers });
      }
    }

    // Read-only MCP server (src/mcp.ts).
    if (url.pathname === "/mcp") {
      return handleMcp(request, env);
    }

    const isPreprod = url.hostname === "preprod.ahyconsulting.com";

    // -----------------------------
    // HTTP BASIC AUTH FOR PREPROD
    // -----------------------------
    /* if (isPreprod) {
      const authHeader = request.headers.get("Authorization");

      if (!authHeader || !authHeader.startsWith("Basic ")) {
        return new Response("Authentication required", {
          status: 401,
          headers: {
            "WWW-Authenticate": 'Basic realm="Preprod AHY Consulting"',
          },
        });
      }

      const base64Credentials = authHeader.replace("Basic ", "");
      const decoded = atob(base64Credentials);
      const [user, pass] = decoded.split(":");

      if (
        user !== env.PREPROD_AUTH_USER ||
        pass !== env.PREPROD_AUTH_PASS
      ) {
        return new Response("Invalid credentials", {
          status: 401,
          headers: {
            "WWW-Authenticate": 'Basic realm="Preprod AHY Consulting"',
          },
        });
      }
    } */

    // -----------------------------
    // MARKDOWN NEGOTIATION (Accept: text/markdown)
    // -----------------------------
    // Agents that ask for Markdown get the pre-generated .md for the page
    // (see tools/generate-markdown.py). Browsers never send this Accept
    // value, so ordinary visitors are unaffected.
    //
    // This block FAILS OPEN by design: any miss, any throw, and we fall
    // straight through to the normal HTML path below. It can add a response,
    // never remove one.
    try {
      const accept = request.headers.get("Accept") || "";
      const wantsMarkdown = /(^|[,\s])text\/markdown\b/i.test(accept);

      if (wantsMarkdown && request.method === "GET" && !url.pathname.includes(".")) {
        const slug = url.pathname === "/" ? "/index" : url.pathname.replace(/\/+$/, "");
        const mdRes = await env.ASSETS.fetch(
          new URL(slug + ".md", url.origin).toString()
        );

        if (mdRes.ok) {
          const headers = new Headers(mdRes.headers);
          headers.set("Content-Type", "text/markdown; charset=utf-8");
          // Caches must keep the HTML and Markdown variants apart.
          headers.set("Vary", "Accept");
          headers.set("Link", `<${url.origin}${url.pathname}>; rel="canonical"`);
          return new Response(mdRes.body, { status: 200, headers });
        }
      }
    } catch {
      // Deliberately silent — fall through to HTML.
    }

    // -----------------------------
    // RANGE REQUESTS FOR /audio/* (iOS/mobile playback)
    // -----------------------------
    // env.ASSETS.fetch() never answers Range requests with 206 -- it always
    // returns the full file with 200, no matter the Range header. Desktop
    // browsers tolerate that and play anyway; mobile browsers (notably iOS
    // Safari) refuse to play audio/video unless the server answers Range
    // requests with real 206 Partial Content. This builds that response by
    // hand: fetch the full asset, slice out the requested bytes, return 206.
    // Single range only (what every real audio/video player sends); a
    // multi-range request falls through to the normal 200 path below.
    if (url.pathname.startsWith("/audio/")) {
      const rangeHeader = request.headers.get("Range");
      if (rangeHeader) {
        const fullReq = new Request(request, { headers: new Headers(request.headers) });
        fullReq.headers.delete("Range");
        const fullRes = await env.ASSETS.fetch(fullReq);

        if (fullRes.ok) {
          const match = /^bytes=(\d*)-(\d*)$/.exec(rangeHeader.trim());
          const buf = await fullRes.arrayBuffer();
          const size = buf.byteLength;

          if (match && (match[1] !== "" || match[2] !== "")) {
            let start = match[1] === "" ? NaN : parseInt(match[1], 10);
            let end = match[2] === "" ? NaN : parseInt(match[2], 10);
            if (Number.isNaN(start)) {
              // "bytes=-N" means the last N bytes.
              start = Math.max(0, size - end);
              end = size - 1;
            } else if (Number.isNaN(end)) {
              end = size - 1;
            }

            if (start <= end && start < size) {
              end = Math.min(end, size - 1);
              const slice = buf.slice(start, end + 1);
              const headers = new Headers(fullRes.headers);
              headers.set("Content-Range", `bytes ${start}-${end}/${size}`);
              headers.set("Content-Length", String(slice.byteLength));
              headers.set("Accept-Ranges", "bytes");
              return new Response(slice, { status: 206, headers });
            }

            // Range not satisfiable.
            const headers = new Headers(fullRes.headers);
            headers.set("Content-Range", `bytes */${size}`);
            return new Response(null, { status: 416, headers });
          }
        }
      }
    }

    // -----------------------------
    // STATIC ASSET HANDLING
    // -----------------------------

    // 1) Try exact match first
    let res = await env.ASSETS.fetch(request);
    if (res.status !== 404) {
      // Force browser caching for videos
      if (url.pathname.endsWith(".mp4")) {
        res = new Response(res.body, res);
        res.headers.set(
          "Cache-Control",
          "public, max-age=31536000, immutable"
        );
      } else if ((res.headers.get("Content-Type") || "").includes("text/html")) {
        // This URL can also answer in Markdown, so caches must key on Accept.
        res = new Response(res.body, res);
        res.headers.set("Vary", "Accept");
        res.headers.set("Link", agentLinks(url));
      } else {
        res = withUtf8(res); // robots.txt, llms.txt, sitemap.xml, *.md
      }
      return res;
    }

    // 2) Try ".html" fallback
    const looksLikeFile = url.pathname.includes(".");
    if (!looksLikeFile) {
      const htmlReq = new Request(
        new URL(url.pathname + ".html", url.origin),
        request
      );
      res = await env.ASSETS.fetch(htmlReq);
      if (res.status !== 404) {
        // Same URL can return HTML or Markdown depending on Accept, so
        // caches must be told to key on it.
        res = new Response(res.body, res);
        res.headers.set("Vary", "Accept");
        res.headers.set("Link", agentLinks(url));
        return res;
      }
    }

    // 3) Serve custom 404.html
    // Request "/404", not "/404.html": the asset router strips the .html
    // extension with a 307, and following that redirect here would hand the
    // visitor an empty body.
    const notFoundReq = new Request(new URL("/404", url.origin), request);
    const notFound = await env.ASSETS.fetch(notFoundReq);

    return new Response(notFound.body, {
      status: 404,
      headers: notFound.headers,
    });
  },
};