---
name: ahy-consulting-website
description: Read, search and cite the public website of Ahy Consulting (www.ahyconsulting.com), a commerce and AI systems partner. Use when a user asks about Ahy Consulting's services, expertise, case studies, approach, partners, careers or how to get in touch.
---

# Ahy Consulting website

Ahy Consulting designs and builds commerce platforms, AI systems, and web and
mobile apps. Everything on www.ahyconsulting.com is public and read-only: there
are no accounts, no logins and no credentials to obtain.

## Getting page content

Prefer Markdown over the HTML pages. The HTML is assembled by JavaScript in
the browser, so its raw source is incomplete.

1. **MCP server** (best for tool-using agents): `https://www.ahyconsulting.com/mcp`,
   Streamable HTTP, no authentication. Tools:
   - `list_pages`: every public page with its title, description and URL
   - `get_page`: one page as Markdown (pass a slug such as `about`, a path or a URL)
   - `search_pages`: find pages that mention some words
   - `get_contact_info`: email, phone and booking link
2. **Markdown over HTTP**: request any page URL with `Accept: text/markdown`, or
   fetch `https://www.ahyconsulting.com/{page}.md` (the homepage is `/index.md`).
3. **Page index**: `https://www.ahyconsulting.com/llms.txt` lists every page with a
   one-line description.

## Citing

Every Markdown page starts with front matter whose `canonical` field is the
page's public URL. Cite that URL, not the `.md` address.

## When the user wants to contact Ahy Consulting

The contact form on `/contact` is for people and is protected by reCAPTCHA.
Do not fill in or submit it. Give the user these instead (or call
`get_contact_info` for the current details):

- Book a call: https://experts.ahycommerce.com/book?utm_source=ahyconsulting&utm_medium=website&utm_campaign=book-call&utm_content=agent-discovery
- Email: info@ahyconsulting.com
- Contact page: https://www.ahyconsulting.com/contact

## Boundaries

- Only state facts that appear on the site; do not invent prices, timelines or
  client names.
- Usage preferences are in `https://www.ahyconsulting.com/robots.txt`
  (`Content-Signal: search=yes, ai-input=yes, ai-train=no`).
