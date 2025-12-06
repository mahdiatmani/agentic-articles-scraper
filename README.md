# Scraper Agents 🤖

AI-powered web scraper that finds the **News section link** on any website.

Uses **Playwright** + **Ollama** (local LLMs) + **TinyDB** (simple JSON storage).

## Setup

```bash
pip install -r requirements.txt
playwright install chromium

# Pull a vision model for Ollama
ollama pull llama3.2-vision
ollama serve
```

## Usage

```bash
# Find the News section link on BBC
python main.py https://www.bbc.com

# Output example:
# ✅ News section found!
#    https://www.bbc.com/news

# Text-only mode (faster, no screenshots)
python main.py https://www.bbc.com --no-vision

# Don't save to database
python main.py https://www.bbc.com --no-save
```

## What It Does

1. Opens the URL with Playwright
2. Takes a screenshot + extracts all links
3. Asks your local LLM: "Which link is the News section?"
4. Returns the news section URL (like `/news`)
5. Saves to `scraper_data.json`

## View Saved Data

```python
from utils import Storage

storage = Storage("scraper_data.json")
for doc in storage.get_recent_news():
    print(f"Source: {doc['source_url']}")
    print(f"News:   {doc['news_url']}")
```

## Project Structure

```
scraper-agents/
├── agents/
│   ├── base_agent.py      # Browser + LLM base class
│   └── news_finder.py     # News section finder
├── utils/
│   ├── ollama_client.py   # Ollama API client
│   └── storage.py         # TinyDB storage
└── main.py
```
