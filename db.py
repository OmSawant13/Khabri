"""db.py — SQLite persistence for Raw Articles, Curated Stories & Telegram Chat.

Zero extra dependencies (uses Python's built-in sqlite3).
Provides:
- raw_articles table: All fetched headlines from Guardian, MIT & DeepLearning.AI
- curated_stories table: Multi-day history for semantic deduplication
- chat_history table: Interactive Telegram conversation logs
"""

import sqlite3
import json
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).parent
DB_FILE = BASE_DIR / "news.db"
RAW_JSON_FILE = BASE_DIR / "raw_news.json"
HISTORY_JSON_FILE = BASE_DIR / "history.json"


def get_connection():
    """Get SQLite database connection with row factory."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Initialize database tables and sync any existing JSON records."""
    with get_connection() as conn:
        cursor = conn.cursor()

        # 1. Raw Articles Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS raw_articles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                link TEXT UNIQUE,
                fetched_at TEXT NOT NULL
            )
        """)

        # 2. Curated Stories Table (for history/deduplication)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS curated_stories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                story TEXT UNIQUE,
                recorded_at TEXT NOT NULL
            )
        """)

        # 3. Chat History Table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender TEXT NOT NULL,
                message TEXT NOT NULL,
                timestamp TEXT NOT NULL
            )
        """)

        # 4. Stories shown to the user (digest + sections) — ids back the inline buttons
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS stories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                section TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT UNIQUE,
                source TEXT,
                summary TEXT,
                verdict TEXT DEFAULT 'unchecked',
                outlets TEXT DEFAULT '[]',
                created_at TEXT NOT NULL
            )
        """)

        # 5. Brave Search cache (keeps API usage low)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS brave_cache (
                key TEXT PRIMARY KEY,
                response TEXT NOT NULL,
                created_at REAL NOT NULL
            )
        """)

        # 6. Which story each chat is currently discussing
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chat_state (
                chat_id TEXT PRIMARY KEY,
                story_id INTEGER
            )
        """)

        # 7. Stock watchlist
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS watchlist (
                chat_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                PRIMARY KEY (chat_id, symbol)
            )
        """)

        # 8. Everything already sent in a briefing (story URL + its coverage URLs) — no repeats
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sent_stories (
                url TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                sent_at TEXT NOT NULL
            )
        """)

        # Migration: chat_history gains a chat_id column
        cols = [r["name"] for r in cursor.execute("PRAGMA table_info(chat_history)")]
        if "chat_id" not in cols:
            cursor.execute("ALTER TABLE chat_history ADD COLUMN chat_id TEXT")

        conn.commit()

    # Automatically sync existing JSON data on init
    sync_json_to_sqlite()


def save_raw_articles(articles: list):
    """Insert newly fetched raw articles (ignores duplicates by link)."""
    if not articles:
        return

    with get_connection() as conn:
        cursor = conn.cursor()
        for a in articles:
            cursor.execute("""
                INSERT OR IGNORE INTO raw_articles (source, title, link, fetched_at)
                VALUES (?, ?, ?, ?)
            """, (
                a.get("source", "Unknown"),
                a.get("title", ""),
                a.get("link", ""),
                a.get("fetched_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            ))
        conn.commit()


def get_recent_articles(limit: int = 15) -> list:
    """Retrieve the most recent raw articles."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT source, title, link, fetched_at
            FROM raw_articles
            ORDER BY id DESC
            LIMIT ?
        """, (limit,))
        return [dict(row) for row in cursor.fetchall()]


def save_curated_stories(stories: list):
    """Insert curated story headlines into SQLite."""
    if not stories:
        return

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        cursor = conn.cursor()
        for story in stories:
            clean_story = story.strip()
            if clean_story:
                cursor.execute("""
                    INSERT OR IGNORE INTO curated_stories (story, recorded_at)
                    VALUES (?, ?)
                """, (clean_story, now))
        conn.commit()


def get_past_stories(limit: int = 30) -> list:
    """Retrieve rolling history of past covered stories for deduplication."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT story FROM curated_stories
            ORDER BY id DESC
            LIMIT ?
        """, (limit,))
        # Return in chronological order
        return [row["story"] for row in reversed(cursor.fetchall())]


def save_chat_message(sender: str, message: str, chat_id: str = None):
    """Log user or bot message in chat history."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO chat_history (sender, message, timestamp, chat_id)
            VALUES (?, ?, ?, ?)
        """, (sender, message, now, chat_id))
        conn.commit()


def get_chat_messages(chat_id: str, limit: int = 8) -> list:
    """Last few messages of a chat, oldest first."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT sender, message FROM chat_history
            WHERE chat_id = ? ORDER BY id DESC LIMIT ?
        """, (chat_id, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]


# ---------- Stories ----------

def upsert_story(section: str, title: str, url: str, source: str, summary: str = "") -> int:
    """Insert a story (or reuse the one with the same URL) and return its id."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("""
            INSERT OR IGNORE INTO stories (section, title, url, source, summary, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (section, title, url, source, summary, now))
        if summary:
            conn.execute("UPDATE stories SET summary = ? WHERE url = ?", (summary, url))
        conn.commit()
        return conn.execute("SELECT id FROM stories WHERE url = ?", (url,)).fetchone()["id"]


def get_story(story_id: int) -> dict:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
    if not row:
        return None
    story = dict(row)
    story["outlets"] = json.loads(story.get("outlets") or "[]")
    return story


def set_story_verdict(story_id: int, verdict: str, outlets: list):
    with get_connection() as conn:
        conn.execute("UPDATE stories SET verdict = ?, outlets = ? WHERE id = ?",
                     (verdict, json.dumps(outlets), story_id))
        conn.commit()


# ---------- Sent in briefings (no-repeat memory) ----------

def mark_sent(rows: list):
    """rows: [(url, title), ...] — the story URL and its coverage URLs, all under the story title."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.executemany("INSERT OR IGNORE INTO sent_stories (url, title, sent_at) VALUES (?, ?, ?)",
                         [(u, t, now) for u, t in rows if u])
        conn.commit()


def get_sent(days: int = 7) -> dict:
    """{url: title} for everything sent in the last `days` days."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT url, title FROM sent_stories
            WHERE sent_at >= datetime('now', 'localtime', ?)
        """, (f"-{days} days",)).fetchall()
    return {r["url"]: r["title"] for r in rows}


# ---------- Brave cache ----------

def cache_get(key: str, max_age_seconds: float):
    import time
    with get_connection() as conn:
        row = conn.execute("SELECT response, created_at FROM brave_cache WHERE key = ?", (key,)).fetchone()
    if row and time.time() - row["created_at"] < max_age_seconds:
        return json.loads(row["response"])
    return None


def cache_put(key: str, response):
    import time
    with get_connection() as conn:
        conn.execute("INSERT OR REPLACE INTO brave_cache (key, response, created_at) VALUES (?, ?, ?)",
                     (key, json.dumps(response), time.time()))
        conn.commit()


# ---------- Chat state ----------

def set_active_story(chat_id: str, story_id):
    with get_connection() as conn:
        conn.execute("INSERT OR REPLACE INTO chat_state (chat_id, story_id) VALUES (?, ?)", (chat_id, story_id))
        conn.commit()


def get_active_story(chat_id: str):
    with get_connection() as conn:
        row = conn.execute("SELECT story_id FROM chat_state WHERE chat_id = ?", (chat_id,)).fetchone()
    return row["story_id"] if row else None


# ---------- Watchlist ----------

def add_watch(chat_id: str, symbol: str):
    with get_connection() as conn:
        conn.execute("INSERT OR IGNORE INTO watchlist (chat_id, symbol) VALUES (?, ?)", (chat_id, symbol))
        conn.commit()


def remove_watch(chat_id: str, symbol: str):
    with get_connection() as conn:
        conn.execute("DELETE FROM watchlist WHERE chat_id = ? AND symbol = ?", (chat_id, symbol))
        conn.commit()


def get_watchlist(chat_id: str) -> list:
    with get_connection() as conn:
        return [r["symbol"] for r in conn.execute(
            "SELECT symbol FROM watchlist WHERE chat_id = ? ORDER BY symbol", (chat_id,))]


def sync_json_to_sqlite():
    """Migrate data from raw_news.json and history.json into SQLite."""
    # 1. Migrate raw_news.json
    if RAW_JSON_FILE.exists():
        try:
            raw_data = json.loads(RAW_JSON_FILE.read_text(encoding="utf-8"))
            if isinstance(raw_data, list):
                save_raw_articles(raw_data)
        except Exception:
            pass

    # 2. Migrate history.json
    if HISTORY_JSON_FILE.exists():
        try:
            hist_data = json.loads(HISTORY_JSON_FILE.read_text(encoding="utf-8"))
            stories = hist_data.get("past_stories", [])
            if isinstance(stories, list):
                save_curated_stories(stories)
        except Exception:
            pass


if __name__ == "__main__":
    init_db()
    print("✓ SQLite database initialized at:", DB_FILE)
    print("✓ Total raw articles in SQLite:", len(get_recent_articles(100)))
    print("✓ Total curated stories in SQLite:", len(get_past_stories(100)))
