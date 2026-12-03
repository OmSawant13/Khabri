# 🗞️ Khabri — AI News Briefing & Interactive Telegram Buddy

**Khabri** is an automated, fact-checked daily news briefing pipeline and interactive Telegram assistant built with **LangGraph**, **Groq LLMs**, **Brave Search**, **RSS Feeds**, **SQLite**, and **FastMCP**.

It curates high-signal **India** and **Tech & AI** stories, cross-verifies claims across trusted outlets, skips repeat headlines using a 7-day SQLite memory, tracks **Indian stock market** indices & your custom NSE watchlist, and lets you discuss any story right inside Telegram.

---

## ✨ Key Features

- 🤖 **5-Stage LangGraph Pipeline (`agent.py`)** — Fetches RSS feeds, curates top stories with an LLM, cross-checks coverage across trusted outlets, writes crisp one-line summaries, and dispatches an HTML briefing with inline buttons to Telegram.
- 🔁 **Zero-Repeat Memory & `NEW` vs `UPDATE` Tagging** — Tracks already-sent URLs and headline keyword overlap (`REPEAT_OVERLAP = 0.8`) in SQLite (`sent_stories`) so you never get duplicate news. Ongoing stories only return as `🔄 UPDATE` if there is a genuinely new development.
- ✅ **Cross-Source Verification (`verify.py`)** — Automatically marks stories reported by 2+ trusted outlets (`✅ Verified`), flags single-outlet reports (`⚠️ Single source`), and falls back to Brave Search only when RSS corroboration isn't enough.
- 💬 **Interactive Telegram Bot & Terminal Mode (`chat.py`)** — Tap `💬 N` under any story to get an instant explainer and ask follow-up questions grounded in live Brave Search results and conversation history.
- 📈 **Indian Markets & Watchlist (`stocks.py`)** — Live snapshot of **Nifty 50**, **Sensex**, **Bank Nifty**, **USD/INR**, top big-cap gainers/losers, plus `/watch` and `/unwatch` for your personal `.NS` stocks.
- 🕒 **3x Daily Scheduler (`scheduler.py`)** — Automatically sends **🌅 Morning Briefing** (`08:00`), **☀️ Afternoon Update** (`14:00`), and **🌙 Evening Update** (`20:00`) — and skips sending if nothing new happened.
- 🔌 **FastMCP Server (`server.py`)** — Exposes news fetching, section headlines, verification, search, and Telegram dispatch as MCP tools.

---

## 🏗️ Architecture & Pipeline

```text
  📡 RSS Feeds (Trusted Indian & Tech Outlets)
         │
         ▼
  [1/5 Fetch]   ──► Drop 7-day repeats (URL + keyword overlap >= 0.8), flag follow-ups
         │
         ▼
  [2/5 Curate]  ──► Groq LLM picks up to 3 [india] + 2 [tech] stories (NEW vs UPDATE)
         │
         ▼
  [3/5 Verify]  ──► Feed corroboration + Brave Search cross-check across TRUSTED domains
         │
         ▼
  [4/5 Edit]    ──► Groq LLM writes 1-sentence summary (<= 30 words) per story
         │
         ▼
  [5/5 Dispatch]──► Save to SQLite + news_digest.md + history.json ──► 📲 Telegram HTML + Inline Buttons
```

---

## 📰 Sections & Trusted Sources

| Command / Button | Section | Highlights |
| :--- | :--- | :--- |
| 🇮🇳 `/india` | **India** | The Hindu, Indian Express, Hindustan Times, NDTV (+ Brave-verified top stories) |
| 📈 `/stocks` | **Stocks** | Nifty 50, Sensex, Bank Nifty, USD/INR, big-cap movers, personal watchlist & market news |
| 💻 `/tech` | **Tech & AI** | The Guardian AI, MIT Tech Review, The Hindu Sci-Tech, Mint Tech |
| 💼 `/business` | **Business** | The Hindu Business, Mint, Moneycontrol, Economic Times |
| 🏏 `/sports` | **Sports** | The Hindu Sport, Indian Express Sports, NDTV Sports |
| 🌍 `/world` | **World** | The Hindu International, Indian Express World, The Guardian World |

Verification badges used across briefings and sections:
- `✅` — Verified by **2+ trusted outlets**
- `⚠️` — **Single source** or not yet confirmed by a second trusted outlet
- `▫️` — **Not checked with Brave yet** (tapping `💬` verifies it on demand)

---

## 💬 Bot Commands

| Command | Action |
| :--- | :--- |
| `/start`, `/help` | Show help menu and section shortcut buttons |
| `/today` | Trigger the full 5-stage daily briefing pipeline right now |
| `/india`, `/stocks`, `/tech`, `/business`, `/sports`, `/world` | Fetch top 6 headlines for that section (cached for 30 mins) |
| `/check <claim>` | Fact-check any claim via Brave Web + News search (`✅ Likely true`, `❌ Likely false`, `⚠️ Unverified / mixed`) |
| `/search <topic>` | Search past-week news on any topic across trusted outlets |
| `/watch <SYMBOL>` | Add an NSE stock to your watchlist (e.g. `/watch RELIANCE`), or view your current watchlist |
| `/unwatch <SYMBOL>` | Remove a stock from your watchlist |
| `/done` | Exit the active story discussion |
| *Any plain text* | Chat with Khabri about the active story (or recent stories) |

---

## 📁 Project Structure

```text
Khabri/
├── agent.py              # 🤖 LangGraph 5-node daily briefing workflow
├── chat.py               # 💬 Interactive Telegram bot & --terminal CLI mode
├── sections.py           # 🗂️ Section builders, 30-min cache, stocks snapshot & inline buttons
├── db.py                 # 🗄️ SQLite persistence (8 tables) & JSON migration
├── llm.py                # 🧠 Groq LLM wrapper (ChatGroq), thinking-tag stripper & JSON parser
├── scheduler.py          # 🕒 Daily 08:00 / 14:00 / 20:00 briefing scheduler
├── server.py             # 🔌 FastMCP server exposing news, verify, search & Telegram tools
├── .gitignore            # 🙈 Ignores .env, .venv, __pycache__/, *.db
├── history.json          # 🧾 Rolling list of past covered story headlines
├── raw_news.json         # 📥 Latest raw articles logged by MCP fetch_news
├── news_digest.md        # 📝 Latest generated HTML digest snapshot
└── tools/
    ├── __init__.py       # 📦 Package exports (fetch_news, send_telegram)
    ├── sources.py        # 🌐 TRUSTED outlet map, RSS FEEDS & keyword/overlap matching
    ├── verify.py         # ✅ Cross-source story verification (RSS + Brave)
    ├── brave_tools.py    # 🔎 Brave Search client with SQLite cache & 1.1s rate limit
    ├── stocks.py         # 📈 Yahoo Finance chart API quotes & NSE big-cap movers
    ├── telegram_tools.py # 📲 Telegram Bot API sender (HTML + plain-text fallback & keyboards)
    └── news_tools.py     # 📰 Guardian / MIT Tech Review / DeepLearning.AI fetcher
```

---

## ⚙️ Setup & Installation

### 1. Clone & Create Virtual Environment

```bash
git clone https://github.com/OmSawant13/Khabri.git
cd Khabri
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install langgraph langchain-groq langchain-core python-dotenv requests feedparser schedule mcp
```

### 3. Configure `.env`

Create a `.env` file in the project root (already gitignored):

```env
# Required for LLM curation, summaries & Q&A
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=qwen/qwen3.8-27b

# Required for Telegram delivery & interactive bot (leave blank for local test mode)
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
TELEGRAM_CHAT_ID=your_numeric_chat_id

# Required for cross-source verification, /check, and /search
BRAVE_API_KEY=your_brave_search_api_key

# Optional: override daily scheduler times (24h HH:MM, comma-separated)
SCHEDULE_TIMES=08:00,14:00,20:00
```

> 💡 **Tip:** If `TELEGRAM_BOT_TOKEN` or `TELEGRAM_CHAT_ID` is not set, `send_telegram()` automatically runs in **Test Mode** and prints the formatted message to your console.

---

## 🚀 Usage

### 1️⃣ Run a One-Off Daily Briefing
```bash
python agent.py
```

### 2️⃣ Start the Interactive Telegram Bot
```bash
python chat.py
```

### 3️⃣ Test in Terminal Mode (No Telegram Required)
```bash
python chat.py --terminal
```
Supports all `/commands`, plain-text chat, and `tap d:12` or `tap s:india` to simulate inline button presses.

### 4️⃣ Run the 3x Daily Scheduler
```bash
python scheduler.py
```

### 5️⃣ Run the FastMCP Server
```bash
python server.py
```
Exposes `fetch_news`, `get_section`, `verify_news`, `search_news`, and `send_telegram` over MCP.

### 6️⃣ Initialize / Inspect SQLite Database
```bash
python db.py
```

---

## 🗄️ SQLite Database (`news.db`)

All state is stored locally in `news.db` (zero external DB dependencies):

| Table | Purpose |
| :--- | :--- |
| `raw_articles` | Raw headlines logged by `news_tools.py` / `raw_news.json` |
| `curated_stories` | Rolling history of covered briefing headlines |
| `stories` | Stories shown in briefings/sections (IDs power `💬` inline buttons) |
| `sent_stories` | 7-day no-repeat memory storing sent story URLs + corroborating coverage URLs |
| `brave_cache` | Cached Brave Search responses to minimize API usage |
| `chat_history` | Per-chat Telegram/terminal message history |
| `chat_state` | Tracks which `story_id` each chat is currently discussing |
| `watchlist` | Per-user NSE stock watchlist (`/watch` & `/unwatch`) |
