import json, os, re, subprocess, time, urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

SITE = "https://www.safc.com"
ARTICLE = re.compile(r"/news/20\d\d/[a-z]+/\d{1,2}/[A-Za-z0-9_%-]+")
SEEN = Path("seen.json")
WEBHOOK = os.environ["DISCORD_WEBHOOK"]
AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
LABELS = [("ticket", "🎟️"), ("injur", "🩹"), ("team news", "📋"), ("rescheduled", "📅")]

def load(url):
    return subprocess.run(
        ["google-chrome", "--headless=new", "--disable-gpu",
         "--virtual-time-budget=20000", "--user-agent=" + AGENT,
         "--dump-dom", url],
        capture_output=True, text=True, timeout=120).stdout

class Meta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.data = {}
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        key = a.get("property") or a.get("name")
        if tag == "meta" and key and a.get("content"):
            self.data[key] = a["content"]

def send(payload):
    payload["username"] = "SAFC News"
    headers = {"User-Agent": "safc-news-alerts", "Content-Type": "application/json"}
    req = urllib.request.Request(WEBHOOK, json.dumps(payload).encode(), headers)
    urllib.request.urlopen(req, timeout=30).close()
    time.sleep(2)

def post(path):
    url = SITE + path
    try:
        meta = Meta()
        meta.feed(load(url))
        slug = path.rstrip("/").split("/")[-1].replace("-", " ").capitalize()
        title = meta.data.get("og:title", slug).replace(" - Sunderland AFC", "")
        words = title.lower()
        emoji = next((e for w, e in LABELS if w in words), "🔴⚪")
        card = {"title": f"{emoji} {title}"[:256], "url": url, "color": 0xEB172B}
        summary = meta.data.get("og:description", "")
        if summary and not summary.startswith("The Official website"):
            card["description"] = summary[:200]
        image = meta.data.get("og:image")
        if image:
            card["image"] = {"url": urljoin(url, image)}
        send({"embeds": [card]})
    except Exception as error:
        print(f"Card failed for {path}: {error}")
        send({"content": url})

def save(seen):
    paths = [p for p in seen if p != "cards"]
    SEEN.write_text(json.dumps(["cards"] + paths[-500:]))

def inspect(path):
    page = load(SITE + path)
    for bit in re.findall(r"<img[^>]*>|<source[^>]*>|background-image[^;]*", page)[:30]:
        print("PIC", bit[:300])
    for bit in re.findall(r"<p[ >].{40,}?</p>", page, re.S)[:5]:
        print("TEXT", bit[:300])

found = list(dict.fromkeys(ARTICLE.findall(load(SITE + "/news/"))))
print(f"Found {len(found)} article links")
if not found:
    raise SystemExit("No articles found")
inspect(found[0])

if not SEEN.exists():
    send({"content": f"SAFC news alerts are set up. Watching {len(found)} current articles."})
    save(found)
else:
    seen = json.loads(SEEN.read_text())
    if "cards" not in seen:
        post(found[0])
        seen += ["cards", found[0]]
        save(seen)
    for path in reversed([p for p in found if p not in seen]):
        post(path)
        seen.append(path)
        save(seen)
