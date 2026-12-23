import json, os, re, subprocess, time, urllib.request
from pathlib import Path

SITE = "https://www.safc.com"
ARTICLE = re.compile(r"/news/20\d\d/[a-z]+/\d{1,2}/[A-Za-z0-9_%-]+")
SEEN = Path("seen.json")
WEBHOOK = os.environ["DISCORD_WEBHOOK"]
AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"

def post(text):
    body = json.dumps({"content": text}).encode()
    headers = {"User-Agent": "safc-news-alerts", "Content-Type": "application/json"}
    req = urllib.request.Request(WEBHOOK, body, headers)
    urllib.request.urlopen(req, timeout=30).close()
    time.sleep(2)

html = subprocess.run(
    ["google-chrome", "--headless=new", "--disable-gpu",
     "--virtual-time-budget=20000", "--user-agent=" + AGENT,
     "--dump-dom", SITE + "/news/"],
    capture_output=True, text=True, timeout=120).stdout

found = list(dict.fromkeys(ARTICLE.findall(html)))
title = re.search(r"<title>(.*?)</title>", html, re.S)
print(f"Page size {len(html)}, title: {title.group(1) if title else 'none'}")
print(f"Found {len(found)} article links")
if not found:
    raise SystemExit("No articles found")

if not SEEN.exists():
    post(f"SAFC news alerts are set up. Watching {len(found)} current articles.")
    SEEN.write_text(json.dumps(found))
else:
    seen = json.loads(SEEN.read_text())
    for path in reversed([p for p in found if p not in seen]):
        post(SITE + path)
        seen.append(path)
        SEEN.write_text(json.dumps(seen[-500:]))
