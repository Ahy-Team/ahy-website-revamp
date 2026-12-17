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

Output: site/<page>.md for each public page, plus a summary table. Also
writes the agent-discovery files derived from them: site/llms.txt,
site/agent-discovery/pages.json (page list for the MCP server in
src/mcp.ts) and site/agent-discovery/agent-skills/index.json (Agent Skills
index; its digests must match the SKILL.md files byte for byte).
"""

import hashlib
import html
import json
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

# Decoration that exists only for an animation. It repeats or garbles the
# real content, so the Markdown leaves it out (the site itself is untouched).
DECOR_IDS = {
    "preloader",                # index.html loading screen: "LOADING 0 1 2 ... 9 %"
}
DECOR_CLASSES = {
    "featuredWork-marquee",     # featured-work.html: case-study name x4 for the scrolling banner
    "video-container-desktop",  # hero.html: desktop copy of the mobile showreel ("PRO Showreel" twice)
}

# Elements whose contents are never prose.
SKIP = {"script", "style", "svg", "noscript", "source", "video",
        "canvas", "iframe", "template", "head"}

# Image alt text that says nothing about the content ("random", "image").
JUNK_ALT = re.compile(r"^\W*(random|image|img|icon|logo|photo|picture|placeholder|frame \d+"
                      r"|double quotes|tick|star|arrow.*|radio)?\W*$"
                      r"|\b(image|img)\b", re.I)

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
        # Open tags inside a skipped region (SKIP elements, decoration, and
        # anything marked aria-hidden="true"). A stack, not a counter, so
        # unclosed tags inside the region can't end it early or late.
        self.skip_stack = []
        self.heading = None
        self.list_stack = []
        # One entry per open <li>: where its content starts in self.out, and
        # the alt text of images in it (a logo strip has no other text).
        self.li_stack = []
        self.link = None
        self.link_text = []
        self.link_default = ""

    # -- helpers ---------------------------------------------------------
    def emit(self, s):
        if self.link is not None:
            self.link_text.append(s)
        else:
            self.out.append(s)

    def newblock(self):
        # Inside a link, block boundaries become spaces; otherwise
        # "<div>EVEREST</div><div>OUTDOOR</div>" reads "EVERESTOUTDOOR".
        if self.link is not None:
            if self.link_text and not self.link_text[-1].endswith(" "):
                self.link_text.append(" ")
            return
        # A block at the very start of a list item stays on the bullet's
        # line ("- text", not "-" then a blank line then "text").
        if self.li_stack and len(self.out) == self.li_stack[-1]["start"]:
            return
        if self.out and self.out[-1] != "\n\n":
            self.out.append("\n\n")

    # -- parser hooks ----------------------------------------------------
    def handle_starttag(self, tag, attrs):
        if self.skip_stack:
            if tag not in VOID:
                self.skip_stack.append(tag)
            return
        a = dict(attrs)
        decor = a.get("id") in DECOR_IDS or DECOR_CLASSES & set((a.get("class") or "").split())
        if tag in SKIP or decor or (a.get("aria-hidden") or "").lower() == "true":
            if tag not in VOID:
                self.skip_stack.append(tag)
            return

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
            self.li_stack.append({"start": len(self.out), "alts": []})
        elif tag == "img":
            alt = re.sub(r"\s+", " ", a.get("alt") or "").strip()
            if self.li_stack and alt and not JUNK_ALT.search(alt):
                self.li_stack[-1]["alts"].append(alt)
        elif tag == "a":
            href = (a.get("href") or "").strip()
            # Anchors to "#" are UI affordances, not real links.
            if href and not href.startswith("#") and not href.startswith("javascript:"):
                self.link = href
                self.link_text = []
                # Buttons whose label is drawn by JavaScript keep it here.
                self.link_default = a.get("data-default") or ""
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
        elif tag in ("td", "th"):
            # Adjacent cells with no whitespace between their tags in the
            # source ("<th>A</th><th>B</th>") would otherwise run together
            # ("AB"); a plain space keeps cells readable without a full
            # Markdown table renderer for the site's one table.
            if self.out and not self.out[-1].endswith((" ", "\n")):
                self.emit(" ")
        elif tag in BLOCK:
            self.newblock()

    def handle_startendtag(self, tag, attrs):
        # <source />, <img /> etc. -- self-closing, so never open a scope.
        if tag == "img":
            self.handle_starttag(tag, attrs)  # only records alt text
            return
        if tag in VOID or tag in SKIP:
            return
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.skip_stack:
            if tag in self.skip_stack:
                while self.skip_stack.pop() != tag:
                    pass
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.heading = None
            self.newblock()
        elif tag in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            self.newblock()
        elif tag == "li" and self.li_stack:
            item = self.li_stack.pop()
            if not "".join(self.out[item["start"]:]).strip():
                if item["alts"]:
                    # Image-only item (e.g. a technology logo): use its alt.
                    self.out.append(", ".join(dict.fromkeys(item["alts"])))
                else:
                    # Nothing readable at all: drop the bare bullet.
                    del self.out[item["start"] - 1:]
                    return
            self.out.append("\n")
        elif tag == "a" and self.link is not None:
            text = re.sub(r"\s+", " ", "".join(self.link_text)).strip() or self.link_default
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
        if self.skip_stack:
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


def _read(rel):
    try:
        with open(os.path.join(SITE, rel), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def fill_stats(name, markup):
    """Write the real figures into counters the HTML starts at 0.

    The site shows each figure by animating a 0 up to it, so the Markdown
    takes the figures from the same scripts (no second copy to keep in sync):
      aboutUs.js              #counterN .count targets; counter2 = years since
                              FOUNDING_YEAR
      numberSpeaksSection.js  .stat-number-value -> its data-target; #years-counter
                              is static text, not counted
      research-*.js           .number -> the skill bar's data-percent
    A figure that can't be found is left as is (the checker then flags it).
    """
    if name == "aboutUs":
        # counter2 (founding year) is static text in the markup already, not
        # animated/counted -- nothing to inject for it here.
        js = _read("js/components/aboutUs.js")
        targets = dict(re.findall(r'id:\s*"#(counter\d) \.count",\s*target:\s*(\d+)', js))
        for cid, value in targets.items():
            markup = re.sub(r'(id="%s"[\s\S]*?<span class="count">)\d*(</span>)' % cid,
                            lambda m: m.group(1) + value + m.group(2), markup, count=1)
    elif name == "numberSpeaksSection":
        # #years-counter's number is static text already, not animated.
        markup = re.sub(r'(<span class="stat-number-value" data-target="(\d+)">)\d*(</span>)',
                        lambda m: m.group(1) + m.group(2) + m.group(3), markup)
    elif name in ("research-innovation-third-fold", "research-lab-slider-section"):
        markup = re.sub(r'(data-percent="(\d+)">[\s\S]*?<span class="number">)\d*(</span>)',
                        lambda m: m.group(1) + m.group(2) + m.group(3), markup)
    return markup


# Section text the browser loads from JSON, keyed by <body data-page>.
# Mirrors heroSection.js and contactUsSection.js, including their "hyva"
# fallback, so the Markdown has the text visitors see (not "Placeholder Title").
JSON_TEXT = {
    "heroSection": ("js/components/hero/hero-section.json", [
        (r'(<h1 id="service-hero-text"[^>]*>)[\s\S]*?(</h1>)', "title", "html"),
        (r'(<p id="hero-subtext"[^>]*>)[\s\S]*?(</p>)', "subtitle", "html"),
    ]),
    "contactUsSection": ("js/components/contact/contact-section.json", [
        (r'(<h2 id="contact-title"[^>]*>)[\s\S]*?(</h2>)', "title", "html"),
        (r'(<p class="contact-sub"[^>]*>)[\s\S]*?(</p>)', "subtitle", "text"),
    ]),
}

# faq.js builds the whole accordion (questions + answers) from this file,
# keyed by <body data-page>, via fetch() -- so without JS there's no
# fallback at all, not even placeholder text. Mirrors JSON_TEXT above, but
# needs its own function since it renders a variable-length list into two
# containers instead of filling one fixed placeholder.
FAQ_JSON = "js/components/faq/faq.json"


def fill_faq(name, markup, key):
    if name != "faq":
        return markup
    try:
        with open(os.path.join(SITE, FAQ_JSON), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return markup
    items = data.get(key) or data.get("hyva") or []
    if not items:
        return markup

    # The handoff package's rebuilt/new pages (tasks 01, 05, 06, 07) all use
    # one <h2> "Questions people ask" with each question as <h3> underneath,
    # not its own <h2> -- unlike every other page's FAQ, which keeps the
    # shared default. Mirrored in faq.js.
    REBUILT_FAQ_PAGES = {"hyva", "branding", "us-clients", "what-is-ahy"}
    heading_tag = "h3" if key in REBUILT_FAQ_PAGES else "h2"
    if key in REBUILT_FAQ_PAGES:
        markup = re.sub(r'(<h2 class="faq-section-title">)[^<]*(</h2>)',
                        r"\1Questions people ask\2", markup, count=1)

    nav_items, content_items = [], []
    for i, item in enumerate(items):
        active = " active" if i == 0 else ""
        title = html.escape(item.get("title", ""))
        nav_items.append(
            '<div class="faq-accordion-item%s">'
            '<div class="faq-accordion-title"><span>%s</span>'
            '<div class="faq-accordion-icon"></div></div></div>' % (active, title)
        )
        content_title = html.escape(item.get("contentTitle", ""))
        content_items.append(
            '<div class="faq-accordion-content%s">'
            '<%s class="faq-content-title">%s</%s>'
            '<div class="faq-content-text">%s</div></div>'
            % (active, heading_tag, content_title, heading_tag, item.get("content", ""))
        )

    markup = re.sub(
        r'(<div class="faq-hover-background">[\s\S]*?</div>\s*)(</div>)',
        lambda m: m.group(1) + "".join(nav_items) + m.group(2),
        markup, count=1,
    )
    markup = re.sub(
        r'<div class="faq-accordion-content-container"></div>',
        '<div class="faq-accordion-content-container">' + "".join(content_items) + "</div>",
        markup, count=1,
    )
    return markup


def page_key(page_html):
    m = re.search(r'<body[^>]*\sdata-page="([^"]*)"', page_html, re.I)
    return (m.group(1) if m else "") or "hyva"


def fill_json_text(name, markup, key):
    if name not in JSON_TEXT:
        return markup
    path, fields = JSON_TEXT[name]
    try:
        with open(os.path.join(SITE, path), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return markup
    entry = data.get(key) or data.get("hyva")
    if not entry:
        return markup
    for rx, field, kind in fields:
        value = entry.get(field)
        if not isinstance(value, str):
            continue
        inner = value if kind == "html" else html.escape(value)
        markup = re.sub(rx, lambda m: m.group(1) + inner + m.group(2), markup, count=1)
    return markup


def resolve(page_html, key="hyva", keep_chrome=False, wrap=False):
    """Replace each data-component placeholder with the partial's markup.

    Placeholders inside HTML comments are left alone: they're switched off.
    CHROME (header/footer/preloader/...) is dropped by default -- it's
    noise in a Markdown body -- but kept when building the real page
    (keep_chrome=True), since that's where the nav links live.

    wrap=True keeps the placeholder <div> itself (the other 27 pages' own
    loaders do `placeholder.innerHTML = html`, so the element must still be
    there for them to find and populate -- or, once built, to skip). The
    div is marked data-built so the loader can tell "already rendered" from
    "still needs fetching" by that attribute alone, without needing to know
    which page it's on. The homepage (wrap=False) instead replaces the
    whole placeholder with the component's markup directly, matching its
    own loader, which never expected a wrapper to begin with.
    """
    missing = []
    found = []

    def sub(m):
        name = m.group(2)
        found.append(name)
        if wrap:
            path = os.path.join(COMPONENTS, name + ".html")
            if not os.path.exists(path):
                missing.append(name)
                return m.group(0)
            with open(path, encoding="utf-8") as fh:
                inner = fill_stats(name, fill_json_text(name, fill_faq(name, fh.read(), key), key))
            return m.group(1) + " data-built>\n" + inner + "\n</div>"
        if name in CHROME and not keep_chrome:
            return ""
        path = os.path.join(COMPONENTS, name + ".html")
        if not os.path.exists(path):
            missing.append(name)
            return ""
        with open(path, encoding="utf-8") as fh:
            return "\n" + fill_stats(name, fill_json_text(name, fill_faq(name, fh.read(), key), key)) + "\n"

    segments = re.split(r"(<!--[\s\S]*?-->)", page_html)
    resolved = "".join(
        seg if i % 2 else re.sub(
            r'(<div[^>]*\bdata-component="([^"]+)"[^>]*?)\s*>\s*</div>', sub, seg)
        for i, seg in enumerate(segments))
    return resolved, missing, found


# Pages built from a hand-authored template, resolved into a static HTML
# file at build time. The homepage is special-cased by name; every other
# page is discovered automatically from its own *.template.html file.
BUILT_PAGES = {"index": "index.template.html"}
BUILT_PAGES.update({
    f[: -len(".template.html")]: f
    for f in sorted(os.listdir(SITE))
    if f.endswith(".template.html") and f != "index.template.html"
})

# Above-the-fold on the homepage (mirrors criticalComponents in
# componentLoaderTest.js). Their CSS must be render-blocking: they're
# visible from the first frame, so a non-blocking/deferred stylesheet
# would show unstyled content for a beat, then jump -- a real,
# measurable layout shift, not a cosmetic one.
CRITICAL_COMPONENTS = {"header", "hero", "rotatingBadge", "aboutUs"}

# Above-the-fold on every other page (mirrors the critical list in
# componentLoader.js / componentLoaderForOtherPages.js / cachingSolution.js).
CRITICAL_COMPONENTS_OTHER = {"header", "heroSection", "rotatingBadge"}


def component_css_links(names, critical=CRITICAL_COMPONENTS):
    """<style>/<link> tags for each resolved component's CSS, for <head>.

    Declared at build time (not injected by JS after the fact) so styling
    is never a beat behind the content, which is already in the page.

    Critical (above-the-fold) components are inlined as <style>: visible
    from the first frame, so even a render-blocking <link> is wrong here
    -- that still adds a network round trip before the browser paints
    ANYTHING (including the preloader, which doesn't even use this CSS).
    Inlining costs nothing extra over the network; it's parsed as part of
    the HTML itself. The rest use the non-blocking print/swap trick
    (already used by main.css elsewhere in <head>): they're below the
    fold, so deferring them costs nothing visible and keeps FCP from
    waiting on CSS no one can see yet.

    Measured, not theoretical: making all 13 non-blocking (removing this
    critical/non-critical split) was tried and benchmarked -- Lighthouse
    performance score 61 -> 50, Total Blocking Time 370ms -> 800ms. Keep
    the split.
    """
    seen, tags = set(), []
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        css_path = os.path.join(SITE, "css", "components", name + ".css")
        if not os.path.exists(css_path):
            continue
        if name in critical:
            with open(css_path, encoding="utf-8") as fh:
                tags.append("<style>\n%s\n</style>" % fh.read())
        else:
            href = "/css/components/%s.css?v=dev" % name
            tags.append('<link rel="stylesheet" href="%s" media="print" onload="this.media=\'all\'">' % href)
            # Without JS, the onload handler that flips media to "all" never
            # runs, so the link stays inert -- this noscript fallback is how
            # the rest of <head> already handles main.css/cookieConsent.css.
            tags.append('<noscript><link rel="stylesheet" href="%s" /></noscript>' % href)
    return "\n        ".join(tags)


_HEAD_SKIP = re.compile(r"(?is)<!--.*?-->|<noscript\b.*?</noscript>|<script\b.*?</script>|<style\b.*?</style>")
_BODY_TAG = re.compile(r"(?i)<(div|img|section|span|p|a|nav|header|main|footer|svg|button|iframe|h[1-6])\b")


def insert_at_head_end(page_html, tags):
    """Insert tags where the browser actually ends <head>.

    Most page templates put <div data-component="header"> inside <head>; the
    HTML parser closes <head> at that first body element, so everything after
    it (including the page's own <style> blocks) is really in <body>. Adding
    component CSS at the literal </head> would put it *before* those page
    styles instead of after, flipping which one wins where they overlap (this
    is how a real, measured layout difference was found and fixed: on one
    page, a form's padding changed because of exactly this).
    """
    head_end = page_html.find("</head>")
    if head_end < 0:
        return page_html
    masked = _HEAD_SKIP.sub(lambda m: " " * len(m.group(0)), page_html[:head_end])
    m = _BODY_TAG.search(masked)
    at = m.start() if m else head_end
    if not m:
        return page_html[:at] + tags + "    " + page_html[at:]
    return page_html[:at] + tags.lstrip(" ") + "        " + page_html[at:]


def build_html_pages():
    """Bake every data-component placeholder -- including chrome -- into
    the real, served HTML file, from its hand-authored template.

    The template stays the single source of truth: Markdown generation
    below reads it too (with keep_chrome=False), so the two outputs can
    never drift apart from editing the wrong file.
    """
    built = []
    for slug, template_name in BUILT_PAGES.items():
        template_path = os.path.join(SITE, template_name)
        with open(template_path, encoding="utf-8") as fh:
            raw = fh.read()

        # Canonical tag: index's is hand-maintained directly in its template.
        # Every other built page gets it injected into ITS template here,
        # before resolve() below reads it -- so the tag is already present
        # in the very first build of a change, not only after a second run.
        other = slug != "index"
        if other:
            canonical = BASE_URL + "/" + slug
            updated = inject_canonical(raw, canonical, template_name)
            if updated != raw:
                with open(template_path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(updated)
                raw = updated

        resolved, missing, found = resolve(raw, page_key(raw), keep_chrome=True, wrap=other)

        css_tags = component_css_links(found, CRITICAL_COMPONENTS_OTHER if other else CRITICAL_COMPONENTS)
        if css_tags:
            resolved = insert_at_head_end(resolved, "        " + css_tags + "\n")

        out_path = os.path.join(SITE, slug + ".html")
        with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(resolved)
        built.append((slug, missing))
    return built


CANONICAL_RE = re.compile(r'<link\s+rel=["\']canonical["\'][^>]*/?>', re.I)
TITLE_RE = re.compile(r'(?P<indent>[ \t]*)<title>.*?</title>', re.S | re.I)


def inject_canonical(page_html, canonical_url, source_name):
    """Insert <link rel="canonical"> right after <title>, matching its
    indentation. Idempotent (safe to run repeatedly): a tag that already
    matches is left alone. A tag that exists but doesn't match is a hard
    error rather than a silent overwrite, since that should never happen
    and likely means the URL logic or the page disagree about the page's
    own canonical URL.
    """
    tag = '<link rel="canonical" href="%s" />' % canonical_url
    existing = CANONICAL_RE.search(page_html)
    if existing:
        if existing.group(0) == tag:
            return page_html
        sys.exit("ERROR: %s already has a different canonical tag: %s"
                  % (source_name, existing.group(0)))

    m = TITLE_RE.search(page_html)
    if not m:
        sys.exit("ERROR: %s has no <title> to anchor the canonical tag after" % source_name)

    indent = m.group("indent")
    return page_html[:m.end()] + "\n" + indent + tag + page_html[m.end():]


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
        "Agents can also use the read-only MCP server at %s/mcp (Streamable "
        "HTTP, no authentication; server card at %s/mcp/server-card) and the "
        "agent skill listed in %s/.well-known/agent-skills/index.json"
        % (BASE_URL, BASE_URL, BASE_URL),
        "",
        "## Pages",
        "",
    ]
    out += [line(*i) for i in main_pages]
    if optional:
        out += ["", "## Optional", ""] + [line(*i) for i in optional]

    with open(os.path.join(SITE, "llms.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")


def page_name(slug, title):
    return title.split("|")[0].strip() or slug.replace("-", " ").title()


def write_pages_json(index):
    """site/agent-discovery/pages.json: what the MCP server's list_pages,
    get_page and search_pages tools may serve (nothing outside this list)."""
    pages = []
    for slug, title, desc in sorted(index, key=lambda i: (i[0] != "index", i[0])):
        pages.append({
            "slug": slug,
            "title": page_name(slug, title),
            "description": desc,
            "url": BASE_URL + ("/" if slug == "index" else "/" + slug),
            "markdown": "%s/%s.md" % (BASE_URL, slug),
        })
    path = os.path.join(SITE, "agent-discovery", "pages.json")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"pages": pages}, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


# Agent Skills discovery index, v0.2.0:
# https://github.com/cloudflare/agent-skills-discovery-rfc
SKILLS_DIR = os.path.join(SITE, "agent-discovery", "agent-skills")
SKILLS_URL = "/.well-known/agent-skills"
SKILLS_SCHEMA = "https://schemas.agentskills.io/discovery/0.2.0/schema.json"
SKILL_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def write_skills_index():
    """One entry per <name>/SKILL.md; the digest is SHA-256 of its bytes."""
    skills = []
    for name in sorted(os.listdir(SKILLS_DIR)):
        path = os.path.join(SKILLS_DIR, name, "SKILL.md")
        if not os.path.isfile(path):
            continue
        with open(path, "rb") as fh:
            raw = fh.read()
        text = raw.decode("utf-8")
        front = re.match(r"---\n(.*?)\n---\n", text, re.S)
        fields = dict(re.findall(r"(?m)^(\w+):\s*(.+?)\s*$", front.group(1))) if front else {}
        if not SKILL_NAME.match(name) or len(name) > 64 or fields.get("name") != name:
            sys.exit("ERROR: %s: folder name and front-matter name must match and be "
                     "lowercase-hyphenated" % path)
        if b"\r" in raw:
            sys.exit("ERROR: %s has CRLF line endings; save it with LF" % path)
        skills.append({
            "name": name,
            "type": "skill-md",
            "description": fields.get("description", "")[:1024],
            "url": "%s/%s/SKILL.md" % (SKILLS_URL, name),
            "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        })
    with open(os.path.join(SKILLS_DIR, "index.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"$schema": SKILLS_SCHEMA, "skills": skills}, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def main():
    built = build_html_pages()
    problems = ["%s: missing component(s) %s" % (slug, ", ".join(sorted(set(missing))))
                for slug, missing in built if missing]
    for slug, _ in built:
        print("built site/%s.html from site/%s" % (slug, BUILT_PAGES[slug]))

    # Template files (e.g. index.template.html) are sources, not pages --
    # skip them so they don't get their own (bogus) .md generated.
    template_names = set(BUILT_PAGES.values())
    pages = sorted(
        f[:-5] for f in os.listdir(SITE)
        if f.endswith(".html") and f[:-5] not in EXCLUDE_PAGES and f not in template_names
    )

    rows, index = [], []
    for slug in pages:
        # A built page's template is the hand-authored source (chrome
        # placeholders intact); site/<slug>.html itself now has chrome
        # baked in, which would leak into the Markdown if read directly.
        source_name = BUILT_PAGES.get(slug, slug + ".html")
        with open(os.path.join(SITE, source_name), encoding="utf-8") as fh:
            raw = fh.read()

        title, desc = meta(raw)
        resolved, missing, _found = resolve(body_of(raw), page_key(raw))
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

        # Every built page's canonical tag is injected into its own template
        # by build_html_pages() above, before this loop runs -- so by the
        # time raw is read here, it's already present. Nothing to inject.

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
    write_pages_json(index)
    write_skills_index()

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
