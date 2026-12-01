export default {
  async fetch(request: Request, env: any): Promise<Response> {
    const url = new URL(request.url);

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