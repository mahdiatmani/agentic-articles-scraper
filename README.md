# News Scraper Agent 🤖

AI-powered news scraper that automatically:
1. **Finds** the news section on a website
2. **Identifies** the news card structure (CSS selectors)
3. **Extracts** all articles and saves them to MongoDB

## Setup

```bash
pip install -r requirements.txt
playwright install chromium

# Start Ollama
ollama serve
```

## Usage

```bash
# Process sites from CSV
python main.py sites.csv --model deepseek-v3.1:671b-cloud

# Process single site
python main.py https://www.bbc.com --model deepseek-v3.1:671b-cloud

# Extract more articles per site
python main.py sites.csv --limit 50 --model deepseek-v3.1:671b-cloud

# Force re-process existing sites
python main.py sites.csv --force --model deepseek-v3.1:671b-cloud
```

## Options

| Option | Default | Description |
|--------|---------|-------------|
| `input` | required | CSV file or single URL |
| `--limit` | 10 | Max articles to extract per site |
| `--model` | llama3.2-vision | Ollama model |
| `--mongo-uri` | mongodb://localhost:27017 | MongoDB URI |
| `--mongo-db` | PARL | Database name |
| `--force` | false | Re-process existing sites |
| `--headless` | false | No browser window |
| `--delay` | 2 | Seconds between sites |

## What It Does

For each site in your CSV:

```
[1/3] 🌐 https://www.bbc.com
============================================================

📍 Step 1: Finding news section...
   ✅ Found: News → https://www.bbc.com/news

📍 Step 2: Finding news card structure...
   ✅ Found structure:
      Card: .media-list__item
      Title: h3

📍 Step 3: Getting article links...
   Found 25 article links

📍 Step 4: Extracting articles...
   [1/10] https://www.bbc.com/news/article-123...
      ✅ Breaking: Major Event Happens...
   [2/10] https://www.bbc.com/news/article-456...
      ✅ Politics: New Policy Announced...
   ...
```

## MongoDB Collections

### `news_structures` - CSS selectors for each site
```json
{
  "site_url": "https://www.bbc.com",
  "news_url": "https://www.bbc.com/news",
  "selectors": {
    "card": ".media-list__item",
    "title": "h3",
    "link": "a",
    "date": "time"
  }
}
```

### `articles` - Extracted articles
```json
{
  "url": "https://www.bbc.com/news/article-123",
  "title": "Breaking: Major Event Happens",
  "authors": "John Smith",
  "publish_date": "2024-12-05",
  "language": "en",
  "main_image": "https://...",
  "maintext": "Full article text...",
  "scraped_at": "2024-12-06T10:30:00Z"
}
```

## Query Your Data

```python
from pymongo import MongoClient

client = MongoClient("mongodb://localhost:27017")
db = client["PARL"]

# Get all articles
for article in db.articles.find().limit(10):
    print(f"{article['title']}")
    print(f"  {article['url']}")
    print()

# Count by site
pipeline = [
    {"$group": {"_id": {"$substr": ["$url", 0, 30]}, "count": {"$sum": 1}}}
]
for site in db.articles.aggregate(pipeline):
    print(f"{site['_id']}: {site['count']}")
```

## CSV Format

```csv
url
https://www.bbc.com
https://www.cnn.com
https://www.reuters.com
```

## Project Structure

```
scraper-agents/
├── agents/
│   └── base_agent.py      # Browser + LLM base class
├── utils/
│   ├── ollama_client.py   # Ollama API client
│   ├── storage.py         # MongoDB storage
│   └── csv_loader.py      # CSV file loader
├── main.py                # Main scraper script
└── sites_example.csv      # Example CSV
```
