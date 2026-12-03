"""server.py — FastMCP Server exposing news, verification, sections & Telegram tools."""

import json
from mcp.server.fastmcp import FastMCP
from db import init_db
from tools import fetch_news as _fetch_news, send_telegram as _send_telegram
from tools.brave_tools import brave_search
from tools.verify import verify_story
from tools.sources import fetch_section, SECTIONS

init_db()
mcp = FastMCP("news-telegram-server")


@mcp.tool()
def fetch_news(source: str = "all") -> str:
    """Fetch latest AI news headlines from The Guardian, MIT Tech Review, or DeepLearning.AI."""
    return _fetch_news(source=source)


@mcp.tool()
def get_section(section: str = "india") -> str:
    """Latest headlines from trusted outlets for a section: india, stocks, tech, business, sports, world."""
    if section not in SECTIONS:
        return f"Unknown section. Use one of: {', '.join(SECTIONS)}"
    items = fetch_section(section)[:10]
    return json.dumps([{k: i[k] for k in ("title", "url", "source", "outlets")} for i in items], indent=2)


@mcp.tool()
def verify_news(headline: str) -> str:
    """Check whether 2+ trusted outlets report a headline (uses Brave Search)."""
    r = verify_story(headline)
    return json.dumps({"verdict": r["verdict"], "outlets": r["outlets"],
                       "evidence": [{"outlet": e["outlet"], "title": e["title"], "url": e["url"]} for e in r["evidence"]]},
                      indent=2)


@mcp.tool()
def search_news(query: str) -> str:
    """Search recent news (past week, India region) with Brave Search."""
    return json.dumps(brave_search(query, kind="news", count=10, freshness="pw"), indent=2)


@mcp.tool()
def send_telegram(message: str) -> str:
    """Send formatted news message to Telegram via Bot API."""
    return _send_telegram(message=message)


if __name__ == "__main__":
    mcp.run()
