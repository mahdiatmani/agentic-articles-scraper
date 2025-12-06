#!/usr/bin/env python3
"""
Scraper Agents - Main entry point
"""

import argparse
import sys
from agents import NewsFinderAgent


def main():
    parser = argparse.ArgumentParser(
        description="Find the News section link on a website using AI",
    )
    parser.add_argument("url", help="URL to scrape")
    parser.add_argument("--model", default="deepseek-v3.1:671b-cloud", help="Ollama model")
    parser.add_argument("--ollama-url", default="http://localhost:11434", help="Ollama server URL")
    parser.add_argument("--db", default="scraper_data.json", help="Database file path")
    parser.add_argument("--no-save", action="store_true", help="Don't save to database")
    parser.add_argument("--headless", action="store_true", help="Run browser headless")
    parser.add_argument("--no-vision", action="store_true", help="Text-only mode (no screenshots)")
    parser.add_argument("--timeout", type=int, default=60000, help="Timeout in ms (default: 60000)")

    args = parser.parse_args()

    print("=" * 50)
    print("🤖 News Section Finder")
    print("=" * 50)
    print(f"   URL: {args.url}")
    print(f"   Model: {args.model}")
    print("=" * 50)

    with NewsFinderAgent(
        ollama_model=args.model,
        ollama_url=args.ollama_url,
        headless=args.headless,
        use_vision=not args.no_vision,
        timeout=args.timeout,
        db_path=args.db,
    ) as agent:
        if not agent.ollama.is_available():
            print("❌ Ollama not available at", args.ollama_url)
            print("   Run: ollama serve")
            sys.exit(1)

        result = agent.run(args.url, save=not args.no_save)

    print("\n" + "=" * 50)
    if result["success"]:
        print(f"✅ News section found!")
        print(f"   {result['news_section']['href']}")
    else:
        print(f"❌ Failed: {result.get('error')}")

    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
