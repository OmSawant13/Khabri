"""sections.py — Builds the section messages (India, Stocks, Tech...) and their inline buttons.

Section headlines come from trusted outlets' RSS (free). Stories that several outlets
carry are ✅ straight away; the top India stories are also checked with Brave.
"""

import time
from datetime import datetime
from html import escape

from db import upsert_story, set_story_verdict, get_watchlist
from tools.sources import fetch_section, SECTIONS
from tools.verify import verify_story, verdict_line, BADGE, VERIFIED, SINGLE, UNKNOWN
from tools.stocks import market_snapshot, arrow

ITEMS_PER_SECTION = 6
BRAVE_VERIFY_SECTIONS = {"india"}   # sections whose top stories get a Brave check
_cache = {}                          # section -> (timestamp, items)
CACHE_SECONDS = 30 * 60


def section_buttons(exclude: str = None) -> list:
    keys = [k for k in SECTIONS if k != exclude]
    row = [(f"{SECTIONS[k][0]} {SECTIONS[k][1]}", f"s:{k}") for k in keys]
    return [row[:3], row[3:]] if len(row) > 3 else [row]


def discuss_buttons(story_ids: list) -> list:
    row = [(f"💬 {i}", f"d:{sid}") for i, sid in enumerate(story_ids, 1)]
    return [row[:5], row[5:]] if len(row) > 5 else [row]


def get_items(section: str) -> list:
    """Fetch (cached 30 min), store in DB, verify. Each item gets an 'id'."""
    hit = _cache.get(section)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]

    items = fetch_section(section)[:ITEMS_PER_SECTION]
    for item in items:
        item["id"] = upsert_story(section, item["title"], item["url"], item["source"], item["summary"])
        check = verify_story(item["title"], item["outlets"], use_brave=section in BRAVE_VERIFY_SECTIONS)
        if section not in BRAVE_VERIFY_SECTIONS and check["verdict"] == SINGLE:
            check["verdict"] = UNKNOWN   # not checked with Brave yet; tapping 💬 checks it
        item["verdict"], item["outlets"] = check["verdict"], check["outlets"]
        if check["verdict"] != UNKNOWN:
            set_story_verdict(item["id"], check["verdict"], check["outlets"])

    _cache[section] = (time.time(), items)
    return items


def format_items(items: list, start: int = 1) -> str:
    lines = []
    for n, item in enumerate(items, start):
        badge = BADGE[item["verdict"]]
        extra = f" + {len(item['outlets']) - 1} more" if item["verdict"] == VERIFIED and len(item["outlets"]) > 1 else ""
        lines.append(
            f"{n}. {badge} <b>{escape(item['title'])}</b>\n"
            f"   <i>{escape(item['source'])}{extra}</i> · <a href=\"{escape(item['url'])}\">Read</a>"
        )
    return "\n\n".join(lines)


def build_section(section: str, chat_id: str = None):
    """Return (html_text, buttons) for a section."""
    if section == "stocks":
        return build_stocks(chat_id)

    emoji, name = SECTIONS[section]
    items = get_items(section)
    if not items:
        return f"{emoji} <b>{name}</b>\n\nCouldn't fetch news right now, try again in a bit.", section_buttons(section)

    text = (f"{emoji} <b>{name}</b> · {datetime.now().strftime('%d %b, %I:%M %p')}\n\n"
            + format_items(items)
            + "\n\n✅ = 2+ trusted outlets · ⚠️ = single source · ▫️ = tap 💬 to check\n"
              "Tap 💬 to discuss a story.")
    return text, discuss_buttons([i["id"] for i in items]) + section_buttons(section)


def build_stocks(chat_id: str = None):
    snap = market_snapshot(get_watchlist(chat_id) if chat_id else [])
    parts = [f"📈 <b>Markets</b> · {datetime.now().strftime('%d %b, %I:%M %p')}\n"]

    for name, q in snap["indices"]:
        sign = "+" if q["change_pct"] >= 0 else ""
        parts.append(f"{arrow(q['change_pct'])} <b>{name}</b>  {q['price']:,.2f}  ({sign}{q['change_pct']:.2f}%)")

    def fmt(q):
        return f"{q['symbol'].replace('.NS', '')} {q['change_pct']:+.2f}%"

    if snap["gainers"]:
        parts.append("\n🚀 <b>Top gainers</b> (big caps): " + ", ".join(fmt(q) for q in snap["gainers"]))
    if snap["losers"]:
        parts.append("📉 <b>Top losers</b> (big caps): " + ", ".join(fmt(q) for q in snap["losers"]))
    if snap["watch"]:
        parts.append("\n👀 <b>Your watchlist</b>")
        parts += [f"{arrow(q['change_pct'])} {q['symbol'].replace('.NS', '')}  ₹{q['price']:,.2f}  ({q['change_pct']:+.2f}%)"
                  for q in snap["watch"]]
    else:
        parts.append("\n<i>Add stocks to your watchlist: /watch RELIANCE</i>")

    items = get_items("stocks")[:5]
    if items:
        parts.append("\n📰 <b>Market news</b>\n" + format_items(items))
    return "\n".join(parts), discuss_buttons([i["id"] for i in items]) + section_buttons("stocks")
