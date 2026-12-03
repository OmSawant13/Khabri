"""verify.py — Cross-source verification of a story.

A story is ✅ Verified when 2 or more different trusted outlets report it.
Feed duplicates count for free; Brave is only called when that isn't enough.
"""

from .brave_tools import brave_search
from .sources import outlet_for, same_story, keywords, clean

VERIFIED, SINGLE, UNKNOWN = "verified", "single", "unchecked"

BADGE = {VERIFIED: "✅", SINGLE: "⚠️", UNKNOWN: "▫️"}


def verify_story(title: str, known_outlets: list = None, use_brave: bool = True) -> dict:
    """Return {verdict, outlets, evidence} where evidence is matching Brave results."""
    outlets = list(dict.fromkeys(known_outlets or []))
    evidence = []

    if len(outlets) < 2 and use_brave:
        query = " ".join(list(keywords(title))[:10]) or title
        for r in brave_search(query, kind="news", count=20, freshness="pw"):
            _, name = outlet_for(r["url"])
            if same_story(title, r["title"]):
                evidence.append({**r, "title": clean(r["title"]), "description": clean(r["description"]),
                                 "outlet": name or "unverified site"})
                if name and name not in outlets:
                    outlets.append(name)

    if len(outlets) >= 2:
        verdict = VERIFIED
    elif use_brave or outlets:
        verdict = SINGLE
    else:
        verdict = UNKNOWN
    return {"verdict": verdict, "outlets": outlets, "evidence": evidence[:6]}


def verdict_line(verdict: str, outlets: list) -> str:
    if verdict == VERIFIED:
        return f"✅ Verified by {', '.join(outlets[:4])}"
    if verdict == SINGLE:
        return f"⚠️ Single source ({outlets[0]})" if outlets else "⚠️ Not confirmed by a trusted outlet"
    return "▫️ Not checked yet"
