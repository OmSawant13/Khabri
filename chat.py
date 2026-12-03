"""chat.py — Interactive Telegram news bot.

Run:
    python chat.py              # Telegram bot (long polling)
    python chat.py --terminal   # same brain, in the terminal

Commands:
    /today                       run today's briefing now
    /india /stocks /tech /business /sports /world   section news
    /check <claim>               fact-check a claim against trusted outlets (Brave)
    /search <topic>              latest news on any topic (Brave)
    /watch RELIANCE, /unwatch RELIANCE               stock watchlist
    /done                        stop discussing the current story
Buttons: 💬 N discusses story N, section buttons switch sections.
Any other text = chat about the story you're discussing (or today's news).
"""

import os
import re
import sys
import time
from html import escape
from pathlib import Path

import requests
from dotenv import load_dotenv

from db import (init_db, get_connection, get_story, set_story_verdict, upsert_story,
                save_chat_message, get_chat_messages, set_active_story, get_active_story,
                add_watch, remove_watch, get_watchlist)
from llm import ask
from sections import build_section, section_buttons, discuss_buttons, format_items
from tools.brave_tools import brave_search
from tools.sources import SECTIONS, outlet_for, keywords, clean
from tools.stocks import quote, nse
from tools.telegram_tools import send_telegram, answer_callback, send_typing
from tools.verify import verify_story, verdict_line, VERIFIED, SINGLE

load_dotenv(Path(__file__).parent / ".env")

PERSONA = (
    "You are Om's smart, friendly news buddy on Telegram. Talk naturally (English with a light Hinglish touch is fine). "
    "Be accurate: use ONLY the facts in the context. If the context doesn't answer it, say so honestly "
    "and suggest /check or /search. Never invent numbers, quotes or dates. Plain text, no markdown."
)

HELP = (
    "👋 <b>Namaste!</b> I'm your news buddy.\n\n"
    "📰 /today — today's briefing\n"
    "🇮🇳 /india · 📈 /stocks · 💻 /tech · 💼 /business · 🏏 /sports · 🌍 /world\n"
    "🔍 /check &lt;claim&gt; — fact-check anything\n"
    "🔎 /search &lt;topic&gt; — latest news on any topic\n"
    "👀 /watch RELIANCE · /unwatch RELIANCE\n"
    "💬 Tap 💬 under any story to discuss it · /done to stop\n\n"
    "✅ = reported by 2+ trusted outlets · ⚠️ = single source"
)


class Bot:
    def __init__(self, out):
        self.out = out   # out(chat_id, html_text, buttons)

    # ---------- entry points ----------

    def on_text(self, chat_id: str, text: str):
        cmd, _, arg = text.strip().partition(" ")
        cmd = cmd.lower().split("@")[0]
        arg = arg.strip()

        if cmd in ("/start", "/help"):
            return self.out(chat_id, HELP, section_buttons())
        if cmd == "/today":
            return self.today(chat_id)
        if cmd.lstrip("/") in SECTIONS and cmd.startswith("/"):
            return self.section(chat_id, cmd.lstrip("/"))
        if cmd == "/check":
            return self.check(chat_id, arg) if arg else self.out(chat_id, "Usage: /check &lt;claim&gt;", None)
        if cmd == "/search":
            return self.search(chat_id, arg) if arg else self.out(chat_id, "Usage: /search &lt;topic&gt;", None)
        if cmd == "/watch":
            return self.watch(chat_id, arg)
        if cmd == "/unwatch":
            return self.unwatch(chat_id, arg)
        if cmd == "/done":
            set_active_story(chat_id, None)
            return self.out(chat_id, "👍 Done. Pick a section or tap 💬 on any story.", section_buttons())
        if cmd.startswith("/"):
            return self.out(chat_id, "Unknown command.\n\n" + HELP, section_buttons())
        return self.chat(chat_id, text.strip())

    def on_button(self, chat_id: str, data: str):
        kind, _, value = data.partition(":")
        if kind == "s" and value in SECTIONS:
            return self.section(chat_id, value)
        if kind == "d" and value.isdigit():
            return self.discuss(chat_id, int(value))

    # ---------- features ----------

    def today(self, chat_id: str):
        self.out(chat_id, "⏳ Preparing today's briefing...", None)
        from agent import build_workflow
        build_workflow().invoke({})

    def section(self, chat_id: str, name: str):
        text, buttons = build_section(name, chat_id)
        self.out(chat_id, text, buttons)

    def discuss(self, chat_id: str, story_id: int):
        story = get_story(story_id)
        if not story:
            return self.out(chat_id, "Couldn't find that story anymore.", section_buttons())
        set_active_story(chat_id, story_id)

        check = verify_story(story["title"], story["outlets"])
        set_story_verdict(story_id, check["verdict"], check["outlets"])
        background = self._background(story, check)

        explainer = ask(
            PERSONA + "\nExplain this story in 3-4 short sentences: what happened, why it matters, "
            "and one thing to watch next. End with one short question to get the user talking.",
            "Story: {title}\nSource summary: {summary}\n\nOther coverage:\n{background}",
            temperature=0.4, max_tokens=400,
            title=story["title"], summary=story["summary"] or "-", background=background,
        )
        save_chat_message("bot", explainer, chat_id)
        self.out(chat_id,
                 f"💬 <b>{escape(story['title'])}</b>\n"
                 f"{escape(verdict_line(check['verdict'], check['outlets']))} · <a href=\"{escape(story['url'])}\">Read</a>\n\n"
                 f"{escape(explainer)}\n\n<i>Ask me anything about it · /done to stop</i>",
                 None)

    def chat(self, chat_id: str, text: str):
        save_chat_message("user", text, chat_id)
        story = get_story(get_active_story(chat_id)) if get_active_story(chat_id) else None
        history = "\n".join(f"{m['sender']}: {m['message']}" for m in get_chat_messages(chat_id, 8)[:-1]) or "-"

        if story:
            check = verify_story(story["title"], story["outlets"])   # cached
            # Fresh search on story + question, so follow-ups get new facts (cached 6h)
            extra = brave_search(" ".join(list(keywords(story["title"]))[:6] + list(keywords(text))[:4]),
                                 kind="news", count=6, freshness="pw")
            context = (f"Story being discussed: {story['title']}\nSummary: {story['summary'] or '-'}\n"
                       f"Verification: {verdict_line(check['verdict'], check['outlets'])}\n\n"
                       f"Coverage:\n{self._background(story, check, extra)}")
        else:
            context = "Today's stories:\n" + self._recent_titles()

        reply = ask(PERSONA + "\nKeep replies to 2-5 sentences.",
                    "Context:\n{context}\n\nConversation so far:\n{history}\n\nOm: {text}",
                    temperature=0.5, max_tokens=350,
                    context=context, history=history, text=text)
        save_chat_message("bot", reply, chat_id)
        self.out(chat_id, escape(reply), None)

    def check(self, chat_id: str, claim: str):
        self.out(chat_id, "🔍 Checking trusted sources...", None)
        results = brave_search(claim, kind="web", count=15, freshness=None, cache_hours=12)
        news = brave_search(claim, kind="news", count=10, freshness="pm", cache_hours=12)
        seen, rows = set(), []
        for r in news + results:
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            _, name = outlet_for(r["url"])
            rows.append((name, r))
        trusted = [(n, r) for n, r in rows if n]
        evidence = "\n".join(f"- [{n or 'other site'}] {clean(r['title'])}: {clean(r['description'])[:250]}"
                             for n, r in (trusted[:8] + [x for x in rows if not x[0]][:3]))

        verdict = ask(
            "You are a careful fact-checker. Judge the claim ONLY from the search snippets. "
            "Trusted outlets count far more than other sites. "
            "Start with exactly one of: '✅ Likely true', '❌ Likely false', '⚠️ Unverified / mixed'. "
            "Then 2-3 sentences explaining why, naming the outlets. Plain text.",
            "Claim: {claim}\n\nSearch snippets:\n{evidence}",
            temperature=0.1, max_tokens=300,
            claim=claim, evidence=evidence or "No results found.",
        )
        outlets = list(dict.fromkeys(n for n, _ in trusted))
        links = "\n".join(f"• <a href=\"{escape(r['url'])}\">{escape(n)}</a>" for n, r in trusted[:4])
        self.out(chat_id,
                 f"🔍 <b>Fact-check:</b> {escape(claim)}\n\n{escape(verdict)}\n\n"
                 f"<i>Trusted outlets found: {len(outlets)}</i>" + (f"\n{links}" if links else ""),
                 None)

    def search(self, chat_id: str, topic: str):
        results = brave_search(topic, kind="news", count=15, freshness="pw", cache_hours=3)
        items = []
        for r in results:
            host, name = outlet_for(r["url"])
            title = re.split(r"\s+[|\-–]\s+[^|\-–]+$", clean(r["title"]))[0]   # drop " - Outlet" suffix
            non_ascii = sum(ord(c) > 127 for c in title) / max(len(title), 1)
            if not title or non_ascii > 0.2 or any(i["url"] == r["url"] for i in items):
                continue
            items.append({"title": title, "url": r["url"], "source": name or host.removeprefix("www."),
                          "summary": clean(r["description"])[:400], "trusted": bool(name)})
        trusted = [i for i in items if i["trusted"]]
        # Prefer trusted outlets; only top up with other sites if there are too few
        items = (trusted + [i for i in items if not i["trusted"]][:max(0, 3 - len(trusted))])[:6]
        if not items:
            return self.out(chat_id, f"Nothing recent found for <b>{escape(topic)}</b>.", section_buttons())

        for item in items:
            item["id"] = upsert_story("search", item["title"], item["url"], item["source"], item["summary"])
            # Count trusted outlets in this same result set covering the same story (no extra API call)
            others = [outlet_for(r["url"])[1] for r in results]
            item["outlets"] = list(dict.fromkeys(
                [item["source"]] * item["trusted"] +
                [o for r, o in zip(results, others) if o and r["url"] != item["url"]
                 and len(keywords(item["title"]) & keywords(clean(r["title"]))) >= 3]))
            item["verdict"] = VERIFIED if len(item["outlets"]) >= 2 else SINGLE
            set_story_verdict(item["id"], item["verdict"], item["outlets"])

        self.out(chat_id, f"🔎 <b>{escape(topic)}</b>\n\n" + format_items(items) + "\n\nTap 💬 to discuss.",
                 discuss_buttons([i["id"] for i in items]))

    def watch(self, chat_id: str, symbol: str):
        if not symbol:
            wl = get_watchlist(chat_id)
            return self.out(chat_id, "👀 Watchlist: " + (", ".join(s.replace(".NS", "") for s in wl) or "empty")
                            + "\nAdd with /watch RELIANCE", None)
        sym = nse(symbol)
        q = quote(sym)
        if not q:
            return self.out(chat_id, f"Couldn't find <b>{escape(symbol)}</b> on NSE. Use the NSE symbol, e.g. TCS, INFY.", None)
        add_watch(chat_id, sym)
        self.out(chat_id, f"✅ Added {escape(sym.replace('.NS', ''))} (₹{q['price']:,.2f}, {q['change_pct']:+.2f}%). "
                          "See it in /stocks.", None)

    def unwatch(self, chat_id: str, symbol: str):
        if symbol:
            remove_watch(chat_id, nse(symbol))
        self.out(chat_id, f"Removed {escape(symbol.upper())}.", None)

    # ---------- helpers ----------

    def _background(self, story, check, extra=None) -> str:
        rows, seen = [], {story["url"]}
        for r in check["evidence"] + (extra or []):
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            name = r.get("outlet") or outlet_for(r["url"])[1] or "other site"
            rows.append(f"- [{name}] {clean(r['title'])}: {clean(r['description'])[:300]}")
        return "\n".join(rows[:8]) or "No other coverage found."

    def _recent_titles(self) -> str:
        with get_connection() as conn:
            rows = conn.execute("SELECT section, title FROM stories ORDER BY id DESC LIMIT 15").fetchall()
        return "\n".join(f"- [{r['section']}] {r['title']}" for r in rows) or "No stories yet."


# ---------------- Telegram runner ----------------

def telegram_out(chat_id, text, buttons):
    send_telegram(text, buttons=buttons, chat_id=chat_id, parse_mode="HTML")


def run_telegram():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    allowed = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not allowed:
        print("[ERROR] TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID missing in .env")
        return

    bot = Bot(telegram_out)
    print("\n" + "=" * 60 + "\n🤖 TELEGRAM NEWS BOT ACTIVE (Ctrl+C to stop)\n" + "=" * 60)
    offset = None
    while True:
        try:
            params = {"timeout": 25, "allowed_updates": '["message","callback_query"]'}
            if offset is not None:
                params["offset"] = offset
            resp = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", params=params, timeout=35).json()
            for update in resp.get("result", []):
                offset = update["update_id"] + 1
                try:
                    if "callback_query" in update:
                        cq = update["callback_query"]
                        chat_id = str(cq["message"]["chat"]["id"])
                        answer_callback(cq["id"])
                        if chat_id == allowed:
                            print(f"🔘 {cq.get('data')}")
                            send_typing(chat_id)
                            bot.on_button(chat_id, cq.get("data", ""))
                    elif update.get("message", {}).get("text"):
                        msg = update["message"]
                        chat_id = str(msg["chat"]["id"])
                        if chat_id == allowed:
                            print(f"📩 {msg['text']}")
                            send_typing(chat_id)
                            bot.on_text(chat_id, msg["text"])
                except Exception as e:
                    print(f"[Handler error] {e}")
                    telegram_out(chat_id, "😅 Something went wrong, try again.", None)
        except KeyboardInterrupt:
            print("\nStopped.")
            break
        except Exception as e:
            print(f"[Polling error] {e}")
            time.sleep(3)


# ---------------- Terminal runner ----------------

def terminal_out(chat_id, text, buttons):
    plain = re.sub(r"<[^>]+>", "", text).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&") \
        .replace("&quot;", '"').replace("&#x27;", "'")
    print("\n" + plain)
    if buttons:
        print("   [buttons] " + " | ".join(f"{t} -> {d}" for row in buttons for t, d in row))


def run_terminal():
    bot = Bot(terminal_out)
    print("💬 Terminal mode. Commands work as in Telegram; type 'tap d:12' to press a button, 'exit' to quit.")
    while True:
        try:
            text = input("\nYou > ").strip()
        except (KeyboardInterrupt, EOFError):
            break
        if text.lower() in ("exit", "quit", "q"):
            break
        if text.startswith("tap "):
            bot.on_button("terminal", text[4:].strip())
        elif text:
            bot.on_text("terminal", text)


if __name__ == "__main__":
    init_db()
    run_terminal() if "--terminal" in sys.argv else run_telegram()
