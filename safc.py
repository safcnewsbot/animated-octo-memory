"""Posts new safc.com news articles to Discord."""
import json, os, re, subprocess, time, urllib.request
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

# ---------- settings you might want to change ----------

# words to look for in the headline, emoji, tag (first match wins)
LABELS = [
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
OTHER = ("🔴⚪", "NEWS")          # when nothing above matches
WOMEN_TAG = ("♀️", "WOMEN")       # likely women's stories
WOMEN_WORDS = r"\bwomen|\blasses\b"
BUTTON = "Read on safc.com"

# ---------- fixed details ----------

SITE = "https://www.safc.com"
NEWS_PAGE = "/news/"
WOMEN_PAGE = "/news/women-news"
FEATURED = 4                      # stories at the top of every news tab
ARTICLE =
