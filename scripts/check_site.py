#!/usr/bin/env python3
"""Check the whole site without a browser. Run it after every change, and on GitHub after every push.

Usage: python3 scripts/check_site.py
It rebuilds the site, then checks:
  1. catalog.json (the AI tools and models lists), using scripts/check_catalog.py
  2. every lesson: 3 to 5 questions with valid answers, a checklist, https sources and footnotes that point to a source
  3. every link between pages of the site resolves to a real page or anchor
  4. the published pages match the source files (nobody forgot to run the build)
Exits with status 1 and lists every problem if anything is wrong.
"""
import json, os, re, subprocess, sys
from html.parser import HTMLParser
from urllib.parse import urlparse, unquote, urldefrag

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
problems = []
bad = problems.append

def run(cmd):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()

code, out = run([sys.executable, "build.py"])
if code:
    sys.exit(f"The build failed:\n{out}")
print(out.splitlines()[-1] if out else "built")

code, out = run([sys.executable, "scripts/check_catalog.py"])
if code:
    bad("catalog.json: " + out.replace("\n", " "))

# Lessons
L = os.path.join(ROOT, "src", "lessons")
for f in sorted(os.listdir(L)):
    if not re.fullmatch(r"\d+-\d+\.html", f):
        continue
    raw = open(os.path.join(L, f), encoding="utf-8").read()
    m = re.match(r"\s*<!--(.*?)-->(.*)", raw, re.S)
    try:
        d = json.loads(m.group(1))
    except Exception as e:
        bad(f"{f}: the JSON at the top is not valid ({e})"); continue
    qs = ([d["quiz"]] if d.get("quiz") else []) + d.get("scenarios", [])
    if not 3 <= len(qs) <= 5:
        bad(f"{f}: has {len(qs)} questions; expected 3 to 5")
    for i, q in enumerate(qs, 1):
        if not (isinstance(q.get("correct"), int) and 0 <= q["correct"] < len(q.get("opts", []))):
            bad(f"{f}: question {i} has an invalid right answer")
        if not q.get("feedback"):
            bad(f"{f}: question {i} has no feedback")
    if not d.get("checklist"):
        bad(f"{f}: no checklist")
    srcs = d.get("sources", [])
    for s in srcs:
        if not str(s.get("url", "")).startswith("https://"):
            bad(f"{f}: source without an https address: {s.get('title', '')[:60]}")
    for n in {int(x) for x in re.findall(r"\[\[(\d+)\]\]", m.group(2))}:
        if not 1 <= n <= len(srcs):
            bad(f"{f}: footnote [[{n}]] has no matching source")

# Links between pages
class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.links, self.ids = [], set()
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        for k in ("href", "src"):
            if a.get(k):
                self.links.append(a[k])

skip = {".git", "src", "scripts", "docs", "node_modules"}
pages = {}
for dp, dns, fns in os.walk(ROOT):
    dns[:] = [d for d in dns if d not in skip]
    for fn in fns:
        if fn.endswith(".html"):
            p = os.path.join(dp, fn)
            parser = Links(); parser.feed(open(p, encoding="utf-8").read())
            pages[os.path.relpath(p, ROOT)] = parser
for rel, parser in pages.items():
    for link in parser.links:
        u = urlparse(link)
        if u.scheme or link.startswith(("mailto:", "tel:", "data:", "javascript:", "//")):
            continue
        path, frag = urldefrag(link)
        target = os.path.normpath(os.path.join(os.path.dirname(rel), unquote(path.split("?")[0]))) if path else rel
        if path.endswith("/") or (path and os.path.isdir(os.path.join(ROOT, target))):
            target = os.path.join(target, "index.html")
        if not os.path.exists(os.path.join(ROOT, target)):
            if rel == "404.html":
                continue  # the 404 page uses links from the site root
            bad(f"{rel}: broken link {link}")
        elif frag and target in pages and frag not in pages[target].ids:
            bad(f"{rel}: link {link} points to a missing anchor")

# Published pages match the source
code, out = run(["git", "status", "--porcelain"])
if code == 0 and os.environ.get("CI"):
    changed = [l[3:] for l in out.splitlines() if l and not l[3:].startswith(("src/", "scripts/", "docs/"))]
    if changed:
        bad("these published files differ from a fresh build (run python3 build.py and commit): " + ", ".join(changed[:10]))

if problems:
    print(f"{len(problems)} problem(s):")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print(f"Site is OK: {len(pages)} pages, every lesson and link checked.")
