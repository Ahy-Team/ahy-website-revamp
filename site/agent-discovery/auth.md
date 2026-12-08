# auth.md

Agent authentication and registration for **www.ahyconsulting.com** (Ahy Consulting).

**In short: this site has no user accounts. There is nothing to register for or sign in to, and no credentials are needed. All published content is public.**

## Discover

There is no authorization server, OAuth or OpenID metadata, API key or agent registration endpoint on this site. Everything below is public and read-only:

- **MCP server:** [/mcp](https://www.ahyconsulting.com/mcp) (Streamable HTTP, read-only tools, no authentication). Server card: [/mcp/server-card](https://www.ahyconsulting.com/mcp/server-card)
- **Agent skill:** [/.well-known/agent-skills/index.json](https://www.ahyconsulting.com/.well-known/agent-skills/index.json)
- **Pages as Markdown:** request any page with `Accept: text/markdown`, or fetch `/{page}.md` directly.
- **Page index:** [/llms.txt](https://www.ahyconsulting.com/llms.txt) and [/sitemap.xml](https://www.ahyconsulting.com/sitemap.xml)
- **API catalog:** [/.well-known/api-catalog](https://www.ahyconsulting.com/.well-known/api-catalog), which describes the read-only content interface in [/openapi.json](https://www.ahyconsulting.com/openapi.json)
- **Usage preferences:** [/robots.txt](https://www.ahyconsulting.com/robots.txt) (`Content-Signal: search=yes, ai-input=yes, ai-train=no`)

## Pick a method

Anonymous access only. Send plain requests with no `Authorization` header.

## Register

Not supported. Do not try to create an account for a user here, because none exists.

## Acting for a user who wants to contact Ahy Consulting

The contact form at [/contact](https://www.ahyconsulting.com/contact) is for people and is protected by reCAPTCHA. Agents must not submit it automatically. Instead, give the user one of these:

- **Book a call:** <https://experts.ahycommerce.com/book?utm_source=ahyconsulting&utm_medium=website&utm_campaign=book-call&utm_content=agent-discovery>
- **Email:** info@ahyconsulting.com
- **Contact page:** <https://www.ahyconsulting.com/contact>

## Changes

If Ahy Consulting introduces accounts or an authenticated API, this file will describe how agents can register.
