"""scheduler.py — Sends the news briefing 3 times a day.

Times (override with SCHEDULE_TIMES in .env, comma separated):
- 08:00  🌅 Morning Briefing
- 14:00  ☀️ Afternoon Update
- 20:00  🌙 Evening Update

Already-sent stories are never repeated; real new developments come as 🔄 UPDATE.
If nothing new happened since the last briefing, that send is skipped.
"""

import os
import time
from datetime import datetime
from pathlib import Path

import schedule
from dotenv import load_dotenv

from agent import build_workflow

load_dotenv(Path(__file__).parent / ".env")

TIMES = [t.strip() for t in os.getenv("SCHEDULE_TIMES", "08:00,14:00,20:00").split(",") if t.strip()]


def run_news_job():
    print("\n" + "=" * 60)
    print(f"⏰ [{datetime.now():%Y-%m-%d %H:%M:%S}] RUNNING NEWS BRIEFING")
    print("=" * 60)
    try:
        build_workflow().invoke({})
    except Exception as e:
        print(f"❌ Briefing failed: {e}")
    print(f"✅ Finished at {datetime.now():%H:%M:%S}. Waiting for next run...\n")


for t in TIMES:
    schedule.every().day.at(t).do(run_news_job)


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("🕒 NEWS SCHEDULER ACTIVE")
    print(f"Current time: {datetime.now():%H:%M:%S}")
    print(f"Briefings at: {', '.join(TIMES)} every day")
    print("=" * 60 + "\n(Ctrl+C to exit)\n")
    while True:
        schedule.run_pending()
        time.sleep(10)
