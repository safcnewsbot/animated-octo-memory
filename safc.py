import json, os, re, subprocess, time, urllib.request
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

SITE = "https://www.safc.com"
ARTICLE = re.compile(r"/news/20\d\d/[a-z]+/\d{1,2}/[A-Za-z0-9_%-]+")
SEEN = Path("seen.json")
SAMPLE = "sample-9"
WEBHOOK = os.environ["DISCORD_WEBHOOK"]
AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
# words to look for, emoji, tag shown before the headline
LABELS = [
    (r"ticket", "🎟️", "TICKETS"),
    (r"injur", "🤕", "INJURY"),
    (r"fitness", "🤕", "FITNESS"),
    (r"team[ -]news", "📋", "TEAM NEWS"),
    (r"rescheduled|\bmoved\b|postponed|rearranged|new[ -]date", "📅", "NEW DATE"),
]
# used when nothing above matches
OTHER = ("🔴⚪", "NEWS")
# likely women's stories get this tag instead
WOMEN_TAG = ("♀️", "WOMEN")
WOMEN_WORDS = r"\bwomen|\blasses\b"
WOMEN_PAGE = "/news/women-news"
# featured stories at the top of every category page
FEATURED = 4

def load(url):
    return subprocess.run(
        ["google-chrome", "--headless=new", "--disable-gpu",
         "--virtual-time-budget=20000", "--user-agent=" + AGENT,
         "--dump-dom", url],
        capture_output=True, text=True, timeout=120).stdout

def links_on(page):
    return list(dict.fromkeys(ARTICLE.findall(load(SITE + page))))

def plain(fragment):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", fragment)).split())

def tidy(text):
    return " ".join(text.split()).casefold()

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}
        self.images = []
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
    return title or path.rstrip("/").split("/")[-1].replace("-", " ").capitalize()

def labelled(path, title, summary):
    emoji, tag = OTHER
    if path in womens or re.search(WOMEN_WORDS, f"{title} {summary or ''}", re.I):
        emoji, tag = WOMEN_TAG
    else:
        for words, label_emoji, label_tag in LABELS:
            if re.search(words, title, re.I):
                emoji, tag = label_emoji, label_tag
                break
    text = f"{emoji} {tag}: {title.upper()}"
    return text.replace("[", "(").replace("]", ")")

def picture(page, title):
    links = []
    for image in page.images:
        if tidy(image.get("alt") or "") == tidy(title):
            source = f'{image.get("srcset") or ""} {image.get("src") or ""}'
            links += re.findall(r"https://\S+?\.(?:webp|png|jpe?g|gif)", source)
    wide = [link for link in links if "1200x675" in link]
    return (wide or links or [None])[0]

def download(link):
    try:
        req = urllib.request.Request(link, headers={"User-Agent": AGENT, "Referer": SITE + "/"})
        with urllib.request.urlopen(req, timeout=30) as reply:
            data = reply.read()
        print(f"Picture downloaded: {len(data)} bytes")
        return "picture." + link.rsplit(".", 1)[1], data
    except Exception as error:
        print(f"Picture download failed: {error}")
        return None

def first_line(html):
    start = html.find("<h1")
    if start < 0:
        return None
    for para in re.findall(r"<p[ >].*?</p>", html[start:], re.S):
        text = plain(para)
        if len(text) > 60 and "cookie" not in text.lower():
            return text if len(text) <= 200 else text[:200].rsplit(" ", 1)[0] + "…"
    return None

def send(payload, file=None):
    payload["username"] = "SAFC News"
    body = json.dumps(payload).encode()
    kind = "application/json"
    if file:
        name, data = file
        edge = "safcnewsboundary"
        start = f'--{edge}\r\nContent-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json\r\n\r\n'
        middle = f'\r\n--{edge}\r\nContent-Disposition: form-data; name="files[0]"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'
        body = start.encode() + body + middle.encode() + data + f"\r\n--{edge}--\r\n".encode()
        kind = f"multipart/form-data; boundary={edge}"
    headers = {"User-Agent": "safc-news-alerts", "Content-Type": kind}
    req = urllib.request.Request(WEBHOOK, body, headers)
    urllib.request.urlopen(req, timeout=60).close()
    time.sleep(2)

def post(path):
    url = SITE + path
    try:
        html = load(url)
        page = Page()
        page.feed(html)
        title = headline(html, page, path)
        card = {"color": 0xEB172B}
        summary = first_line(html)
        if summary:
            card["description"] = summary
        link = picture(page, title)
        print(f"Picture link: {link}")
        file = download(link) if link else None
        if file:
            card["image"] = {"url": "attachment://" + file[0]}
        if not summary and not file:
            card["description"] = url
        message = f"**[{labelled(path, title, summary)}](<{url}>)**"
        send({"content": message[:2000], "embeds": [card]}, file)
    except Exception as error:
        print(f"Card failed for {path}: {error}")
        send({"content": url})

def save(seen):
    paths = [p for p in seen if p.startswith("/")]
    SEEN.write_text(json.dumps([SAMPLE] + paths[-500:]))

found = links_on("/news/")
print(f"Found {len(found)} article links")
if not found:
    raise SystemExit("No articles found")

if not SEEN.exists():
    send({"content": f"SAFC news alerts are set up. Watching {len(found)} current articles."})
    save(found)
else:
    seen = json.loads(SEEN.read_text())
    new = [p for p in found if p not in seen]
    if SAMPLE not in seen and not new:
        new = [found[0]]
    womens = set(links_on(WOMEN_PAGE)[FEATURED:]) if new else set()
    for path in reversed(new):
        post(path)
        seen.append(path)
        save(seen)
    save(seen)
