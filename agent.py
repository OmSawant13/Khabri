"""agent.py — LangGraph daily briefing: India + Tech/AI, verified, with discussion buttons.

Pipeline:  fetch -> curate (LLM) -> verify (feeds + Brave) -> edit (LLM) -> dispatch (Telegram)

- fetch:    trusted Indian + tech outlets via RSS (free)
- curate:   Curator agent picks 3 India + 2 Tech/AI stories, tags NEW / UPDATE vs history
- verify:   ✅ if 2+ trusted outlets report it (feed duplicates first, Brave only if needed)
- edit:     Editor agent writes a one-line summary per story
- dispatch: HTML message + buttons (💬 discuss each story, section shortcuts)
"""

import json
from datetime import datetime
from html import escape
from pathlib import Path
from typing import TypedDict

from langgraph.graph import StateGraph, END

from db import (init_db, get_past_stories, save_curated_stories, upsert_story, set_story_verdict,
                mark_sent, get_sent)
from llm import ask_json
from sections import discuss_buttons, section_buttons
from tools import send_telegram
from tools.sources import fetch_section, same_story, overlap
from tools.verify import verify_story, verdict_line, BADGE

BASE_DIR = Path(__file__).parent
HISTORY_FILE = BASE_DIR / "history.json"
DIGEST_FILE = BASE_DIR / "news_digest.md"

INDIA_PICKS, TECH_PICKS = 3, 2
REPEAT_OVERLAP = 0.8   # headline this close to an already-sent one = same news, drop it


class NewsState(TypedDict, total=False):
    candidates: list   # [{title, url, source, summary, outlets, section}]
    picked: list       # candidates + tag (+ verdict, line later)
    message: str
    status: str


def load_history() -> list:
    try:
        stories = get_past_stories(30)
        if stories:
            return stories
    except Exception:
        pass
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8")).get("past_stories", [])
        except Exception:
            pass
    return []


def save_history(titles: list):
    try:
        save_curated_stories(titles)
    except Exception as e:
        print(f"[DB Warning] {e}")
    combined = (load_history() + titles)[-30:]
    HISTORY_FILE.write_text(json.dumps({"past_stories": combined}, indent=2), encoding="utf-8")


# ---------------- Nodes ----------------

def fetch_node(state: NewsState) -> dict:
    print("📡 [1/5 Fetch] Trusted Indian + tech outlets...")
    sent = get_sent(days=7)
    sent_titles = list(dict.fromkeys(sent.values()))
    candidates, dropped = [], 0
    for section, limit in (("india", 25), ("tech", 15)):
        for item in fetch_section(section)[:limit]:
            # Exact repeat: same article, or a near-identical headline -> never send again
            if item["url"] in sent or any(overlap(item["title"], t) >= REPEAT_OVERLAP for t in sent_titles):
                dropped += 1
                continue
            # Same topic as something sent -> only allowed as an UPDATE (curator decides)
            prev = next((t for t in sent_titles if same_story(item["title"], t)), None)
            candidates.append({**item, "section": section, "prev": prev})
    print(f"   {len(candidates)} candidates ({dropped} already sent, dropped)")
    return {"candidates": candidates}


def curate_node(state: NewsState) -> dict:
    print("🕵️ [2/5 Curate] Picking the most important stories...")
    cands = state["candidates"]
    listing = "\n".join(
        f"{i}. [{c['section']}] {c['title']} ({c['source']}, outlets: {len(c['outlets'])})"
        + (f"  <<FOLLOW-UP of already sent: \"{c['prev']}\">>" if c.get("prev") else "")
        for i, c in enumerate(cands))
    history = "\n".join(f"- {h}" for h in list(dict.fromkeys(get_sent(days=3).values()))[-40:]) or "None"

    picks = ask_json(
        "You are the senior editor of a daily Indian news briefing.\n"
        f"Pick up to {INDIA_PICKS} [india] stories and up to {TECH_PICKS} [tech] stories.\n"
        "Prefer stories of national importance (policy, economy, security, courts, big public impact), "
        "and stories carried by more outlets. Skip gossip, opinion pieces, quizzes and live blogs.\n"
        "NEVER pick two candidates about the same event (different headlines can describe the same news).\n"
        "History = stories ALREADY SENT to the reader. NEVER pick a candidate that repeats a History story.\n"
        "A candidate marked FOLLOW-UP may be picked ONLY if its headline shows a genuinely new development "
        "(new decision, result, numbers, reaction or consequence), not the same news reworded.\n"
        "Pick fewer if there aren't enough genuinely new stories.\n"
        'Reply with ONLY JSON: [{{"i": <number>}}, ...]',
        "History:\n{history}\n\nCandidates:\n{listing}",
        default=[],
        history=history, listing=listing,
    )

    picked, seen = [], set()
    for p in picks if isinstance(picks, list) else []:
        try:
            i = int(p["i"])
        except Exception:
            continue
        if 0 <= i < len(cands) and i not in seen:
            seen.add(i)
            picked.append({**cands[i], "tag": "UPDATE" if cands[i].get("prev") else "NEW"})

    # Fallback only if the curator failed completely: top fresh (non follow-up) stories
    if not picked:
        for section, need in (("india", INDIA_PICKS), ("tech", TECH_PICKS)):
            picked += [{**c, "tag": "NEW"} for c in cands if c["section"] == section and not c.get("prev")][:need]

    picked.sort(key=lambda p: p["section"] != "india")
    return {"picked": picked}


def verify_node(state: NewsState) -> dict:
    print("🔎 [3/5 Verify] Cross-checking with trusted outlets (Brave)...")
    sent_urls = set(get_sent(days=7))
    picked, seen_urls = [], set()
    for p in state["picked"]:
        check = verify_story(p["title"], p["outlets"])
        coverage = [e["url"] for e in check["evidence"]]
        urls = {p["url"]} | set(coverage)
        if urls & seen_urls:   # same coverage as an earlier pick -> same event, skip it
            print(f"   ↩️ duplicate skipped: {p['title'][:70]}")
            continue
        # A "NEW" story whose coverage was already sent is old news under a new headline
        if p["tag"] == "NEW" and urls & sent_urls:
            print(f"   ↩️ already sent (reworded): {p['title'][:70]}")
            continue
        seen_urls |= urls
        picked.append({**p, "verdict": check["verdict"], "outlets": check["outlets"], "coverage": coverage})
        print(f"   {BADGE[check['verdict']]} {p['title'][:70]}  {check['outlets']}")
    return {"picked": picked}


def editor_node(state: NewsState) -> dict:
    print("✍️ [4/5 Edit] Writing summaries...")
    picked = state["picked"]
    if not picked:
        return {"picked": [], "message": ""}
    listing = "\n\n".join(
        f"{i}. {p['title']}\n{p['summary'][:350]}"
        + (f"\n(UPDATE — earlier we reported: {p['prev']})" if p["tag"] == "UPDATE" else "")
        for i, p in enumerate(picked))
    lines = ask_json(
        "You write a crisp news briefing for a young Indian reader.\n"
        "For each story write ONE plain sentence (max 30 words) saying what happened and why it matters.\n"
        "For UPDATE stories, say what is new compared with the earlier report.\n"
        "Use only facts given; do not invent numbers. No markdown.\n"
        'Reply with ONLY JSON: {{"0": "sentence", "1": "sentence", ...}}',
        "{listing}",
        default={},
        listing=listing,
    )
    lines = lines if isinstance(lines, dict) else {}
    picked = [{**p, "line": str(lines.get(str(i)) or p["summary"][:200] or "").strip()}
              for i, p in enumerate(picked)]

    now = datetime.now()
    title = ("🌅 Morning Briefing" if now.hour < 12 else "☀️ Afternoon Update" if now.hour < 17
             else "🌙 Evening Update")
    parts = [f"<b>{title}</b> · {now.strftime('%d %b, %I:%M %p')}"]
    current = None
    for n, p in enumerate(picked, 1):
        if p["section"] != current:
            current = p["section"]
            parts.append("\n🇮🇳 <b>INDIA</b>" if current == "india" else "\n💻 <b>TECH & AI</b>")
        tag = "🔄 UPDATE" if p["tag"] == "UPDATE" else "✨ NEW"
        parts.append(
            f"\n{n}. <b>{escape(p['title'])}</b>  <i>{tag}</i>\n"
            f"{escape(p['line'])}\n"
            f"{escape(verdict_line(p['verdict'], p['outlets']))} · <a href=\"{escape(p['url'])}\">Read</a>"
        )
    parts.append("\n💬 Tap a number to discuss · or pick a section 👇")
    return {"picked": picked, "message": "\n".join(parts)}


def dispatch_node(state: NewsState) -> dict:
    print("🚀 [5/5 Dispatch] Sending to Telegram...")
    if not state["picked"]:
        print("   Nothing new since the last briefing — skipping this send.")
        return {"status": "NOTHING_NEW"}
    ids = []
    for p in state["picked"]:
        sid = upsert_story(p["section"], p["title"], p["url"], p["source"], p.get("line") or p["summary"])
        set_story_verdict(sid, p["verdict"], p["outlets"])
        ids.append(sid)

    print("  ", send_telegram(state["message"], buttons=discuss_buttons(ids) + section_buttons(),
                              parse_mode="HTML"))

    DIGEST_FILE.write_text(f"# News Digest — {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n{state['message']}\n",
                           encoding="utf-8")
    save_history([p["title"] for p in state["picked"]])
    mark_sent([(u, p["title"]) for p in state["picked"] for u in [p["url"]] + p.get("coverage", [])])
    return {"status": "SUCCESS"}


def build_workflow():
    init_db()
    wf = StateGraph(NewsState)
    for name, fn in (("fetch", fetch_node), ("curate", curate_node), ("verify", verify_node),
                     ("editor", editor_node), ("dispatch", dispatch_node)):
        wf.add_node(name, fn)
    wf.set_entry_point("fetch")
    wf.add_edge("fetch", "curate")
    wf.add_edge("curate", "verify")
    wf.add_edge("verify", "editor")
    wf.add_edge("editor", "dispatch")
    wf.add_edge("dispatch", END)
    return wf.compile()


if __name__ == "__main__":
    print("\n" + "=" * 60 + "\n🤖 DAILY NEWS BRIEFING PIPELINE\n" + "=" * 60)
    build_workflow().invoke({})
    print("=" * 60 + "\n✅ DONE\n" + "=" * 60)
