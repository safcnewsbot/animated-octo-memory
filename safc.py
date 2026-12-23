import json, os, re, time, urllib.request
from pathlib import Path

SITE = "https://www.safc.com"
ARTICLE = re.compile(r"/news/20\d\d/[a-z]+/\d{1,2}/[A-Za-z0-9_%-]+")
SEEN = Path("seen.json")
WEBHOOK = os.environ["DISCORD_WEBHOOK"]
AGENT = {"User-Agent": "Mozilla/5.0 (safc-news-alerts)"}

def fetch(url):
    req = urllib.request.Request(url, headers=AGENT)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")

def post(text):
    body = json.dumps({"content": text}).encode()
    req = urllib.request.Request(WEBHOOK, body, {**AGENT, "Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=30).close()
    time.sleep(2)

html = fetch(SITE + "/news/").replace("\\/", "/")
found = list(dict.fromkeys(ARTICLE.findall(html)))
print(f"Found {len(found)} article links")
if not found:
    raise SystemExit("No articles found: the page layout may need a different approach")

if not SEEN.exists():
    post(f"SAFC news alerts are set up. Watching {len(found)} current articles.")
    SEEN.write_text(json.dumps(found))
else:
    seen = json.loads(SEEN.read_text())
    for path in reversed([p for p in found if p not in seen]):
        post(SITE + path)
        seen.append(path)
        SEEN.write_text(json.dumps(seen[-500:]))
