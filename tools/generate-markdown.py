#!/usr/bin/env python3
"""
Generate Markdown versions of every public page, for Markdown Negotiation
(Accept: text/markdown).

Why this exists: the HTML we ship is an empty shell. All copy lives in the
partials under site/components/ and is injected client-side by
componentLoader.js, which crawlers never run. This script does at build time
what the browser does at runtime -- resolve each page's data-component
placeholders -- and converts the result to Markdown.

Dependency-free (Python 3 stdlib only). Run from the repo root:

    python3 tools/generate-markdown.py

Output: site/<page>.md for each public page, plus a summary table.
"""

import html
import os
import re
import sys
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
COMPONENTS = os.path.join(SITE, "components")
BASE_URL = "https://www.ahyconsulting.com"

# Pages that are not public content.
EXCLUDE_PAGES = {"404", "oldservices"}

# Site chrome: identical on every page, pure noise in a Markdown body.
CHROME = {"header", "footer", "preloader", "cookieConsent", "rotatingBadge"}

# Elements whose contents are never prose.
SKIP = {"script", "style", "svg", "noscript", "source", "video",
        "canvas", "iframe", "picture", "template", "head"}

# Void elements never get an end tag, so they must never open a skip scope.
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr"}

BLOCK = {"p", "div", "section", "article", "header", "footer", "main",
         "aside", "nav", "ul", "ol", "table", "tr", "figure", "figcaption",
         "blockquote", "br", "hr"}


class ToMarkdown(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip_depth = 0
        self.heading = None
        self.list_stack = []
        self.in_li = False
        self.link = None
        self.link_text = []

    # -- helpers ---------------------------------------------------------
    def emit(self, s):
        if self.link is not None:
            self.link_text.append(s)
        else:
            self.out.append(s)

    def newblock(self):
        if self.out and self.out[-1] != "\n\n":
            self.out.append("\n\n")

    # -- parser hooks ----------------------------------------------------
    def handle_starttag(self, tag, attrs):
        if self.skip_depth or tag in SKIP:
            if tag in SKIP and tag not in VOID:
                self.skip_depth += 1
            return
        a = dict(attrs)

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.newblock()
            self.heading = int(tag[1])
            self.out.append("#" * self.heading + " ")
        elif tag in ("ul", "ol"):
            self.newblock()
            self.list_stack.append(tag)
        elif tag == "li":
            if self.out and not self.out[-1].endswith("\n"):
                self.out.append("\n")
            marker = "- " if (not self.list_stack or self.list_stack[-1] == "ul") else "1. "
            self.out.append("  " * max(0, len(self.list_stack) - 1) + marker)
            self.in_li = True
        elif tag == "a":
            href = (a.get("href") or "").strip()
            # Anchors to "#" are UI affordances, not real links.
            if href and not href.startswith("#") and not href.startswith("javascript:"):
                self.link = href
                self.link_text = []
        elif tag in ("strong", "b"):
            self.emit("**")
        elif tag in ("em", "i"):
            self.emit("*")
        elif tag == "br":
            self.out.append("\n")
        elif tag == "hr":
            self.newblock()
            self.out.append("---")
            self.newblock()
        elif tag == "blockquote":
            self.newblock()
            self.out.append("> ")
        elif tag in BLOCK:
            self.newblock()

    def handle_startendtag(self, tag, attrs):
        # <source />, <img /> etc. -- self-closing, so never open a scope.
        if tag in VOID or tag in SKIP:
            return
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in SKIP and tag not in VOID:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.heading = None
            self.newblock()
        elif tag in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            self.newblock()
        elif tag == "li":
            self.in_li = False
            self.out.append("\n")
        elif tag == "a" and self.link is not None:
            text = re.sub(r"\s+", " ", "".join(self.link_text)).strip()
            href = self.link
            self.link = None
            self.link_text = []
            if text:
                if href.startswith("/"):
                    href = BASE_URL + href
                self.out.append("[%s](%s)" % (text, href))
        elif tag in ("strong", "b"):
            self.emit("**")
        elif tag in ("em", "i"):
            self.emit("*")
        elif tag in BLOCK:
            self.newblock()

    def handle_data(self, data):
        if self.skip_depth:
            return
        text = re.sub(r"\s+", " ", data)
        if not text.strip():
            # Preserve a single separating space between inline runs.
            if self.out and not self.out[-1].endswith((" ", "\n")):
                self.emit(" ")
            return
        self.emit(text)

    def result(self):
        md = "".join(self.out)
        md = re.sub(r"[ \t]+", " ", md)
        md = re.sub(r" *\n *", "\n", md)
        md = re.sub(r"\n{3,}", "\n\n", md)
        # Drop headings left empty by stripped markup.
        md = re.sub(r"(?m)^#{1,6}\s*$\n?", "", md)
        return md.strip()


def resolve(page_html):
    """Replace each data-component placeholder with the partial's markup."""
    missing = []

    def sub(m):
        name = m.group(1)
        if name in CHROME:
            return ""
        path = os.path.join(COMPONENTS, name + ".html")
        if not os.path.exists(path):
            missing.append(name)
            return ""
        with open(path, encoding="utf-8") as fh:
            return "\n" + fh.read() + "\n"

    resolved = re.sub(
        r'<div[^>]*\bdata-component="([^"]+)"[^>]*>\s*</div>',
        sub, page_html)
    return resolved, missing


def meta(page_html):
    t = re.search(r"<title>(.*?)</title>", page_html, re.S | re.I)
    d = re.search(r'<meta\s+name="description"\s+content="(.*?)"',
                  page_html, re.S | re.I)
    clean = lambda s: re.sub(r"\s+", " ", html.unescape(s)).strip() if s else ""
    return clean(t.group(1) if t else ""), clean(d.group(1) if d else "")


def body_of(page_html):
    m = re.search(r"<body[^>]*>(.*)</body>", page_html, re.S | re.I)
    return m.group(1) if m else page_html


# Pages listed under "## Optional" in llms.txt (agents may skip them).
LLMS_OPTIONAL = {"privacy-policy", "terms-of-use"}


def write_llms_txt(index):
    """site/llms.txt: page index for agents (https://llmstxt.org).

    Linked from the Link header, /openapi.json and the API catalog.
    """
    def line(slug, title, desc):
        name = title.split("|")[0].strip() or slug.replace("-", " ").title()
        entry = "- [%s](%s/%s.md)" % (name, BASE_URL, slug)
        return entry + (": " + desc if desc else "")

    main_pages = [i for i in index if i[0] not in LLMS_OPTIONAL]
    optional = [i for i in index if i[0] in LLMS_OPTIONAL]
    # Homepage first, then alphabetical.
    main_pages.sort(key=lambda i: (i[0] != "index", i[0]))

    out = [
        "# Ahy Consulting",
        "",
        "> Commerce and AI systems partner: architecture, engineering and design "
        "of commerce platforms, AI systems, and web and mobile apps.",
        "",
        "Every page is also served as Markdown: request it with "
        "`Accept: text/markdown`, or use the .md links below. No accounts or "
        "authentication exist (see %s/auth.md). Contact: %s/contact"
        % (BASE_URL, BASE_URL),
        "",
        "## Pages",
        "",
    ]
    out += [line(*i) for i in main_pages]
    if optional:
        out += ["", "## Optional", ""] + [line(*i) for i in optional]

    with open(os.path.join(SITE, "llms.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")


def main():
    pages = sorted(
        f[:-5] for f in os.listdir(SITE)
        if f.endswith(".html") and f[:-5] not in EXCLUDE_PAGES
    )

    rows, problems, index = [], [], []
    for slug in pages:
        with open(os.path.join(SITE, slug + ".html"), encoding="utf-8") as fh:
            raw = fh.read()

        title, desc = meta(raw)
        resolved, missing = resolve(body_of(raw))
        if missing:
            problems.append("%s: missing component(s) %s"
                            % (slug, ", ".join(sorted(set(missing)))))

        parser = ToMarkdown()
        parser.feed(resolved)
        body = parser.result()

        # Agents expect a document to open with a title. Many pages carry no
        # <h1> of their own, so fall back to the first segment of <title>.
        if not body.startswith("# "):
            lead = title.split("|")[0].strip() or slug.replace("-", " ").title()
            body = "# %s\n\n%s" % (lead, body)

        canonical = BASE_URL + ("/" if slug == "index" else "/" + slug)
        front = ["---", "title: %s" % title]
        if desc:
            front.append("description: %s" % desc)
        front += ["canonical: %s" % canonical, "---", ""]
        doc = "\n".join(front) + "\n" + body + "\n"

        with open(os.path.join(SITE, slug + ".md"), "w", encoding="utf-8") as fh:
            fh.write(doc)

        headings = len(re.findall(r"(?m)^#{1,6} ", body))
        rows.append((slug, len(body.split()), headings))
        index.append((slug, title, desc))

    write_llms_txt(index)

    width = max(len(r[0]) for r in rows)
    print("%-*s  %6s  %s" % (width, "page", "words", "headings"))
    print("-" * (width + 18))
    thin = 0
    for slug, words, heads in sorted(rows, key=lambda r: r[1]):
        flag = "  <-- THIN" if words < 50 else ""
        if words < 50:
            thin += 1
        print("%-*s  %6d  %8d%s" % (width, slug, words, heads, flag))

    total = sum(r[1] for r in rows)
    print("\n%d pages, %d words total, %d thin (<50 words)" % (len(rows), total, thin))
    for p in problems:
        print("WARNING: %s" % p, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
