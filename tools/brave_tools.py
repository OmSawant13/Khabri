"""brave_tools.py — Brave Search (news + web) with a SQLite cache and a 1 req/sec rate limit."""

import os
import sys
import time
import hashlib
import json
from pathlib import Path
import requests
from dotenv import load_dotenv

sys.path.append(str(Path(__file__).parent.parent))
from db import cache_get, cache_put  # noqa: E402

load_dotenv(Path(__file__).parent.parent / ".env")

BASE = "https://api.search.brave.com/res/v1"
_last_call = [0.0]


def brave_search(query: str, kind: str = "news", count: int = 10, freshness: str = "pw",
                 country: str = "IN", cache_hours: float = 6) -> list:
    """Search Brave. kind = 'news' or 'web'. Returns [{title, url, description, age}].

    Results are cached in SQLite so the same query never costs twice within cache_hours.
    """
    params = {"q": query[:380], "count": count, "country": country, "search_lang": "en"}
    if freshness:
        params["freshness"] = freshness
    key = hashlib.sha1(json.dumps([kind, params], sort_keys=True).encode()).hexdigest()

    cached = cache_get(key, cache_hours * 3600)
    if cached is not None:
        return cached

    token = os.getenv("BRAVE_API_KEY", "").strip()
    if not token:
        return []

    wait = 1.1 - (time.time() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.time()

    try:
        resp = requests.get(
            f"{BASE}/{'news' if kind == 'news' else 'web'}/search",
            headers={"X-Subscription-Token": token, "Accept": "application/json"},
            params=params,
            timeout=15,
        )
        if resp.status_code != 200:
            print(f"[Brave] HTTP {resp.status_code}: {resp.text[:200]}")
            return []
        data = resp.json()
    except Exception as e:
        print(f"[Brave] Error: {e}")
        return []

    raw = data.get("results", []) if kind == "news" else data.get("web", {}).get("results", [])
    results = [{
        "title": r.get("title", ""),
        "url": r.get("url", ""),
        "description": r.get("description", ""),
        "age": r.get("age", ""),
    } for r in raw]
    cache_put(key, results)
    return results
