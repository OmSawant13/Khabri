"""stocks.py — Indian market snapshot from Yahoo Finance's free chart endpoint (no key)."""

from concurrent.futures import ThreadPoolExecutor
import requests

INDICES = [
    ("^NSEI", "Nifty 50"),
    ("^BSESN", "Sensex"),
    ("^NSEBANK", "Bank Nifty"),
    ("INR=X", "USD/INR"),
]

# Big caps used for "movers" (no free NSE gainers/losers API without scraping)
BIG_CAPS = ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "BHARTIARTL", "SBIN", "ITC",
            "LT", "HINDUNILVR", "KOTAKBANK", "AXISBANK", "BAJFINANCE", "MARUTI", "SUNPHARMA",
            "TATAMOTORS", "M&M", "ADANIENT", "WIPRO", "ASIANPAINT"]


def quote(symbol: str):
    """Return {symbol, price, change_pct} or None. NSE stocks use the .NS suffix."""
    try:
        r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol)}",
                         params={"range": "1d", "interval": "1d"},
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        meta = r.json()["chart"]["result"][0]["meta"]
        price, prev = meta.get("regularMarketPrice"), meta.get("chartPreviousClose")
        if price is None or not prev:
            return None
        return {"symbol": symbol, "price": price, "change_pct": (price - prev) / prev * 100}
    except Exception:
        return None


def quotes(symbols: list) -> dict:
    with ThreadPoolExecutor(max_workers=8) as pool:
        return {s: q for s, q in zip(symbols, pool.map(quote, symbols)) if q}


def nse(symbol: str) -> str:
    symbol = symbol.upper().strip()
    return symbol if "." in symbol or symbol.startswith("^") or "=" in symbol else symbol + ".NS"


def arrow(pct: float) -> str:
    return "🟢" if pct > 0 else "🔴" if pct < 0 else "⚪"


def market_snapshot(watch: list = None) -> dict:
    """Indices, top big-cap movers, and the user's watchlist."""
    watch = [nse(s) for s in (watch or [])]
    caps = [nse(s) for s in BIG_CAPS]
    data = quotes([s for s, _ in INDICES] + caps + watch)

    movers = sorted((data[s] for s in caps if s in data), key=lambda q: q["change_pct"])
    return {
        "indices": [(name, data[s]) for s, name in INDICES if s in data],
        "gainers": [q for q in reversed(movers[-3:]) if q["change_pct"] > 0],
        "losers": [q for q in movers[:3] if q["change_pct"] < 0],
        "watch": [data[s] for s in watch if s in data],
    }
