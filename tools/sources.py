"""sources.py — Trusted outlets, RSS feeds per section, and headline matching.

RSS is free, so sections are filled from trusted outlets' feeds.
Brave Search is kept for verification, discussion and fact-checks.
"""

import re
import html
from urllib.parse import urlparse
import feedparser

# Outlets we treat as trustworthy (domain -> display name)
TRUSTED = {
    # India
    "thehindu.com": "The Hindu",
    "indianexpress.com": "Indian Express",
    "hindustantimes.com": "Hindustan Times",
    "livemint.com": "Mint",
    "ndtv.com": "NDTV",
    "ndtvprofit.com": "NDTV Profit",
    "pib.gov.in": "PIB (Govt of India)",
    "ddnews.gov.in": "DD News",
    "economictimes.indiatimes.com": "Economic Times",
    "timesofindia.indiatimes.com": "Times of India",
    "moneycontrol.com": "Moneycontrol",
    "business-standard.com": "Business Standard",
    "financialexpress.com": "Financial Express",
    "indiatoday.in": "India Today",
    "businesstoday.in": "Business Today",
    "thehindubusinessline.com": "BusinessLine",
    "deccanherald.com": "Deccan Herald",
    "theprint.in": "ThePrint",
    "ptinews.com": "PTI",
    "espncricinfo.com": "ESPNcricinfo",
    # International
    "reuters.com": "Reuters",
    "apnews.com": "AP",
    "bbc.com": "BBC",
    "bbc.co.uk": "BBC",
    "theguardian.com": "The Guardian",
    "technologyreview.com": "MIT Tech Review",
    "bloomberg.com": "Bloomberg",
    "cnbc.com": "CNBC",
    "ft.com": "Financial Times",
    "nytimes.com": "NY Times",
    "aljazeera.com": "Al Jazeera",
    "theverge.com": "The Verge",
    "techcrunch.com": "TechCrunch",
    "wired.com": "Wired",
    "arstechnica.com": "Ars Technica",
    "deeplearning.ai": "DeepLearning.AI",
}

SECTIONS = {
    "india": ("🇮🇳", "India"),
    "stocks": ("📈", "Stocks"),
    "tech": ("💻", "Tech & AI"),
    "business": ("💼", "Business"),
    "sports": ("🏏", "Sports"),
    "world": ("🌍", "World"),
}

FEEDS = {
    "india": [
        "https://www.thehindu.com/news/national/feeder/default.rss",
        "https://indianexpress.com/section/india/feed/",
        "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml",
        "https://feeds.feedburner.com/ndtvnews-top-stories",
    ],
    "tech": [
        "https://www.theguardian.com/technology/artificialintelligenceai/rss",
        "https://www.technologyreview.com/feed/",
        "https://www.thehindu.com/sci-tech/technology/feeder/default.rss",
        "https://www.livemint.com/rss/technology",
    ],
    "business": [
        "https://www.thehindu.com/business/feeder/default.rss",
        "https://www.livemint.com/rss/companies",
        "https://www.moneycontrol.com/rss/business.xml",
        "https://economictimes.indiatimes.com/rssfeedstopstories.cms",
    ],
    "stocks": [
        "https://www.livemint.com/rss/markets",
        "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
        "https://www.moneycontrol.com/rss/latestnews.xml",
    ],
    "sports": [
        "https://www.thehindu.com/sport/feeder/default.rss",
        "https://indianexpress.com/section/sports/feed/",
        "https://feeds.feedburner.com/ndtvsports-latest",
    ],
    "world": [
        "https://www.thehindu.com/news/international/feeder/default.rss",
        "https://indianexpress.com/section/world/feed/",
        "https://www.theguardian.com/world/rss",
    ],
}

STOPWORDS = set("""
the a an and or of to in on for with at by from as is are was were be been it its this that these
those after over into about amid says said say will would can could may not no new news live update
updates more than his her their they them he she you your our we what why how who when where which
india indian today report reports govt government amid ahead first top big
""".split())


def outlet_for(url: str):
    """Return (domain, display name) if the URL is from a trusted outlet, else (host, None)."""
    host = (urlparse(url).hostname or "").lower()
    for domain, name in TRUSTED.items():
        if host == domain or host.endswith("." + domain):
            return domain, name
    return host, None


def clean(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


def keywords(title: str) -> set:
    words = re.findall(r"[a-z0-9]+", title.lower())
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def overlap(a: str, b: str) -> float:
    """Share of the shorter headline's keywords that appear in the other (0..1)."""
    ka, kb = keywords(a), keywords(b)
    return len(ka & kb) / min(len(ka), len(kb)) if ka and kb else 0.0


def same_story(a: str, b: str) -> bool:
    """Rough check that two headlines are about the same event."""
    ka, kb = keywords(a), keywords(b)
    if not ka or not kb:
        return False
    common = len(ka & kb)
    return common >= 3 or common / min(len(ka), len(kb)) >= 0.5


def fetch_section(section: str, per_feed: int = 12) -> list:
    """Fetch a section from its feeds, merge duplicate stories, interleave outlets.

    Each item: {title, url, source, summary, outlets: [names that ran the same story]}
    """
    per_source = []
    for feed_url in FEEDS.get(section, []):
        try:
            feed = feedparser.parse(feed_url, agent="Mozilla/5.0")
        except Exception:
            continue
        items = []
        for e in feed.entries[:per_feed]:
            link = (e.get("link") or "").strip()
            title = clean(e.get("title"))
            if not link or not title:
                continue
            _, name = outlet_for(link)
            items.append({
                "title": title,
                "url": link,
                "source": name or (urlparse(link).hostname or "Unknown"),
                "summary": clean(e.get("summary"))[:400],
                "outlets": [name] if name else [],
            })
        if items:
            per_source.append(items)

    # Interleave so one outlet doesn't dominate
    merged = []
    for i in range(max((len(x) for x in per_source), default=0)):
        for items in per_source:
            if i < len(items):
                merged.append(items[i])

    # Merge duplicates: a story run by several outlets is corroborated for free
    result = []
    for item in merged:
        match = next((r for r in result if same_story(r["title"], item["title"])), None)
        if match:
            for o in item["outlets"]:
                if o not in match["outlets"]:
                    match["outlets"].append(o)
        else:
            result.append(item)

    # Corroborated stories first, otherwise keep feed order
    result.sort(key=lambda r: -min(len(r["outlets"]), 2))
    return result
