#!/usr/bin/env python3
"""
Check every page the way AI crawlers read it: raw HTML, no JavaScript, no CSS.

    python3 tools/check-agent-content.py                        # production
    python3 tools/check-agent-content.py http://127.0.0.1:8789  # local
    python3 tools/check-agent-content.py --html [URL]           # + initial HTML

For every page (one per site/*.md), it checks:
  * each major AI crawler user agent gets HTTP 200 and the same page;
  * the Markdown version has no animation leftovers: runs of single digits
    (preloader reels), "LOADING", glued repeats ("EVERESTEVEREST"),
    statistics stuck at zero ("0 Projects", "0% ..."), placeholder text, or
    the same line twice in a row.

With --html it also checks the initial HTML the same way (not done yet: the
site's HTML is still filled in by JavaScript): no empty component
placeholders, every Markdown heading present, no leftovers. It deliberately
does NOT skip aria-hidden text, because crawlers don't either.

Last line of output: FAILURES=<n>. Exit status 1 if n > 0.
Python 3 stdlib only.
"""

import html
import os
import re
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
CHECK_HTML = "--html" in sys.argv[1:]
BASE = (ARGS[0] if ARGS else "https://www.ahyconsulting.com").rstrip("/")
SITE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site")

CRAWLERS = {
    "GPTBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.2; +https://openai.com/gptbot)",
    "OAI-SearchBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; OAI-SearchBot/1.0; +https://openai.com/searchbot)",
    "ClaudeBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",
    "PerplexityBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)",
}

EMPTY_PLACEHOLDER = re.compile(r'<div[^>]*\bdata-component="[^"]+"[^>]*>\s*</div>')

# (name, pattern) -- applied to the HTML text and to the Markdown.
POLLUTION = [
    ("digit run (animation reel)", re.compile(r"(?:(?<!\S)\d(?:\s+|$)){5,}")),
    ("LOADING text", re.compile(r"\bLOADING\b")),
    ("glued repeat", re.compile(r"\b\w*?([A-Z]{3,})\1\w*\b")),
    ("statistic at zero", re.compile(r"(?<![\w.,#])0\s*\+?\s*%?\s+(?=[A-Z][a-z])")),
    ("placeholder text", re.compile(r"\bPlaceholder (?:Title|subtitle|text)\b|\blorem ipsum\b", re.I)),
]


class Text(HTMLParser):
    """Visible-ish text of a document, one block per line, no CSS applied."""

    SKIP = {"script", "style", "svg", "noscript", "template", "head", "video", "canvas", "iframe"}
    BLOCK = {"p", "div", "section", "article", "header", "footer", "main", "aside", "nav",
             "ul", "ol", "li", "table", "tr", "td", "th", "figure", "figcaption", "blockquote",
             "h1", "h2", "h3", "h4", "h5", "h6", "br", "hr", "a", "button", "label", "span"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def text(self):
        t = "".join(self.parts)
        t = re.sub(r"[ \t\r\f\v ]+", " ", t)
        return re.sub(r"\s*\n\s*", "\n", t).strip()


def get(url, headers):
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # network error
        return 0, str(e)


def norm(s):
    return re.sub(r"\s+", " ", html.unescape(s)).strip().lower()


def pollution(text):
    found = []
    for name, rx in POLLUTION:
        m = rx.search(text)
        if m:
            found.append("%s: %r" % (name, text[max(0, m.start() - 15):m.end() + 25].replace("\n", " ")))
    return found


def check(slug):
    path = "/" if slug == "index" else "/" + slug
    problems = []

    bodies = {}
    for bot, ua in CRAWLERS.items():
        status, body = get(BASE + path, {"User-Agent": ua, "Accept": "text/html"})
        if status != 200:
            problems.append("%s got HTTP %s" % (bot, status))
        bodies[bot] = body
    # Commented-out markup is not content.
    page = re.sub(r"<!--[\s\S]*?-->", "", bodies["GPTBot"])
    if len({len(b) for b in bodies.values()}) > 1:
        problems.append("crawlers got different pages")

    parser = Text()
    parser.feed(page)
    page_text = parser.text()
    if CHECK_HTML:
        if EMPTY_PLACEHOLDER.search(page):
            problems.append("initial HTML has empty component placeholders (not assembled)")
        problems += ["HTML " + p for p in pollution(page_text)]

    status, md = get(BASE + path, {"User-Agent": CRAWLERS["GPTBot"], "Accept": "text/markdown"})
    if status != 200:
        problems.append("Markdown got HTTP %s" % status)
    else:
        body = md.split("---", 2)[-1]  # drop front matter
        problems += ["Markdown " + p for p in pollution(body)]
        empty = re.search(r"(?m)^[ \t]*(?:[-*]|\d+\.)[ \t]*$", body)
        if empty:
            problems.append("Markdown empty list item(s) (bullet with no text)")
        lines = [l.strip() for l in body.splitlines() if l.strip()]
        for a, b in zip(lines, lines[1:]):
            if a == b and len(a) > 3 and not a.startswith(("-", "|", "#")):
                problems.append("Markdown duplicate line: %r" % a[:60])
                break
        # Everything the Markdown calls a heading must be in the initial HTML.
        title = CHECK_HTML and re.search(r"<title>(.*?)</title>", page, re.S | re.I)
        flat = norm(page_text + " " + (title.group(1) if title else ""))
        missing = [h for h in re.findall(r"(?m)^#{1,6} +(.+?)\s*$", body)
                   if norm(re.sub(r"[*_`]", "", h)) not in flat]
        if missing and CHECK_HTML:
            problems.append("initial HTML is missing %d heading(s), e.g. %r" % (len(missing), missing[0][:60]))

    return problems


def main():
    slugs = sorted(f[:-3] for f in os.listdir(SITE) if f.endswith(".md"))
    print("Checking %d pages at %s as %s%s" % (len(slugs), BASE, ", ".join(CRAWLERS),
                                               " (Markdown + HTML)" if CHECK_HTML else " (Markdown)"))
    failures = 0
    for slug in slugs:
        problems = check(slug)
        if problems:
            failures += 1
            print("  FAIL  %s" % slug)
            for p in problems:
                print("          - " + p)
        else:
            print("  ok    %s" % slug)
    print("FAILURES=%d" % failures)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
