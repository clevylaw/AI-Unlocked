#!/usr/bin/env python3
"""Build the AI for Legal Work website from the files in src/.

Usage:  python3 build.py

Reads   src/course.json (modules, paths, questions, glossary) and src/lessons/*.html
        (one file per lesson: a JSON block in a comment, then the lesson body).
Writes  index.html, 404.html, path/, certificate/, lessons/, modules/, tools/, models/,
        glossary/, about/ and assets/course.js. Nothing in those folders should be edited
        by hand: edit src/ and run this script again.

Recorded read-aloud audio lives in audio/ and is made by make_audio.py, which runs this
script again when it finishes. Pages only link to recordings whose text still matches.
"""
import hashlib, html, json, os, re, shutil
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
SITE_NAME = "AI for Legal Work"
SITE_URL = "https://clevylaw.github.io/AI-Unlocked/"
BASE_PATH = "/AI-Unlocked/"          # used only by 404.html, which can be served at any depth
TAGLINE = "A free course on AI for legal work, in plain English"
VOICE_ID, VOICE_NAME, TTS_MODEL = "harper_32", "Harper", "simba-3.5"
REDIRECTS = {"ai-in-everyday-life": "ai-in-legal-work", "using-generative-ai-responsibly": "copyright-and-deepfakes", "ai-for-writing": "ai-for-legal-writing", "ai-for-learning": "ai-for-law-school", "ai-and-jobs": "ai-and-legal-jobs", "ai-at-work": "billing-and-fees"}
REVIEWED = "December 2026"  # shown on the home page and footer; update after each content review
GENERATED = ["path", "certificate", "lessons", "modules", "practice", "changes", "tools", "models", "glossary", "about", "resources", "search"]

esc = lambda s: html.escape(str(s), quote=True)

# ---------------------------------------------------------------- content
def load_course():
    course = json.load(open(os.path.join(SRC, "course.json"), encoding="utf-8"))
    for m in course["modules"]:
        m["lessons"] = []
    by_id = {m["id"]: m for m in course["modules"]}
    files = sorted(f for f in os.listdir(os.path.join(SRC, "lessons")) if re.fullmatch(r"\d+-\d+\.html", f))
    for f in sorted(files, key=lambda n: tuple(int(x) for x in n[:-5].split("-"))):
        raw = open(os.path.join(SRC, "lessons", f), encoding="utf-8").read()
        m = re.match(r"\s*<!--(.*?)-->(.*)", raw, re.S)
        if not m:
            raise SystemExit(f"{f}: missing the JSON comment at the top")
        meta = json.loads(m.group(1))
        mid, num = (int(x) for x in f[:-5].split("-"))
        mod = by_id[mid]
        if num != len(mod["lessons"]) + 1:
            raise SystemExit(f"{f}: lessons must be numbered 1, 2, 3... with no gaps")
        meta.update(ref=f"{mid}-{num}", module=mod, index=num - 1, body=m.group(2).strip())
        mod["lessons"].append(meta)
    slugs = [l["slug"] for mm in course["modules"] for l in mm["lessons"]]
    assert len(slugs) == len(set(slugs)), "lesson slugs must be unique"
    for mm in course["modules"]:
        for l in mm["lessons"]:
            words = lambda h: len([w for w in re.sub(r"<[^>]+>", " ", h or "").split() if re.search(r"[A-Za-z0-9]", w)])
            l["read"] = max(1, -(-(words(l["body"]) + words(l["intro"])) // 160))  # about 160 words a minute, rounded up
            l["practice"] = (1 if l.get("quiz") else 0) + -(-len(l.get("scenarios", [])) // 2) + (2 if l.get("tryIt") else 0) + (20 if l.get("log") else 0)
            l["time"] = l["read"] + l["practice"]
    return course

# ---------------------------------------------------------------- tiny DOM for reading text aloud
VOID = {"br", "img", "hr", "input", "meta", "link", "source", "wbr"}

class Node:
    def __init__(self, tag, attrs, start=None):
        self.tag, self.attrs, self.children, self.start = tag, dict(attrs), [], start
    def cls(self):
        return (self.attrs.get("class") or "").split()

class TreeBuilder(HTMLParser):
    def __init__(self, src):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", {})
        self.stack = [self.root]
        self.lines = [0]
        for line in src.splitlines(keepends=True):
            self.lines.append(self.lines[-1] + len(line))
    def abs_pos(self):
        ln, col = self.getpos()
        return self.lines[ln - 1] + col
    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.abs_pos())
        self.stack[-1].children.append(n)
        if tag not in VOID:
            self.stack.append(n)
    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, attrs, self.abs_pos()))
    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break
    def handle_data(self, data):
        self.stack[-1].children.append(data)

def parse(src):
    t = TreeBuilder(src)
    t.feed(src)
    t.close()
    return t.root

def text_of(n):
    if isinstance(n, str):
        return n
    if n.tag in ("svg", "script", "style", "sup"):
        return ""
    return "".join(text_of(c) for c in n.children)

def clean(s):
    return re.sub(r"\s+", " ", s).strip()

def sentence(s):
    s = clean(s)
    if not s:
        return ""
    return s if re.search(r"[.!?:]['\"”’)]*$", s) else s + "."

KEEP_CAPS = {"AI", "I", "ChatGPT", "Claude", "Gemini", "Google", "Microsoft", "Copilot", "Perplexity", "Meta", "OpenAI", "Anthropic", "English"}
def lower_first(s):
    """Lowercase the first word so a phrase can sit mid-sentence, unless it is a name."""
    s = clean(s)
    first = re.split(r"[\s,]", s, 1)[0]
    if first in KEEP_CAPS or re.fullmatch(r"[A-Z0-9]{2,}s?", first):
        return s
    return s[:1].lower() + s[1:]

# Labels that only decorate a box; reading them aloud sounds robotic, so they are skipped.
QUIET_LABELS = {"key idea", "example", "real examples", "common examples", "good to know", "important", "definition", "comparison"}

def spoken(n):
    """What the narrator says for one top-level block of a lesson."""
    if n.attrs.get("data-say"):
        return clean(n.attrs["data-say"])
    tag, cls = n.tag, n.cls()
    kids = [c for c in n.children if isinstance(c, Node)]
    if tag in ("ul", "ol"):
        return " ".join(sentence(text_of(li)) for li in kids if li.tag == "li")
    if tag == "figure":
        svg = next((c for c in kids if c.tag == "svg"), None)
        cap = next((c for c in kids if c.tag == "figcaption"), None)
        return " ".join(x for x in [sentence(svg.attrs.get("aria-label", "")) if svg else "", sentence(text_of(cap)) if cap else ""] if x)
    if tag == "dl":
        return " ".join(sentence(" ".join(sentence(text_of(x)) for x in d.children if isinstance(x, Node))) for d in kids)
    if "table-wrap" in cls:
        def find(x, tag):
            for c in x.children:
                if isinstance(c, Node):
                    if c.tag == tag:
                        return c
                    r = find(c, tag)
                    if r:
                        return r
        tbody = find(n, "tbody")
        rows = [[clean(text_of(td)) for td in tr.children if isinstance(td, Node) and td.tag == "td"]
                for tr in (tbody.children if tbody else []) if isinstance(tr, Node) and tr.tag == "tr"]
        return " ".join(f"If you want to {lower_first(a)}, try {lower_first(b)}." for a, b in (r for r in rows if len(r) == 2))
    if tag == "div" and ("callout" in cls or "example" in cls or "compare" in cls):
        parts = []
        def walk(x):
            for c in x.children:
                if not isinstance(c, Node):
                    continue
                if c.tag == "p" and c.attrs.get("data-say"):
                    parts.append(sentence(c.attrs["data-say"]))
                    continue
                if c.tag == "p":
                    t = clean(text_of(c))
                    if "label" in c.cls() and t.lower() in QUIET_LABELS:
                        continue
                    parts.append(sentence(t))
                elif c.tag == "li":
                    parts.append(sentence(clean(text_of(c))))
                else:
                    walk(c)
        walk(n)
        return " ".join(parts)
    return sentence(text_of(n))

def add_read_ids(body, start_at):
    """Give every top-level block a data-r number and return (html, [spoken text])."""
    root = parse(body)
    blocks = [c for c in root.children if isinstance(c, Node)]
    out, last, texts = [], 0, []
    for i, b in enumerate(blocks):
        pos = b.start + 1 + len(b.tag)
        out.append(body[last:pos])
        out.append(f' data-r="{start_at + i}"')
        last = pos
        texts.append(spoken(b))
    out.append(body[last:])
    return "".join(out), texts

# ---------------------------------------------------------------- typography
def smart_text(t):
    """Curly quotes and apostrophes for display text (spoken text keeps straight quotes)."""
    t = re.sub(r"(\w)'(\w)", "\\1\u2019\\2", t)
    t = re.sub(r"(^|[\s(\[\u2014-])\"", "\\1\u201c", t)
    t = t.replace('"', "\u201d")
    t = re.sub(r"(^|[\s(\[])'", "\\1\u2018", t)
    return t.replace("'", "\u2019")

def smart_html(h):
    out, skip = [], 0
    for part in re.split(r"(<[^>]+>)", h):
        if part.startswith("<"):
            m = re.match(r"</?(pre|code|script|style|textarea)\b", part, re.I)
            if m:
                skip += -1 if part.startswith("</") else 1
            out.append(part)
        elif skip or not part:
            out.append(part)
        else:
            raw = part.replace("&quot;", '"').replace("&#x27;", "'").replace("&#39;", "'")
            out.append(smart_text(raw))
    return "".join(out)

def cite_html(title):
    """Source titles use *asterisks* for italic case names."""
    return re.sub(r"\*(.+?)\*", r"<em>\1</em>", esc(title))

def footnote_refs(h):
    return re.sub(r"\[\[(\d+)\]\]", lambda m: f'<sup class="ref"><a href="#src-{m.group(1)}" aria-label="Source {m.group(1)}">{m.group(1)}</a></sup>', h)

LOGO_MARK = ('<svg class="logo-mark" viewBox="0 0 64 64" aria-hidden="true" focusable="false"><circle cx="32" cy="32" r="31" fill="#2a1030"/>'
             '<circle cx="32" cy="32" r="26" fill="none" stroke="#ffb3cd" stroke-width="2"/>'
             '<text x="32" y="41.5" text-anchor="middle" font-family="EB Garamond, Georgia, serif" font-size="25" font-weight="600" fill="#ffb3cd">AI</text></svg>')
REPO_ISSUES = "https://github.com/clevylaw/AI-Unlocked/issues/new"

def correction_url(title, url):
    import urllib.parse
    body = f"Page: {url}\n\nWhat needs correcting:\n\n\nSource for the correction, if you have one:\n"
    return REPO_ISSUES + "?" + urllib.parse.urlencode({"title": f"Correction: {title}", "body": body})

# ---------------------------------------------------------------- page template
ICONS = {
    "bulb": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
    "sparkles": '<path d="M9.94 15.5A2 2 0 0 0 8.5 14.06l-6.14-1.58a.5.5 0 0 1 0-.96L8.5 9.94A2 2 0 0 0 9.94 8.5l1.58-6.14a.5.5 0 0 1 .96 0l1.58 6.14a2 2 0 0 0 1.44 1.44l6.14 1.58a.5.5 0 0 1 0 .96l-6.14 1.58a2 2 0 0 0-1.44 1.44l-1.58 6.14a.5.5 0 0 1-.96 0z"/>',
    "chat": '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>',
    "wrench": '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94z"/>',
    "shield": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
    "compass": '<circle cx="12" cy="12" r="10"/><path d="m16.24 7.76-2.12 6.36-6.36 2.12 2.12-6.36z"/>',
    "code": '<path d="m16 18 6-6-6-6"/><path d="m8 6-6 6 6 6"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    "copy": '<rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "play": '<path d="m6 3 14 9-14 9z"/>',
    "speaker": '<path d="M11 5 6 9H2v6h4l5 4z"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
}
def icon(name, cls="ico"):
    return f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>'

NAV = [("path", "path/", "Your path"), ("lessons", "lessons/", "Lessons"), ("practice", "practice/", "Practice"), ("resources", "resources/", "Resources"), ("tools", "tools/", "AI tools"),
       ("models", "models/", "AI models"), ("glossary", "glossary/", "Glossary"), ("about", "about/", "About")]

def meta_desc(d, limit=160):
    """Search results cut descriptions at about 160 characters, so end on a whole sentence or word before that."""
    d = clean(d)
    if len(d) <= limit:
        return d
    cut = d[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "))
    if end >= 60:
        return cut[:end + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:") + "…"

def page(rel, *, key, title, desc, body, data=None, head_title=None, hero=None, crumbs=None, intro=None, eyebrow=None, root=None, wide=True, show_head=True, scripts=()):
    """rel: the page's folder relative to the site root ('' for home, 'lessons/x/' for a lesson)."""
    if root is None:
        root = "../" * rel.count("/")
    full_title = head_title or (f"{title} · {SITE_NAME}" if key != "home" else f"{SITE_NAME} · {TAGLINE}")
    cur = ' aria-current="page"'
    nav = "".join(f'<li><a href="{root}{href}"{cur if k == key else ""}>{label}</a></li>' for k, href, label in NAV)
    logo_cur = cur if key == "home" else ""
    search_cur = cur if key == "search" else ""
    crumb_html = ""
    if crumbs:
        items = "".join(f'<li><a href="{root}{h}">{esc(t)}</a></li>' if h is not None else f'<li><span aria-current="page">{esc(t)}</span></li>' for t, h in crumbs)
        crumb_html = f'<nav class="crumbs" aria-label="Breadcrumb"><ol>{items}</ol></nav>'
    head_html = ""
    if hero is None and show_head:
        eb = f'<p class="eyebrow">{eyebrow}</p>' if eyebrow else ""
        it = f'<p class="page-intro">{intro}</p>' if intro else ""
        head_html = f'<header class="page-head">{eb}<h1 id="page-title" tabindex="-1">{esc(title)}</h1>{it}</header>' 
    attrs = " ".join(f'data-{k}="{esc(v)}"' for k, v in (data or {}).items())
    main = (f'{hero or ""}<main id="main" class="wrap{"" if wide else " narrow"} page">{crumb_html}{head_html}{body}</main>')
    canonical = SITE_URL + rel
    main = smart_html(main)
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(meta_desc(desc))}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(meta_desc(desc))}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{SITE_URL}assets/og-image.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="AI for Legal Work: a free course on AI for legal work, in plain English">
<meta name="twitter:card" content="summary_large_image">
<link rel="apple-touch-icon" href="{root}assets/apple-touch-icon.png">
<meta name="theme-color" content="#2a1030">
<link rel="icon" href="{root}favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,500;0,600;0,700;1,500&family=Literata:ital,opsz,wght@0,7..72,400;0,7..72,600;0,7..72,700;1,7..72,400&family=Courier+Prime&display=swap">
<link rel="stylesheet" href="{root}assets/site.css?v={ASSET_V}">
</head>
<body data-page="{key}" data-root="{root}" {attrs}>
<a class="skip" href="#main">Skip to main content</a>
<header class="site-header">
  <div class="wrap header-inner">
    <a class="logo" href="{root}"{logo_cur}>{LOGO_MARK}<span class="logo-text">AI for <span>Legal Work</span></span></a>
    <a class="search-link" href="{root}search/" aria-label="Search"{search_cur}>{icon("search", "ico-sm")}<span class="search-text">Search</span></a>
    <button class="menu-btn" id="menu-btn" aria-expanded="false" aria-controls="site-nav">Menu</button>
    <nav class="site-nav" id="site-nav" aria-label="Main"><ul>{nav}</ul></nav>
  </div>
</header>
{main}
<footer class="site-footer">
  <div class="wrap footer-inner">
    <div>
      <a class="logo" href="{root}">{LOGO_MARK}<span class="logo-text">AI for <span>Legal Work</span></span></a>
      <p>A free course on AI for legal work, in plain English. General education, not legal advice. Content last reviewed {REVIEWED}. Your progress is saved only in this browser. <a href="{root}about/#move">Move it to another device</a>.</p>
      <div class="reset">
        <button class="link-btn" type="button" data-reset>Start over</button>
        <div class="reset-confirm" id="reset-confirm" hidden>
          <p>This clears your lesson progress and your learning path in this browser. Your certificates are kept. You can't undo this.</p>
          <button class="btn-secondary" type="button" id="reset-yes">Clear my progress</button>
          <button class="link-btn" type="button" id="reset-no">Cancel</button>
        </div>
        <p class="reset-done" id="reset-done" role="status" hidden>Your progress has been cleared.</p>
      </div>
    </div>
    <ul class="footer-links" aria-label="More pages">
      <li><a href="{root}lessons/">All lessons</a></li><li><a href="{root}glossary/">Glossary</a></li><li><a href="{root}about/">About this site</a></li><li><a href="{root}changes/">What changed</a></li><li><a href="{esc(correction_url(title, canonical))}" target="_blank" rel="noopener">Report a correction<span class="sr-only"> (opens GitHub in a new tab)</span></a></li>
    </ul>
  </div>
</footer>
<script src="{root}assets/course.js?v={ASSET_V}"></script>
{"".join(f'<script src="{root}{x}?v={ASSET_V}"></script>' for x in scripts)}
<script src="{root}assets/app.js?v={ASSET_V}"></script>
</body>
</html>
'''

# ---------------------------------------------------------------- helpers for links inside lesson text
def resolve_links(h, root, course):
    lessons = {l["slug"]: l for m in course["modules"] for l in m["lessons"]}
    mods = {m["slug"] for m in course["modules"]}
    def rep(m):
        kind, target = m.group(1), m.group(2)
        if kind == "lesson":
            assert target in lessons, f"unknown lesson link {target}"
            return f'href="{root}lessons/{target}/"'
        if kind == "module":
            assert target in mods, f"unknown module link {target}"
            return f'href="{root}modules/{target}/"'
        assert target in dict((k, 1) for k, _, _ in NAV), f"unknown page link {target}"
        return f'href="{root}{target}/"'
    return re.sub(r'href="(lesson|module|page):([a-z0-9-]+)"', rep, h)

def mins(n):
    return f"{n} minute{'s' if n != 1 else ''}"

def write(rel_file, text):
    path = os.path.join(ROOT, rel_file)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

def audio_manifest():
    p = os.path.join(ROOT, "audio", "manifest.json")
    return json.load(open(p)) if os.path.exists(p) else {"files": {}}

def tts_hash(text):
    return hashlib.sha1(f"{VOICE_ID}|{TTS_MODEL}|{text}".encode()).hexdigest()[:10]

# ---------------------------------------------------------------- lesson pages
def lesson_page(course, l, flat, manifest):
    m = l["module"]
    k = flat.index(l)
    prev_l, next_l = (flat[k - 1] if k else None), (flat[k + 1] if k + 1 < len(flat) else None)
    rel = f"lessons/{l['slug']}/"
    root = "../../"
    body, texts = add_read_ids(footnote_refs(resolve_links(l["body"], root, course)), 2)
    blocks = [{"t": sentence(l["title"])}, {"t": sentence(l["intro"])}] + [{"t": t} for t in texts]
    tech_html = try_html = quiz_html = check_html = practice_html = log_html = ""
    if l.get("log"):
        fields = "".join(f'<div class="log-field"><label for="log-{l["slug"]}-{i}">{esc(q)}</label>'
                         f'<textarea id="log-{l["slug"]}-{i}" rows="4" data-log-i="{i}"></textarea></div>' for i, q in enumerate(l["log"]))
        log_html = (f'<section class="studio-log" data-studio="{esc(l["slug"])}" data-studio-title="{esc(l["title"])}" aria-labelledby="log-h">'
                    f'<h2 id="log-h">Your studio log</h2><p class="checklist-note">Saved only in this browser as you type. '
                    f'Download all your studio notes as one file to keep them or share them with a supervisor.</p>{fields}'
                    f'<div class="cite-actions"><button class="btn-secondary" type="button" data-log-download>Download my studio log</button></div>'
                    f'<p class="cite-result" role="status" aria-live="polite" data-log-status></p></section>')
    PRACTICE = {"checking-ai-legal-research": ("citation-check", "Spot the fake citation"), "when-chatbots-get-it-wrong": ("citation-check", "Spot the fake citation"),
                "courts-and-ai": ("citation-check", "Spot the fake citation"), "confidentiality-and-privilege": ("can-i-use-ai", "Can I use AI for this?"),
                "duties-when-using-ai": ("can-i-use-ai", "Can I use AI for this?"), "supervising-ai-use": ("can-i-use-ai", "Can I use AI for this?"),
                "your-privacy": ("can-i-use-ai", "Can I use AI for this?")}
    if l["slug"] in PRACTICE:
        ps, pt = PRACTICE[l["slug"]]
        practice_html = f'<p class="practice-link">{icon("play", "ico-sm")} Practice this: <a href="{root}practice/{ps}/">{esc(pt)}</a>, an exercise in the Practice lab.</p>'
    if l.get("checklist"):
        n = len(blocks)
        blocks.append({"t": "Doing it safely. " + " ".join(sentence(clean(x)) for x in l["checklist"])})
        check_html = (f'<section class="checklist" data-r="{n}" aria-labelledby="chk-h"><h2 id="chk-h">Doing it safely</h2>'
                      f'<p class="checklist-note">A checklist you can print or copy.</p><ul>'
                      + "".join(f'<li>{esc(x)}</li>' for x in l["checklist"]) + '</ul></section>')
    if l.get("tech"):
        n = len(blocks)
        blocks.append({"t": "A note for technical readers. " + clean(re.sub(r"<[^>]+>", "", html.unescape(l["tech"]))), "tech": 1})
        tech_html = (f'<details class="tech-note" data-r="{n}" id="tech-note"><summary>{icon("code", "ico-sm")} For technical readers '
                     f'<span>(optional)</span></summary><p>{resolve_links(l["tech"], root, course)}</p></details>')
    if l.get("tryIt"):
        n, t = len(blocks), l["tryIt"]
        blocks.append({"t": f"Try it yourself. Open {lower_first(t['tool'])}, and paste in this prompt. {t['prompt']}"})
        try_html = (f'<section class="try-it" data-r="{n}" aria-labelledby="try-h"><h2 id="try-h">{icon("play", "ico-sm")} Try it yourself</h2>'
                    f'<p class="try-tool">Open <strong>{esc(t["tool"])}</strong> and paste in this prompt.</p>'
                    f'<div class="try-prompt"><p id="try-text">{esc(t["prompt"])}</p>'
                    f'<button class="copy-btn" type="button" data-copy="#try-text">{icon("copy", "ico-sm")}<span>Copy the prompt</span></button></div>'
                    f'<p class="try-note">The <a href="{root}tools/">AI tools page</a> links to each app. Most have a free plan.</p></section>')
    questions = ([l["quiz"]] if l.get("quiz") else []) + list(l.get("scenarios", []))
    for qi, q in enumerate(questions):
        n, opts, total = len(blocks), q["opts"], len(questions)
        said = " ".join(sentence(o) for o in opts[:-1]) + f" Or, {sentence(lower_first(opts[-1]))}"
        head = "Check what you learned." if qi == 0 else f"Question {qi + 1} of {total}."
        blocks.append({"t": f"{head} {sentence(q['q'])} The choices are: {said}"})
        hid = "quiz-h" if qi == 0 else f"quiz-h{qi + 1}"
        label = "Check what you learned" + (f" · 1 of {total}" if total > 1 and qi == 0 else "") if qi == 0 else f"Scenario · {qi + 1} of {total}"
        quiz_html += (f'<section class="quiz-block" data-r="{n}" data-correct="{q["correct"]}" data-shuffle aria-labelledby="{hid}">'
                      f'<p class="label">{label}</p><h2 id="{hid}">{esc(q["q"])}</h2><div class="quiz-options">'
                      + "".join(f'<button class="quiz-opt" type="button" data-opt="{i}"><span class="opt-letter" aria-hidden="true">{chr(65 + i)}</span><span>{esc(o)}</span></button>' for i, o in enumerate(opts))
                      + f'</div><p class="quiz-feedback" role="status" aria-live="polite" data-feedback="{esc(q["feedback"])}"></p>'
                      + f'<p class="print-only quiz-answer">Answer: {esc(opts[q["correct"]])}. {esc(q["feedback"])}</p></section>')
    sources_html = ""
    if l.get("sources"):
        sources_html = ('<section class="sources" aria-labelledby="src-h"><h2 id="src-h">Sources</h2><ol>'
                        + "".join(f'<li id="src-{i}">{cite_html(x["title"])}. <a href="{esc(x["url"])}" target="_blank" rel="noopener">Open source<span class="sr-only"> {i} (opens in a new tab)</span></a></li>' for i, x in enumerate(l["sources"], 1))
                        + f'</ol><p class="muted">Links go to other websites, and some need a subscription. <a href="{root}about/how-verified/">How these sources were checked</a>.</p></section>')
    further_html = ""
    picks = course.get("further_reading", {}).get(l["ref"], [])
    if picks:
        au, gd = course["author"], course["guides"]
        further_html = ('<section class="further" aria-labelledby="fr-h"><h2 id="fr-h">Further reading</h2>'
                        f'<p class="further-by">In-depth guides by <a href="{esc(au["url"])}" target="_blank" rel="noopener">{esc(au["name"])}<span class="sr-only"> (opens in a new tab)</span></a>, '
                        f'the author of this course and {esc(au["bio"])}.</p><ul>'
                        + "".join(f'<li><a href="{esc(gd[k]["url"])}" target="_blank" rel="noopener">{esc(gd[k]["title"])}<span class="sr-only"> (opens in a new tab)</span></a> <span class="further-desc">{esc(gd[k]["desc"])}</span></li>' for k in picks)
                        + '</ul></section>')
    # Link recordings whose text still matches what the page says.
    have = manifest.get("files", {})
    for i, b in enumerate(blocks):
        name = f"{l['slug']}/{i}-{tts_hash(b['t'])}.mp3"
        if name in have and os.path.exists(os.path.join(ROOT, "audio", name)):
            b["a"] = f"{root}audio/{name}"
    read_json = json.dumps({"blocks": blocks, "voiceName": VOICE_NAME}, ensure_ascii=False).replace("</", "<\\/")
    nxt = next_l
    after = f"{root}lessons/{nxt['slug']}/" if nxt and nxt["module"] is m else f"{root}modules/{m['slug']}/review/"
    after_label = "Done, next lesson" if nxt and nxt["module"] is m else "Done, review this module"
    pager = ""
    if prev_l:
        pager += f'<a class="prev" href="{root}lessons/{prev_l["slug"]}/" data-pager="prev"><span class="pager-dir">← Previous lesson</span><strong>{esc(prev_l["title"])}</strong></a>'
    if next_l:
        pager += f'<a class="next" href="{root}lessons/{next_l["slug"]}/" data-pager="next"><span class="pager-dir">Next lesson →</span><strong>{esc(next_l["title"])}</strong></a>'
    content = f'''
<p class="print-only print-head">{SITE_NAME} · {SITE_URL}{rel} · Content last reviewed {REVIEWED}</p>
<header class="page-head lesson-head"><p class="eyebrow">Module {m["id"]} · Lesson {l["index"] + 1} of {len(m["lessons"])}</p><h1 id="page-title" tabindex="-1" data-r="0">{esc(l["title"])}</h1><p class="page-intro" data-r="1">{esc(l["intro"])}</p></header>
<div class="lesson-bar"><div class="listen" id="listen" hidden></div><span class="lesson-time-note">{icon("clock", "ico-sm")} {l["read"]} min read · {l["practice"]} min practice</span><span class="lesson-reviewed">Reviewed {esc(l.get("reviewed", REVIEWED))} · <a href="{root}about/how-verified/">How it was checked</a> · <a href="{root}changes/">What changed</a></span></div>
<p class="path-strip" id="path-strip"></p>
<script type="application/json" id="read-data">{read_json}</script>
<article class="lesson-body">{body}</article>
{check_html}
{log_html}
{practice_html}
{tech_html}
{try_html}
{quiz_html}
{sources_html}
{further_html}
<p class="lesson-tools"><button class="link-btn" type="button" data-print>Print this lesson or save it as a PDF</button> · <a href="{esc(correction_url(l["title"], SITE_URL + rel))}" target="_blank" rel="noopener">Report a correction<span class="sr-only"> (opens GitHub in a new tab)</span></a></p>
<div class="lesson-end">
  <p class="done-note" id="done-note" hidden>{icon("check", "ico-sm")} You finished this lesson.</p>
  <a class="btn-main" id="done-btn" href="{after}">{after_label} →</a>
  <nav class="pager" aria-label="Lessons">{pager}</nav>
</div>'''
    desc = f"{l['intro']} A short, free lesson from {SITE_NAME}."
    return rel, page(rel, key="lessons", title=l["title"], desc=desc, body=content, wide=False, show_head=False,
                     data={"ref": l["ref"]},
                     crumbs=[("Home", ""), ("Lessons", "lessons/"), (f"Module {m['id']}: {m['title']}", f"modules/{m['slug']}/"), (l["title"], None)],
                     )

# ---------------------------------------------------------------- other pages
def lesson_list(m, root, compact=False):
    return f'<ol class="lesson-links{" compact" if compact else ""}">' + "".join(
        f'<li><a class="lesson-link" href="{root}lessons/{l["slug"]}/" data-lesson-ref="{l["ref"]}">'
        f'<span class="lesson-num">{l["index"] + 1}</span><span class="lesson-info"><strong>{esc(l["title"])}</strong><span>{esc(l["intro"])}</span></span>'
        f'<span class="lesson-time">{l["time"]} min</span></a></li>' for l in m["lessons"]) + "</ol>"

def module_card(m, root, heading="h2"):
    total = sum(l["time"] for l in m["lessons"])
    return (f'<article class="card module-card c-{m["color"]}" data-module="{m["id"]}">'
            f'<div class="module-top"><span class="module-numeral" aria-hidden="true">{m["id"]}</span><span class="module-num"><span class="sr-only">Module {m["id"]}, </span><span class="level">{esc(m["level"])}</span></span>'
            f'<span class="done-pill" hidden>{icon("check", "ico-sm")} Done</span></div>'
            f'<{heading}><a href="{root}modules/{m["slug"]}/">{esc(m["title"])}</a></{heading}><p>{esc(m["desc"])}</p>'
            f'<div class="bar" aria-hidden="true"><span></span></div>'
            f'<p class="meta">{icon("clock", "ico-sm")} {len(m["lessons"])} lessons, about {total} minutes <span class="module-progress"></span></p>'
            f'{lesson_list(m, root, compact=True)}</article>')

def build_pages(course):
    flat = [l for m in course["modules"] for l in m["lessons"]]
    manifest = audio_manifest()
    total_lessons = len(flat)
    avg = round(sum(l["time"] for l in flat) / total_lessons)
    out = {}

    # Home
    hero = f'''<section class="hero" aria-labelledby="page-title"><div class="wrap hero-inner">
<p class="eyebrow">Free course · No account needed</p>
<h1 id="page-title" tabindex="-1">Learn to use AI well in legal work</h1>
<p class="hero-lead">Short lessons in plain English for law students, lawyers, paralegals and anyone who works in law. You don't need any technical skills.</p>
<div id="home-action"><a class="btn-hero" href="path/">Start the course →</a></div>
<p class="hero-sub" id="home-sub">Or go straight to <a href="lessons/{flat[0]["slug"]}/">the first lesson</a>.</p>
</div></section>'''
    body = f'''<div class="home-grid">
<section class="card" aria-labelledby="who-h"><h2 id="who-h">Who it's for</h2>
<p>Law students, lawyers, paralegals, legal staff and legal technologists, whether you have never used a chatbot or use one every day. The lessons start simple, use real legal examples and build up to your professional duties and client work.</p></section>
<section class="card" aria-labelledby="how-h"><h2 id="how-h">How it works</h2><ol class="steps-list">
<li><strong>Answer 4 short questions</strong>We suggest the lessons that fit you, in order.</li>
<li><strong>Read or listen to each lesson</strong>Each one takes about {avg} minutes.</li>
<li><strong>Try it, then check yourself</strong>Try the idea in a real AI tool, then work through a few real-world questions. Each lesson ends with a checklist you can print.</li>
</ol></section>
</div>
<section class="section" aria-labelledby="learn-h"><h2 id="learn-h">What you'll learn</h2>
<ol class="module-toc">{"".join(f'<li><a href="modules/{m["slug"]}/"><span class="toc-num">{m["id"]}</span><span class="toc-text"><strong>{esc(m["title"])}</strong><span>{esc(m["desc"])}</span></span></a></li>' for m in course["modules"])}</ol></section>
<section class="section sources-strip" aria-labelledby="src-h"><h2 id="src-h">Built on primary and academic sources</h2>
<p class="section-intro">Lessons cite court rulings, rules, bar opinions and peer-reviewed research, and each lesson lists its sources. A company's own pages are used only to describe that company's product. Examples include:</p>
<ul class="cite-list">
<li>ABA Comm. on Ethics &amp; Pro. Resp., Formal Op. 512, <em>Generative Artificial Intelligence Tools</em> (2024)</li>
<li><em>Mata v. Avianca, Inc.</em>, 678 F. Supp. 3d 443 (S.D.N.Y. 2023)</li>
<li><em>United States v. Heppner</em>, No. 25-cr-503 (S.D.N.Y. Feb. 17, 2026)</li>
<li>N.D. Tex. Local Civil Rule 7.2(f), disclosure of generative AI use</li>
<li>Regulation (EU) 2024/1689, the Artificial Intelligence Act</li>
<li>Varun Magesh et al., <em>Hallucination-Free? Assessing the Reliability of Leading AI Legal Research Tools</em>, 22 J. Empirical Legal Stud. 216 (2025)</li>
</ul>
<p><a href="about/how-verified/">How these sources were found and checked</a></p>
<p class="muted">Content last reviewed {REVIEWED}. General education, not legal advice.</p></section>'''
    out[""] = page("", key="home", title=SITE_NAME, hero=hero, body=body,
                   desc=f"{TAGLINE}. {total_lessons} short lessons with real legal examples, covering ethics duties, confidentiality, fake citations and legal AI tools. Free, with no account.")

    # Your path
    body = '''<div class="panel" id="path-box" aria-live="polite"><noscript><p>This page needs JavaScript to suggest a path. You can still read every lesson from the <a href="../lessons/">Lessons</a> page.</p></noscript></div>'''
    out["path/"] = page("path/", key="path", title="Your path", body=body,
                        intro="Answer 4 short questions. We'll choose the lessons that fit you and put them in order.",
                        desc="Answer 4 short questions and get a list of AI lessons that fits your experience and goals.")

    # Certificate
    body = '''<div id="cert-box"><noscript><p>This page needs JavaScript to show your certificate.</p></noscript></div>'''
    out["certificate/"] = page("certificate/", key="path", title="Your certificate", body=body, wide=False,
                               crumbs=[("Home", ""), ("Your path", "path/"), ("Certificate", None)],
                               intro="Type your name as you want it to appear, then save the certificate as a picture.",
                               desc=f"View and save your {SITE_NAME} certificate.")

    # Lessons map
    root = "../"
    body = (f'<div class="actions" id="lessons-action" style="margin-bottom:28px"></div>'
            f'<div class="modules-grid">{"".join(module_card(m, root) for m in course["modules"])}</div>')
    out["lessons/"] = page("lessons/", key="lessons", title="Lessons", body=body,
                           intro=f"{total_lessons} lessons in {len(course['modules'])} modules. Start with the foundations, then your duties and the everyday work. Module 5 covers practice areas and settings. Module 7 is optional, for technical readers. Module 8 is an advanced studio for people who already use AI at work.",
                           desc=f"All {total_lessons} lessons of {SITE_NAME}, a free course on AI for legal work, in plain English.")

    # Modules and reviews
    root = "../../"
    mods = course["modules"]
    for i, m in enumerate(mods):
        total = sum(l["time"] for l in m["lessons"])
        nav = ""
        if i:
            nav += f'<a class="prev" href="{root}modules/{mods[i-1]["slug"]}/"><span class="pager-dir">← Previous module</span><strong>{esc(mods[i-1]["title"])}</strong></a>'
        if i + 1 < len(mods):
            nav += f'<a class="next" href="{root}modules/{mods[i+1]["slug"]}/"><span class="pager-dir">Next module →</span><strong>{esc(mods[i+1]["title"])}</strong></a>'
        body = f'''<p class="meta c-{m["color"]}" style="margin-bottom:18px">{icon("clock", "ico-sm")} {len(m["lessons"])} lessons, about {total} minutes <span class="module-progress" data-module-progress="{m["id"]}"></span></p>
<div class="actions" style="margin-bottom:28px"><a class="btn-main" id="module-action" data-module="{m["id"]}" href="{root}lessons/{m["lessons"][0]["slug"]}/">Start this module →</a></div>
<section class="c-{m["color"]}" aria-labelledby="ml-h"><h2 id="ml-h" class="sr-only">Lessons in this module</h2>{lesson_list(m, root)}</section>
<p style="margin-top:22px"><a href="{root}modules/{m["slug"]}/review/">Recap and review quiz for this module</a></p>
<nav class="pager" aria-label="Modules" style="margin-top:36px">{nav}</nav>'''
        out[f"modules/{m['slug']}/"] = page(f"modules/{m['slug']}/", key="lessons", title=m["title"], body=body, wide=False,
                                            eyebrow=f"Module {m['id']} · {esc(m['level'])}", intro=esc(m["desc"]),
                                            crumbs=[("Home", ""), ("Lessons", "lessons/"), (f"Module {m['id']}", None)],
                                            desc=f"Module {m['id']} of {SITE_NAME}: {m['desc']}")
        root3 = "../../../"
        nxt = mods[i + 1] if i + 1 < len(mods) else None
        quizzes = "".join(
            f'<section class="quiz-block" data-correct="{l["quiz"]["correct"]}" data-shuffle aria-labelledby="rq{j}"><p class="label">Question {j + 1} of {len(m["lessons"])}</p><h3 id="rq{j}">{esc(l["quiz"]["q"])}</h3><div class="quiz-options">'
            + "".join(f'<button class="quiz-opt" type="button" data-opt="{k}"><span class="opt-letter" aria-hidden="true">{chr(65 + k)}</span><span>{esc(o)}</span></button>' for k, o in enumerate(l["quiz"]["opts"]))
            + f'</div><p class="quiz-feedback" role="status" aria-live="polite" data-feedback="{esc(l["quiz"]["feedback"])}"></p></section>'
            for j, l in enumerate(m["lessons"]))
        sc = m.get("scenario")
        if sc:
            quizzes += (f'<section class="quiz-block scenario" data-correct="{sc["correct"]}" data-shuffle aria-labelledby="rqs"><p class="label">Scenario</p><h3 id="rqs">{esc(sc["q"])}</h3><div class="quiz-options">'
                        + "".join(f'<button class="quiz-opt" type="button" data-opt="{k}"><span class="opt-letter" aria-hidden="true">{chr(65 + k)}</span><span>{esc(o)}</span></button>' for k, o in enumerate(sc["opts"]))
                        + f'</div><p class="quiz-feedback" role="status" aria-live="polite" data-feedback="{esc(sc["feedback"])}"></p></section>')
        action = (f'<a class="btn-main" href="{root3}modules/{nxt["slug"]}/">{"Extra module" if nxt["level"] == "Technical" else "Next module"}: {esc(nxt["title"])} →</a>'
                  if nxt else f'<a class="btn-main" href="{root3}path/">Back to your path →</a>')
        body = f'''<section aria-labelledby="recap-h"><h2 id="recap-h" class="sr-only">What you learned</h2><ul class="recap">{"".join(f"<li>{esc(r)}</li>" for r in m["recap"])}</ul></section>
<section class="review" data-review aria-labelledby="quiz-h"><h2 id="quiz-h" style="font-size:1.5rem">Review quiz</h2>
<p class="muted" style="margin:6px 0 4px">The first question from each lesson, with the answers in a new order, then a real-world scenario. If you miss one, you get a second try.</p>{quizzes}
<p class="review-score" role="status" aria-live="polite"></p></section>
<div class="lesson-end">{action}<nav class="pager" aria-label="Lessons"><a class="prev" href="{root3}lessons/{m["lessons"][-1]["slug"]}/"><span class="pager-dir">← Last lesson</span><strong>{esc(m["lessons"][-1]["title"])}</strong></a></nav></div>'''
        out[f"modules/{m['slug']}/review/"] = page(f"modules/{m['slug']}/review/", key="lessons", title=f"Review: {m['title']}", body=body, wide=False,
                                                   data={"module": m["id"]}, eyebrow=f"Module {m['id']} review",
                                                   intro="A short recap of the module, a question from each lesson and a scenario to apply what you learned. Answering again later helps you remember.",
                                                   crumbs=[("Home", ""), ("Lessons", "lessons/"), (f"Module {m['id']}", f"modules/{m['slug']}/"), ("Review", None)],
                                                   desc=f"Recap and review quiz for module {m['id']} of {SITE_NAME}: {m['title']}.")

    # Lessons
    for l in flat:
        rel, text = lesson_page(course, l, flat, manifest)
        out[rel] = text

    # Tools
    body = '''<div class="filters" id="tools-filter" role="group" aria-label="Show tools of one kind"></div>
<div class="tools-list" id="tools-grid"><p class="empty">Loading the list of tools…</p><noscript><p class="empty">This list needs JavaScript. Turn it on in your browser to see the list, which is checked every week.</p></noscript></div>'''
    out["tools/"] = page("tools/", key="tools", title="AI tools", body=body,
                         intro='AI tools built for legal work, plus popular general tools. Each one shows what it is good for, what it costs and something to try first. A listing is not a recommendation. Use only tools your employer or school has approved for client or graded work. <span class="status-pill catalog-status"></span>',
                         desc="A plain-English guide to legal AI tools and popular general AI tools: what each is good for, what it costs and a first thing to try. Checked every week.")
    nojs = '<noscript><p class="empty">This list needs JavaScript. Turn it on in your browser to see the list, which is checked every week.</p></noscript>'
    body = f'''<section class="models-part" aria-labelledby="news-h"><h2 id="news-h">What changed this quarter</h2>
<div id="model-news"><p class="empty">Loading…</p></div></section>
<section class="models-part" aria-labelledby="abilities-h"><h2 id="abilities-h">What today's models can do</h2>
<p class="muted">What the main models can do now, what it means for legal work and when each line was last checked. The <a href="../lessons/studio-test-a-new-model/">model testing studio</a> shows how to judge a new model on your own tasks.</p>
<div id="model-abilities"><p class="empty">Loading…</p></div></section>
<section class="models-part" aria-labelledby="timeline-h"><h2 id="timeline-h">The models that shaped AI</h2>
<div id="models-timeline"><p class="empty">Loading the list of models…</p>{nojs}</div></section>'''
    out["models/"] = page("models/", key="models", title="AI models", body=body,
                          intro=f'A model is the AI system inside an app. This page shows what changed lately, what today\'s models can do and the models that shaped AI, from 2017 to today. The lesson <a href="../lessons/choosing-an-ai-model/">Choosing an AI model</a> explains how they differ. <span class="status-pill catalog-status"></span>',
                          desc="What changed in AI models this quarter, what today's models can do for legal work, and a timeline of the models that shaped AI, in plain English. Checked every week.")

    # Glossary
    terms = sorted(course["glossary"], key=lambda g: g["term"].lower())
    groups = {}
    for g in terms:
        groups.setdefault(g["term"][0].upper(), []).append(g)
    items = "".join(f'<section class="gloss-group" aria-labelledby="gl-{k}"><h2 id="gl-{k}">{k}</h2><dl>'
                    + "".join(f'<div class="glossary-item" id="{gloss_id(g["term"])}"><dt>{esc(g["term"])}</dt><dd>{esc(g["def"])}</dd></div>' for g in v)
                    + '</dl></section>' for k, v in groups.items())
    body = f'''<div class="search">{icon("search", "ico-sm")}<label class="sr-only" for="glossary-search">Search the glossary</label><input type="search" id="glossary-search" placeholder="Search, for example: prompt" autocomplete="off"></div>
<p class="muted" id="glossary-count" role="status">{len(terms)} terms</p>
<div class="glossary-grid" id="glossary-grid">{items}</div>
<p class="empty" id="glossary-empty" hidden>No terms match. Try a shorter word.</p>'''
    out["glossary/"] = page("glossary/", key="glossary", title="Glossary", body=body,
                            intro="Every AI and legal term used in this course, in plain English.",
                            desc=f"Plain-English meanings of {len(terms)} AI words, from AI agent to token.")

    # Resources
    resources = load_resources()
    rows = "".join(f'<li><a href="{r["slug"]}/"><span class="toc-text"><strong>{esc(r["title"])}</strong><span>{esc(r["intro"])}</span></span></a></li>' for r in resources)
    body = f'<ul class="module-toc resource-list">{rows}</ul><p class="muted" style="margin-top:18px">Each resource has a Print button and prints cleanly on one or two pages. They are general education, not legal advice. Adapt them to your own rules.</p>'
    out["resources/"] = page("resources/", key="resources", title="Resources", body=body,
                             intro="Printable checklists and templates for using AI in legal work.",
                             desc="Free printable resources for AI in legal work: an AI use checklist, a citation checking worksheet, vendor questions, a sample AI policy, bar guidance, client disclosure wording and an MCP server checklist.")
    for r in resources:
        rel = f"resources/{r['slug']}/"
        rbody = (f'<p class="lesson-tools no-print-top"><button class="link-btn" type="button" data-print>Print or save as a PDF</button> · '
                 f'<a href="{esc(correction_url(r["title"], SITE_URL + rel))}" target="_blank" rel="noopener">Report a correction<span class="sr-only"> (opens GitHub in a new tab)</span></a></p>'
                 f'<p class="print-only print-head">{SITE_NAME} · {SITE_URL}{rel} · Content last reviewed {REVIEWED}</p>'
                 f'<div class="prose resource">{resolve_links(r["body"], "../../", course)}</div>')
        out[rel] = page(rel, key="resources", title=r["title"], body=rbody, wide=False, intro=esc(r["intro"]),
                        crumbs=[("Home", ""), ("Resources", "resources/"), (r["title"], None)], desc=r["desc"])

    # Practice lab
    pr = json.load(open(os.path.join(SRC, "practice.json"), encoding="utf-8"))
    cc, dg = pr["citation_check"], pr["decision_guide"]
    cards = (f'<ul class="module-toc resource-list practice-list">'
             f'<li><a href="citation-check/"><span class="toc-text"><strong>{esc(cc["title"])}</strong><span>{esc(cc["intro"])}</span></span></a></li>'
             f'<li><a href="can-i-use-ai/"><span class="toc-text"><strong>{esc(dg["title"])}</strong><span>{esc(dg["intro"])}</span></span></a></li>'
             f'<li><a href="matter-file/"><span class="toc-text"><strong>Studio matter file</strong><span>The made-up case file used in the advanced AI studio lessons in module 8.</span></span></a></li></ul>'
             '<p class="muted" style="margin-top:18px">The exercises run in your browser. Nothing you choose is sent anywhere. Everything in them is made up.</p>')
    out["practice/"] = page("practice/", key="practice", title="Practice lab", body=cards,
                            intro="Hands-on exercises for two skills that matter most: checking AI research and deciding when AI is safe to use.",
                            desc=f"Hands-on exercises from {SITE_NAME}: spot the fake citation, and decide whether you can use AI for a task.")

    def italic_name(c):
        name, rest = c.split(", ", 1)
        return f"<em>{esc(name)}</em>, {esc(rest)}"

    def cite_span(m):
        n = int(m.group(1))
        return f'<span class="cite"><span class="cite-n">[{n}]</span> {italic_name(cc["citations"][n - 1]["cite"])}.</span>'

    paras = "".join("<p>" + re.sub(r"\{(\d)\}", cite_span, esc(ptxt)) + "</p>" for ptxt in cc["brief"])
    lib = "".join(f'<li class="lib-case{" warn" if c["warn"] else ""}" data-search="{esc((c["name"] + " " + c["cite"]).lower())}">'
                  f'<p class="lib-name"><em>{esc(c["name"])}</em>, {esc(c["cite"])}</p>'
                  f'<blockquote><p><span class="lib-page">At page {esc(c["page"])}:</span> "{esc(c["text"])}"</p></blockquote>'
                  f'<p class="lib-status"><strong>Citator:</strong> {esc(c["status"])}</p></li>' for c in cc["library"])
    opts_html = lambda name, opts, key, label: "".join(
        f'<label class="cite-opt"><input type="radio" name="{name}" value="{esc(o[key])}"> <span>{esc(o[label])}</span></label>' for o in opts)
    qs = "".join(f'<fieldset class="cite-q" data-n="{i}"><legend><span class="cite-n">[{i}]</span> {italic_name(c["cite"])}</legend>'
                 f'<div class="cite-opts">{opts_html(f"cite{i}", cc["choices"], "id", "label")}</div><p class="cite-feedback" hidden></p></fieldset>'
                 for i, c in enumerate(cc["citations"], 1))
    data = json.dumps({"answers": [c["answer"] for c in cc["citations"]], "why": [c["why"] for c in cc["citations"]],
                       "labels": {o["id"]: o["label"] for o in cc["choices"]}}, ensure_ascii=False).replace("</", "<\\/")
    body = (f'<div class="callout"><p class="label">Made-up law</p><p>{esc(cc["note"])}</p></div>'
            f'<div class="practice-two">'
            f'<section class="brief-box" aria-labelledby="brief-h"><h2 id="brief-h">The brief</h2><p class="brief-title">{esc(cc["brief_title"])}</p>{paras}</section>'
            f'<section class="library-box" aria-labelledby="lib-h"><h2 id="lib-h">Case library and citator</h2>'
            f'<div class="search">{icon("search", "ico-sm")}<label class="sr-only" for="lib-search">Search the case library</label>'
            f'<input type="search" id="lib-search" placeholder="Search by case name or citation" autocomplete="off"></div>'
            f'<p class="muted" id="lib-count" role="status"></p><ul class="lib-list">{lib}</ul></section></div>'
            f'<form class="cite-form" id="cite-form" novalidate><h2>Check each citation</h2>'
            f'<p>For each citation in the brief, pick what you found in the library.</p>{qs}'
            f'<div class="cite-actions"><button class="btn-main" type="submit">Check my answers</button> '
            f'<button class="btn-secondary" type="button" id="cite-reset" hidden>Try again</button></div>'
            f'<p class="cite-result" id="cite-result" role="status" aria-live="polite"></p></form>'
            f'<p>The lesson <a href="../../lessons/checking-ai-legal-research/">Checking AI legal research</a> covers the full routine, and the '
            f'<a href="../../resources/citation-worksheet/">citation checking worksheet</a> is a printable version for real work.</p>'
            f'<script type="application/json" id="cite-data">{data}</script>')
    out["practice/citation-check/"] = page("practice/citation-check/", key="practice", title=cc["title"], body=body, intro=esc(cc["intro"]),
                                           crumbs=[("Home", ""), ("Practice", "practice/"), (cc["title"], None)], desc=cc["desc"],
                                           scripts=("assets/practice.js",))
    fs = "".join(f'<fieldset class="dg-q" data-id="{q["id"]}" data-when="{esc(q.get("when", ""))}"><legend>{esc(q["q"])}</legend>'
                 f'<div class="cite-opts">{opts_html(q["id"], q["opts"], "v", "label")}</div></fieldset>' for q in dg["questions"])
    body = (f'<div class="callout"><p class="label">General education</p><p>{esc(dg["note"])}</p></div>'
            f'<form class="dg-form" id="dg-form" novalidate>{fs}'
            f'<div class="cite-actions"><button class="btn-main" type="submit">See my answer</button> '
            f'<button class="btn-secondary" type="button" id="dg-reset" hidden>Start again</button></div>'
            f'<p class="cite-result" id="dg-missing" role="status" aria-live="polite"></p></form>'
            f'<section class="dg-result" id="dg-result" tabindex="-1" hidden></section>'
            f'<p class="muted">The lessons <a href="../../lessons/confidentiality-and-privilege/">Confidentiality and privilege</a>, '
            f'<a href="../../lessons/courts-and-ai/">Courts, candor and AI rules</a> and <a href="../../lessons/supervising-ai-use/">Supervising AI use</a> '
            f'explain the rules behind each answer.</p>')
    out["practice/can-i-use-ai/"] = page("practice/can-i-use-ai/", key="practice", title=dg["title"], body=body, intro=esc(dg["intro"]),
                                         crumbs=[("Home", ""), ("Practice", "practice/"), (dg["title"], None)], desc=dg["desc"],
                                         scripts=("assets/practice.js",))

    mf = open(os.path.join(SRC, "matter-file.html"), encoding="utf-8").read()
    mm_ = re.match(r"\s*<!--(.*?)-->(.*)", mf, re.S)
    mmeta = json.loads(mm_.group(1))
    mbody = f'<div class="prose matter">{mm_.group(2).strip()}</div><p>Studios that use this file: ' + ", ".join(
        f'<a href="../../lessons/{l["slug"]}/">{esc(l["title"])}</a>' for m in course["modules"] if m["slug"] == "ai-studio" for l in m["lessons"]) + ".</p>"
    out["practice/matter-file/"] = page("practice/matter-file/", key="practice", title=mmeta["title"], body=mbody, wide=False, intro=esc(mmeta["intro"]),
                                        crumbs=[("Home", ""), ("Practice", "practice/"), ("Studio matter file", None)], desc=mmeta["desc"])

    # How this course was checked
    hv = open(os.path.join(SRC, "how-verified.html"), encoding="utf-8").read()
    hm = re.match(r"\s*<!--(.*?)-->(.*)", hv, re.S)
    hmeta = json.loads(hm.group(1))
    au = course["author"]
    hbody = (f'<div class="prose">{hm.group(2).strip()}'
             f'<p class="muted">{esc(au["name"])}, author of this course. Last reviewed {REVIEWED}.</p></div>')
    out["about/how-verified/"] = page("about/how-verified/", key="about", title=hmeta["title"], body=hbody, wide=False, intro=esc(hmeta["intro"]),
                                      crumbs=[("Home", ""), ("About", "about/"), (hmeta["title"], None)], desc=hmeta["desc"])

    # What changed
    changes = json.load(open(os.path.join(SRC, "changes.json"), encoding="utf-8"))
    slug_title = {l["slug"]: l["title"] for m in course["modules"] for l in m["lessons"]}
    def fmt_day(d):
        y, mo, da = (int(x) for x in d.split("-"))
        return f"{['January','February','March','April','May','June','July','August','September','October','November','December'][mo - 1]} {da}, {y}"
    rows = ""
    for c in changes:
        links = ", ".join(f'<a href="../lessons/{s}/">{esc(slug_title[s])}</a>' for s in c.get("lessons", []))
        rows += (f'<li class="change"><p class="change-date"><time datetime="{c["date"]}">{fmt_day(c["date"])}</time></p>'
                 f'<h2>{esc(c["title"])}</h2><ul>' + "".join(f"<li>{esc(x)}</li>" for x in c["items"]) + "</ul>"
                 + (f'<p class="change-lessons">Lessons: {links}</p>' if links else "") + "</li>")
    body = (f'<ol class="changes">{rows}</ol>'
            '<p class="muted">The <a href="../tools/">AI tools</a> and <a href="../models/">AI models</a> lists are checked every week, and the laws, '
            'rules and cases the lessons rely on are checked every month. Changes that affect a lesson are listed here. <a href="../about/how-verified/">How the course is checked</a>.</p>')
    out["changes/"] = page("changes/", key="about", title="What changed", body=body, wide=False,
                           intro="Changes to the lessons, newest first, including updates to the laws, rules and cases they cover.",
                           desc=f"A dated list of changes to {SITE_NAME}, including law and court rule updates.")

    # Search
    entries = []
    for mm in course["modules"]:
        entries.append({"t": f"Module {mm['id']}: {mm['title']}", "u": f"modules/{mm['slug']}/", "k": "Module", "d": mm["desc"], "x": " ".join(mm["recap"])})
        for l in mm["lessons"]:
            entries.append({"t": l["title"], "u": f"lessons/{l['slug']}/", "k": "Lesson", "m": f"Module {mm['id']}: {mm['title']}", "d": l["intro"],
                            "x": plain(l["body"]) + " " + plain(l.get("tech", "")) + " " + l["quiz"]["q"] + " " + " ".join(x["title"].replace("*", "") for x in l.get("sources", []))})
    for r in resources:
        entries.append({"t": r["title"], "u": f"resources/{r['slug']}/", "k": "Resource", "d": r["intro"], "x": plain(r["body"])})
    entries.append({"t": hmeta["title"], "u": "about/how-verified/", "k": "Page", "d": hmeta["intro"], "x": plain(hm.group(2))})
    entries.append({"t": cc["title"], "u": "practice/citation-check/", "k": "Practice", "d": cc["intro"], "x": "fake citation hallucination citator overruled misquote exercise"})
    entries.append({"t": dg["title"], "u": "practice/can-i-use-ai/", "k": "Practice", "d": dg["intro"], "x": "confidentiality approved tool protective order court rules decision guide"})
    for g in terms:
        entries.append({"t": g["term"], "u": f"glossary/#{gloss_id(g['term'])}", "k": "Glossary", "d": g["def"], "x": ""})
    global SEARCH_INDEX
    SEARCH_INDEX = [{k: (smart_text(v) if isinstance(v, str) and k != "u" else v) for k, v in e.items()} for e in entries]
    body = f'''<form class="search big-search" role="search" action="./" onsubmit="return false">{icon("search", "ico-sm")}<label class="sr-only" for="site-search">Search lessons, resources and the glossary</label><input type="search" id="site-search" name="q" placeholder="Try: privilege, Rule 11, hallucination" autocomplete="off"></form>
<p class="muted" id="search-count" role="status" aria-live="polite"></p>
<ol class="search-results" id="search-results"></ol>
<noscript><p>Search needs JavaScript. You can browse the <a href="../lessons/">Lessons</a> and <a href="../glossary/">Glossary</a> pages instead.</p></noscript>'''
    out["search/"] = page("search/", key="search", title="Search", body=body, wide=False, scripts=("assets/search-index.js",),
                          intro="Search every lesson, resource and glossary term.",
                          desc=f"Search all lessons, resources and glossary terms in {SITE_NAME}.")

    # About
    body = f'''<div class="prose">
<h2>What this site is</h2>
<p>{SITE_NAME} is a free course about artificial intelligence for legal work. It is for law students, lawyers, paralegals, legal staff and legal technologists. It has {total_lessons} short lessons in {len(course["modules"])} modules, with real legal examples such as court sanctions for fake AI citations and the American Bar Association's ethics opinion on AI. Each lesson has a prompt to try in a real AI tool, three to five questions based on real situations and a printable checklist. Lessons on duties, everyday work and practice areas follow the same pattern: the task, the rules, how it goes wrong and how to do it safely. There is no account, no fee and no advertising.</p>
<p>You can follow one of 4 learning paths, or read the lessons in any order. A short placement check lets you skip lessons you already know. When you finish a path, or the whole course, you can save a certificate.</p>
<h2>How it stays up to date</h2>
<p>Every week, the lists on the <a href="../tools/">AI tools</a> and <a href="../models/">AI models</a> pages are checked for new releases and changes. Each change has to be confirmed by the company's own announcement or by two trusted news sites. The "last checked" date on those pages shows when the last check happened. <span class="status-pill catalog-status"></span></p>
<p>The weekly check also flags lessons that may be out of date, so they can be fixed. Once a month, a second check looks at the court rulings, court rules, ethics opinions and laws the lessons rely on and reports any changes, so the lessons can be updated.</p>
<h2>Your progress stays in your browser</h2>
<p>Your progress, your learning path, your certificates and your read-aloud settings are saved in this browser, on this device. They are not sent to anyone. If you clear your browser data, or use another device or browser, your progress will not be there unless you move it with a progress code.</p>
<p>To clear your progress yourself, use <strong>Start over</strong> at the bottom of any page.</p>
<h2 id="move">Move your progress to another device</h2>
<p>A progress code is a line of text that holds your progress, path, certificates and settings. Copy it here, send it to yourself, for example by email, and paste it into this page on your other device. The code is not stored anywhere except where you put it.</p>
<div class="move-box" data-move>
<div class="move-step"><button class="btn-secondary" type="button" id="move-copy">Copy my progress code</button>
<label class="sr-only" for="move-out">Your progress code</label><textarea id="move-out" class="move-code" rows="3" readonly hidden></textarea></div>
<div class="move-step"><label for="move-in"><strong>Paste a progress code from another device</strong></label>
<textarea id="move-in" class="move-code" rows="3" spellcheck="false" autocomplete="off"></textarea>
<button class="btn-secondary" type="button" id="move-load">Add this progress</button></div>
<p class="move-status" id="move-status" role="status" aria-live="polite"></p>
<p class="muted">Adding a code keeps what this browser already has and adds the lessons and certificates from the code.</p>
</div>
<p>The fonts on this site come from Google Fonts, so your browser asks Google's servers for them. Links to AI tools take you to other companies' websites, which have their own privacy rules.</p>
<h2>Listening to lessons</h2>
<p>Every lesson has a Listen button. The recorded voice ({VOICE_NAME}) was made with Speechify, a text-to-speech service. You can also choose one of the voices built into your device. Voices with names like Natural, Neural, Premium, Enhanced or Siri usually sound the most human.</p>
<h2>Not legal advice</h2>
<p>The lessons are general education. They are not legal advice, and they do not create a lawyer-client relationship. Most examples come from the United States. Ethics rules, court rules and AI laws differ by country, state and court, and they change often. Check the current rules that apply to you.</p>
<p>Completing the course does not earn continuing legal education (CLE) credit.</p>
<h2>Corrections</h2>
<p>If you spot a mistake or an out-of-date rule, use <strong>Report a correction</strong> at the end of any lesson or at the bottom of any page. It opens a short form on GitHub, which needs a free GitHub account. Please include a source if you have one.</p>
<h2>Sources</h2>
<p>Every lesson ends with a list of sources: court decisions, laws and rules, ethics opinions and peer-reviewed research. <a href="how-verified/">How this course was checked</a> explains how each source was found and checked, and how AI was used to build the course.</p>
</div>'''
    out["about/"] = page("about/", key="about", title="About this site", body=body, wide=False,
                         intro=f"What {SITE_NAME} is, how it stays up to date, and what happens to your progress.",
                         desc=f"What {SITE_NAME} is, how its lists of AI tools and models are kept up to date, and how your progress stays in your browser.")

    # 404 (served for any missing address, so it uses absolute links)
    body = f'<p class="page-intro" style="margin-bottom:22px">The address may be mistyped, or the page may have moved.</p><div class="actions"><a class="btn-main" href="{BASE_PATH}lessons/">See all lessons →</a><a class="btn-secondary" href="{BASE_PATH}">Go to the home page</a></div>'
    out["404"] = page("404", key="none", title="Page not found", body=body, root=BASE_PATH, desc="This page could not be found.")
    return out

def _smart_data(x):
    if isinstance(x, str): return smart_text(x)
    if isinstance(x, list): return [_smart_data(v) for v in x]
    if isinstance(x, dict): return {k: (v if k in ("slug", "id", "color", "steps", "correct", "minutes") else _smart_data(v)) for k, v in x.items()}
    return x

def load_resources():
    out = []
    folder = os.path.join(SRC, "resources")
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".html"):
            continue
        raw = open(os.path.join(folder, f), encoding="utf-8").read()
        m = re.match(r"\s*<!--(.*?)-->(.*)", raw, re.S)
        meta = json.loads(m.group(1)); meta["body"] = m.group(2).strip()
        out.append(meta)
    return out

def plain(h):
    h = re.sub(r"\[\[\d+\]\]", "", h)
    return clean(html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style|svg|sup)[\s\S]*?</\1>", " ", h))))

def gloss_id(term):
    return "term-" + re.sub(r"[^a-z0-9]+", "-", term.lower()).strip("-")

def course_js(course):
    data = {
        "modules": [{"id": m["id"], "slug": m["slug"], "title": m["title"], "color": m["color"], "level": m["level"],
                     "lessons": [{"slug": l["slug"], "title": l["title"], "time": l["time"], "quiz": l["quiz"]} for l in m["lessons"]], "scenario": m.get("scenario")}
                    for m in course["modules"]],
        "paths": course["paths"], "questions": course["questions"], "history": course.get("layout_history", {}),
    }
    data = _smart_data(data)
    return "window.COURSE = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"

def asset_version():
    h = hashlib.sha1()
    for f in ("assets/site.css", "assets/app.js", "assets/practice.js", "src/practice.json"):
        p = os.path.join(ROOT, f)
        if os.path.exists(p):
            h.update(open(p, "rb").read())
    h.update(open(os.path.join(SRC, "course.json"), "rb").read())
    return h.hexdigest()[:8]

def main():
    global ASSET_V
    course = load_course()
    for d in GENERATED:
        shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)
    write("assets/course.js", course_js(course))
    ASSET_V = asset_version()
    pages = build_pages(course)
    write("assets/search-index.js", "window.SEARCH_INDEX = " + json.dumps(SEARCH_INDEX, ensure_ascii=False, separators=(",", ":")) + ";\n")
    for rel, text in pages.items():
        write("404.html" if rel == "404" else rel + "index.html", text)
    # Lesson addresses that changed when the course was refocused on legal work. Old links keep working.
    for old, new in REDIRECTS.items():
        write(f"lessons/{old}/index.html", f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>This lesson has moved</title>
<meta name="robots" content="noindex"><link rel="canonical" href="{SITE_URL}lessons/{new}/">
<meta http-equiv="refresh" content="0; url=../{new}/"><script>location.replace("../{new}/" + location.hash)</script></head>
<body><p>This lesson has moved to <a href="../{new}/">a new address</a>.</p></body></html>
''')
    # Module addresses that changed when the course was reordered around legal work (December 2026).
    for old, new in course.get("module_redirects", {}).items():
        for sub, depth in (("", "../"), ("review/", "../../")):
            write(f"modules/{old}/{sub}index.html", f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>This module has moved</title>
<meta name="robots" content="noindex"><link rel="canonical" href="{SITE_URL}modules/{new}/{sub}">
<meta http-equiv="refresh" content="0; url={depth}{new}/{sub}"><script>location.replace("{depth}{new}/{sub}" + location.hash)</script></head>
<body><p>This module has moved to <a href="{depth}{new}/{sub}">a new address</a>.</p></body></html>
''')
    sitemap = "".join(f"<url><loc>{SITE_URL}{'' if rel == '' else rel}</loc></url>\n" for rel in sorted(pages) if rel not in ("404", "certificate/", "search/"))
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + sitemap + "</urlset>\n")
    flat = [l for m in course["modules"] for l in m["lessons"]]
    print(f"built {len(pages)} pages: {len(flat)} lessons, {len(course['modules'])} modules")
    return course

ASSET_V = "0"
SEARCH_INDEX = []
if __name__ == "__main__":
    main()
