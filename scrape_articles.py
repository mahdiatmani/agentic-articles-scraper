#!/usr/bin/env python3
"""
Article Scraper - Extract full articles from news sites

Uses saved selectors from news_structures collection to extract articles.

Usage:
    python scrape_articles.py                    # Process all sites
    python scrape_articles.py --site https://www.bbc.com  # Process one site
    python scrape_articles.py --limit 20         # Extract up to 20 articles per site
"""

import argparse
import sys
from agents import ArticleScraperAgent
from utils import Storage


def main():
    parser = argparse.ArgumentParser(
        description="Extract full articles from news sites using saved selectors",
    )
    parser.add_argument(
        "--site",
        help="Specific site URL to process (default: all sites)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Max articles to extract per site (default: 10)",
    )
    parser.add_argument("--model", default="llama3.2-vision", help="Ollama model")
    parser.add_argument("--ollama-url", default="http://localhost:11434", help="Ollama server URL")
    parser.add_argument("--mongo-uri", default="mongodb://localhost:27017", help="MongoDB URI")
    parser.add_argument("--mongo-db", default="PARL", help="MongoDB database name")
    parser.add_argument("--headless", action="store_true", help="Run browser headless")
    parser.add_argument("--no-vision", action="store_true", help="Text-only mode")
    parser.add_argument("--force", action="store_true", help="Re-extract existing articles")
    parser.add_argument("--timeout", type=int, default=60000, help="Timeout in ms")

    args = parser.parse_args()

    print("=" * 60)
    print("📰 Article Scraper Agent")
    print("=" * 60)
    print(f"   Model: {args.model}")
    print(f"   MongoDB: {args.mongo_uri} / {args.mongo_db}")
    print(f"   Limit per site: {args.limit}")
    if args.site:
        print(f"   Site filter: {args.site}")
    print("=" * 60)

    # Check how many structures we have
    storage = Storage(uri=args.mongo_uri, database=args.mongo_db)
    if not storage.is_available():
        print(f"\n❌ MongoDB not available at {args.mongo_uri}")
        sys.exit(1)
    
    structures = storage.get_all_structures()
    print(f"\n📚 Found {len(structures)} saved news structure(s)")
    
    if not structures:
        print("   No news structures found. Run main.py first to analyze sites.")
        sys.exit(1)
    
    for s in structures:
        print(f"   • {s.get('site_url', 'Unknown')}")
    
    storage.close()

    # Create agent
    agent = ArticleScraperAgent(
        ollama_model=args.model,
        ollama_url=args.ollama_url,
        headless=args.headless,
        use_vision=not args.no_vision,
        timeout=args.timeout,
        mongo_uri=args.mongo_uri,
        mongo_db=args.mongo_db,
    )
    
    print(f"\n   Vision mode: {agent.use_vision}")

    # Check Ollama
    if not agent.ollama.is_available():
        print(f"\n❌ Ollama not available at {args.ollama_url}")
        print("   Run: ollama serve")
        sys.exit(1)

    # Run the agent
    agent.start_browser()
    
    try:
        result = agent.run(
            site_url=args.site,
            limit=args.limit,
            skip_existing=not args.force,
        )
    finally:
        agent.stop_browser()

    # Summary
    print("\n" + "=" * 60)
    print("📊 SUMMARY")
    print("=" * 60)
    print(f"   Sites processed: {result['sites_processed']}")
    print(f"   ✅ Articles extracted: {result['articles_extracted']}")
    print(f"   ⏭️ Articles skipped: {result['articles_skipped']}")
    print(f"   ❌ Errors: {len(result['errors'])}")
    
    if result['errors']:
        print(f"\n⚠️ Errors:")
        for err in result['errors'][:5]:
            print(f"   • {err}")
    
    # Show total in DB
    storage = Storage(uri=args.mongo_uri, database=args.mongo_db)
    total = storage.get_articles_count()
    storage.close()
    print(f"\n💾 Total articles in database: {total}")

    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
