"""news_tools.py — Fetches live tech & AI news from 3 premier sources and logs to raw_news.json."""

import json
import re
import urllib.request
from datetime import datetime
from pathlib import Path
import feedparser

RAW_NEWS_FILE = Path(__file__).parent.parent / "raw_news.json"


# Optional SQLite integration
try:
    from db import save_raw_articles as db_save_raw
except ImportError:
    import sys
    sys.path.append(str(Path(__file__).parent.parent))
    from db import save_raw_articles as db_save_raw


def save_raw_news(articles: list):
    """Save all fetched raw articles into raw_news.json and SQLite database."""
    # 1. Save to SQLite database
    try:
        db_save_raw(articles)
    except Exception as e:
        print(f"[DB Warning] Could not save to SQLite: {e}")

    # 2. Save to raw_news.json
    existing = []
    if RAW_NEWS_FILE.exists():
        try:
            existing = json.loads(RAW_NEWS_FILE.read_text(encoding="utf-8"))
        except Exception:
            existing = []

    # Avoid duplicate links in raw_news.json
    existing_links = {a.get("link") for a in existing}
    new_to_add = [a for a in articles if a.get("link") not in existing_links]

    # Keep latest 100 raw articles
    combined = (new_to_add + existing)[:100]
    RAW_NEWS_FILE.write_text(json.dumps(combined, indent=2), encoding="utf-8")


def fetch_news(source: str = "all") -> str:
    """Fetch latest AI news headlines from The Guardian, MIT Tech Review, or DeepLearning.AI.
    
    Args:
        source: 'guardian', 'mit', 'deeplearning_ai', or 'all'
    """
    raw_articles_data = []
    formatted_articles = []
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1. The Guardian AI News (RSS Feed)
    if source in ("all", "guardian"):
        feed = feedparser.parse("https://www.theguardian.com/technology/artificialintelligenceai/rss")
        for entry in feed.entries[:5]:
            title = entry.title.strip()
            link = entry.link.strip()
            raw_articles_data.append({
                "source": "The Guardian",
                "title": title,
                "link": link,
                "fetched_at": now_iso
            })
            formatted_articles.append(f"• [The Guardian] {title}\n  Link: {link}")

    # 2. MIT Technology Review (RSS Feed)
    if source in ("all", "mit"):
        feed = feedparser.parse("https://www.technologyreview.com/feed/")
        for entry in feed.entries[:5]:
            title = entry.title.strip()
            link = entry.link.strip()
            raw_articles_data.append({
                "source": "MIT Tech Review",
                "title": title,
                "link": link,
                "fetched_at": now_iso
            })
            formatted_articles.append(f"• [MIT Tech Review] {title}\n  Link: {link}")

    # 3. DeepLearning.AI The Batch (Headlines)
    if source in ("all", "deeplearning_ai"):
        try:
            req = urllib.request.Request("https://www.deeplearning.ai/the-batch/", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                html = resp.read().decode("utf-8")
                titles = re.findall(r"<h[23][^>]*>([^<]+)</h[23]>", html)
                clean_titles = [t.strip().replace("&#x27;", "'") for t in titles if len(t.strip()) > 15]
                for title in clean_titles[:3]:
                    link = "https://www.deeplearning.ai/the-batch/"
                    raw_articles_data.append({
                        "source": "DeepLearning.AI",
                        "title": title,
                        "link": link,
                        "fetched_at": now_iso
                    })
                    formatted_articles.append(f"• [DeepLearning.AI] {title}\n  Link: {link}")
        except Exception:
            pass

    # Save all raw news to JSON
    if raw_articles_data:
        save_raw_news(raw_articles_data)

    if not formatted_articles:
        return "No news articles found."

    return "=== LATEST AI NEWS FEED ===\n\n" + "\n\n".join(formatted_articles)
