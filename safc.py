"""Posts new safc.com news articles to Discord."""
import json, os, re, subprocess, time, urllib.request
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

# ---------- settings you might want to change ----------

# words to look for in the headline, emoji, tag (first match wins)
LABELS = [
    (r"^red (&|and) white\b", "📖", "PROGRAMME"),
    (r"^preview\b", "🔮", "PREVIEW"),
    (r"^(match )?report\b", "📝", "REPORT"),
    (r"live coverage|(how|where) to watch", "📺", "COVERAGE"),
    (r"ticket|payment", "🎟️", "TICKETS"),
    (r"injur", "🤕", "INJURY"),
    (r"fitness", "🤕", "FITNESS"),
    (r"team\W+news|\bmakes\b.*\bchanges?\b|\bunchanged\b|starting (xi|line[- ]?up)\b",
     "📋", "TEAM NEWS"),
    (r"rescheduled|\bmoved\b|postponed|rearranged|new[ -]date", "📅", "NEW DATE"),
]
REACTION_TAG = ("🎙️", "REACTION")  # 'Name: what they said'
OTHER = ("🔴⚪", "NEWS")          # when nothing above matches
WOMEN_TAG = ("♀️", "WOMEN")       # women's stories
WOMEN_WORDS = r"\bwomen|\blasses\b"  # only used if an article has no Men/Women label
BUTTON = "Read on safc.com"

# ---------- fixed details ----------

SITE = "https://www.safc.com"
NEWS_PAGE = "/news/"
WOMEN_PAGE = "/news/women-news"
FEATURED = 4                      # stories at the top of every news tab
ARTICLE = re.compile(r"/news/20\d\d/[a-z]+/\d{1,2}/[A-Za-z0-9_%-]+")
# the site's own label, such as 'Men | 9 hours ago'
SECTION = re.compile(
    r"\b(Men|Women)\b\s*[|•·]?\s*(?:\d+|an?)\s+(?:second|minute|hour|day|week|month|year)s?\s+ago",
    re.I)
SEEN = Path("seen.json")
WEBHOOK = os.environ["DISCORD_WEBHOOK"]
AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"

# ---------- reading the website ----------

def load(url):
    """Open a page in Chrome and return it once it has filled in."""
    return subprocess.run(
        ["google-chrome", "--headless=new", "--disable-gpu",
         "--virtual-time-budget=20000", "--user-agent=" + AGENT,
         "--dump-dom", url],
        capture_output=True, text=True, timeout=120).stdout

def links_on(page):
    return list(dict.fromkeys(ARTICLE.findall(load(SITE + page))))

def plain(fragment):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", fragment)).split())

class Page(HTMLParser):
    """Collects the preview details and images from an article."""
    def __init__(self, html):
        super().__init__()
        self.meta = {}
        self.images = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        key = a.get("property") or a.get("name")
        if tag == "meta" and key and a.get("content"):
            self.meta[key] = a["content"]
        if tag == "img":
            self.images.append(a)

def headline(html, page, path):
    heading = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    title = page.meta.get("og:title") or (plain(heading.group(1)) if heading else "")
    title = title.replace(" - Sunderland AFC", "").strip()
    return title or path.rstrip("/").split("/")[-1].replace("-", " ")

def first_line(html):
    start = html.find("<h1")
    if start < 0:
        return ""
    for para in re.findall(r"<p[ >].*?</p>", html[start:], re.S):
        text = plain(para)
        if len(text) > 60 and "cookie" not in text.lower():
            return text if len(text) <= 200 else text[:200].rsplit(" ", 1)[0] + "…"
    return ""

def section(html):
    """Return 'Men' or 'Women' from the label nearest the headline, or None."""
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    heading = re.search(r"<h1[^>]*>.*?</h1>", html, re.S)
    if not heading:
        return None
    before = plain(html[max(0, heading.start() - 3000):heading.start()])
    after = plain(html[heading.end():heading.end() + 3000])
    found = [(len(before) - m.end(), m.group(1)) for m in SECTION.finditer(before)]
    found += [(m.start(), m.group(1)) for m in SECTION.finditer(after)]
    if not found:
        print(f"Text after headline: {after[:200]}")
        return None
    return min(found)[1].title()

def is_missing(title, summary):
    """True for the site's 'page not found' screen."""
    return title == "404" or summary.startswith("Sorry, it looks like the page")

def picture(page, title):
    """Find the image labelled with the headline."""
    wanted = " ".join(title.split()).casefold()
    links = []
    for image in page.images:
        if " ".join((image.get("alt") or "").split()).casefold() == wanted:
            source = f'{image.get("srcset") or ""} {image.get("src") or ""}'
            links += re.findall(r"https://\S+?\.(?:webp|png|jpe?g|gif)", source)
    wide = [link for link in links if "1200x675" in link]
    return (wide or links or [None])[0]

def download(link):
    if not link:
        print("No picture found")
        return None
    try:
        req = urllib.request.Request(link, headers={"User-Agent": AGENT, "Referer": SITE + "/"})
        with urllib.request.urlopen(req, timeout=30) as reply:
            return "picture." + link.rsplit(".", 1)[1], reply.read()
    except Exception as error:
        print(f"Picture download failed: {error}")
        return None

# ---------- choosing a tag ----------

def level(text):
    """Make apostrophes, spacing and capitals match."""
    return " ".join(text.replace("’", "'").split()).casefold()

def is_quote(title, summary):
    """True for 'Danso: ...' when Danso is also in the opening line."""
    match = re.match(r"\W*([^:()\d]{2,30}):\s", title)
    if not match:
        return False
    name = match.group(1)
    return len(name.split()) <= 3 and level(name) in level(summary)

def tag_for(title, summary, is_women):
    if is_women:
        return WOMEN_TAG
    start = re.sub(r"^\W+", "", title)
    for words, emoji, tag in LABELS:
        if re.search(words, start, re.I):
            return emoji, tag
    if is_quote(title, summary):
        return REACTION_TAG
    return OTHER

def without_repeat(title, tag):
    """Drop a leading 'Team News' or similar when the tag already says it."""
    words = r"\W+".join(map(re.escape, tag.split()))
    # needs punctuation or odd spacing after it, so 'Tickets on sale' stays whole
    start = rf"""^\W*(match )?{words}(?! \w)[^\w'"‘“]+"""
    shorter = re.sub(start, "", title, flags=re.I) or title
    return " ".join(shorter.split())

# ---------- posting to Discord ----------

def with_file(payload, file):
    """Package a message and a picture into one upload."""
    name, data = file
    edge = "safcnewsboundary"
    start = f'--{edge}\r\nContent-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json\r\n\r\n'
    middle = f'\r\n--{edge}\r\nContent-Disposition: form-data; name="files[0]"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'
    body = (start + json.dumps(payload) + middle).encode() + data + f"\r\n--{edge}--\r\n".encode()
    return body, f"multipart/form-data; boundary={edge}"

def send(payload, file=None):
    payload["username"] = "SAFC News"
    if file:
        body, kind = with_file(payload, file)
    else:
        body, kind = json.dumps(payload).encode(), "application/json"
    headers = {"User-Agent": "safc-news-alerts", "Content-Type": kind}
    req = urllib.request.Request(WEBHOOK + "?with_components=true", body, headers)
    urllib.request.urlopen(req, timeout=60).close()
    time.sleep(2)

def post(path, women_links):
    """Post one article. Returns False if it should be tried again later."""
    url = SITE + path
    try:
        html = load(url)
        page = Page(html)
        title = headline(html, page, path)
        summary = first_line(html)
        if is_missing(title, summary):
            print(f"Page not found, will retry: {path}")
            return False
        label = section(html)
        print(f"Label for {path}: {label or 'not found'}")
        if label:
            is_women = label == "Women"
        else:
            is_women = path in women_links or bool(re.search(WOMEN_WORDS, title, re.I))
        emoji, tag = tag_for(title, summary, is_women)
        shown = without_repeat(title, tag).upper()
        message = f"{emoji} {tag}: {shown}\n\n{summary}".strip()
        button = {"type": 2, "style": 5, "label": BUTTON, "url": url}
        send({"content": message[:2000],
              "components": [{"type": 1, "components": [button]}]},
             download(picture(page, title)))
    except Exception as error:
        print(f"Full post failed for {path}: {error}")
        send({"content": url})
    return True

# ---------- the run itself ----------

def save(seen):
    paths = [p for p in seen if p.startswith("/")]
    SEEN.write_text(json.dumps(paths[-500:]))

def main():
    found = links_on(NEWS_PAGE)
    print(f"Found {len(found)} article links")
    if not found:
        raise SystemExit("No articles found")

    if not SEEN.exists():
        send({"content": f"SAFC news alerts are set up. Watching {len(found)} current articles."})
        save(found)
        return

    seen = json.loads(SEEN.read_text())
    new = [p for p in found if p not in seen]
    if not new:
        return
    women_links = set(links_on(WOMEN_PAGE)[FEATURED:])
    for path in reversed(new):
        if post(path, women_links):
            seen.append(path)
            save(seen)

main()
