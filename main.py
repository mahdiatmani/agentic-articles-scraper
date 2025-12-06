#!/usr/bin/env python3
"""
Scraper Agents - Find news sections and extract articles

Workflow:
1. Find news section on each site
2. Identify news card structure (CSS selectors)
3. Extract all articles from the news cards
4. Save everything to MongoDB

Usage:
    python main.py sites.csv
    python main.py https://www.bbc.com
"""

import argparse
import sys
import time
import json
import re
from pathlib import Path
from urllib.parse import urljoin

from agents.base_agent import BaseAgent
from utils.storage import Storage
from utils.csv_loader import load_sites_from_csv


class ScraperAgent(BaseAgent):
    """Combined agent that finds news and extracts articles."""

    VISION_MODELS = [
        "llama3.2-vision", "llava", "llava-llama3", "llava-phi3",
        "moondream", "bakllava", "cogvlm", "minicpm-v",
    ]

    def __init__(
        self,
        ollama_model: str = "llama3.2-vision",
        ollama_url: str = "http://localhost:11434",
        headless: bool = False,
        use_vision: bool = True,
        timeout: int = 60000,
        mongo_uri: str = "mongodb://localhost:27017",
        mongo_db: str = "PARL",
    ):
        super().__init__(ollama_model, ollama_url, headless, timeout)
        
        model_lower = ollama_model.lower()
        is_vision_model = any(v in model_lower for v in self.VISION_MODELS)
        
        if use_vision and not is_vision_model:
            print(f"⚠️ Model '{ollama_model}' is text-only, disabling vision mode")
            self.use_vision = False
        else:
            self.use_vision = use_vision
            
        self.storage = Storage(uri=mongo_uri, database=mongo_db)

    # ==================== STEP 1: Find News Section ====================
    
    def find_news_section(self) -> dict | None:
        """Find the news section link on the page."""
        elements = self.get_clickable_elements()
        links = [el for el in elements if el.get("href") and el["tag"] == "a"]
        
        nav_links = []
        for el in links:
            text = (el.get("text") or el.get("ariaLabel") or el.get("title") or "").strip()
            href = el.get("href", "")
            if text and len(text) < 50 and len(href) < 150:
                nav_links.append(el)
        
        nav_links = nav_links[:50]
        
        elements_text = "\n".join([
            f"[{i}] {el['text'] or el['ariaLabel'] or el['title']} | {el['href'][:80]}"
            for i, el in enumerate(nav_links)
        ])

        prompt = f"""Find the MAIN NEWS SECTION navigation link.

Looking for a link like "News" that goes to the news section (e.g., /news).
NOT individual articles - the main news category link.

LINKS:
{elements_text}

Return JSON only:
{{"index": <number>, "reason": "<reason>"}}

If not found: {{"index": -1, "reason": "not found"}}"""

        try:
            if self.use_vision:
                screenshot = self.take_screenshot()
                response = self.ollama.generate(prompt, images=[screenshot])
            else:
                response = self.ollama.generate(prompt)
        except Exception as e:
            print(f"   ⚠️ LLM error: {str(e)[:40]}")
            response = self.ollama.generate(prompt)

        try:
            cleaned = re.sub(r'```json?\s*|```', '', response.strip())
            match = re.search(r'\{[^}]+\}', cleaned)
            if match:
                parsed = json.loads(match.group())
                idx = parsed.get("index", -1)
                if 0 <= idx < len(nav_links):
                    return {
                        "text": nav_links[idx].get("text") or nav_links[idx].get("ariaLabel"),
                        "href": nav_links[idx].get("href"),
                    }
        except Exception:
            pass
        
        return None

    # ==================== STEP 2: Find News Card Structure ====================
    
    def find_news_cards(self) -> dict | None:
        """Find the news card structure on the current page."""
        patterns = self._get_card_patterns()
        
        if not patterns:
            return self._analyze_html_for_cards()
        
        patterns = patterns[:10]
        
        patterns_text = "\n".join([
            f"[{i}] selector='{p['selector']}' count={p['count']} hasDate={p.get('hasDate', False)}\n    Title: {p.get('sampleTitle', 'N/A')[:60]}"
            for i, p in enumerate(patterns)
        ])

        prompt = f"""Find the NEWS ARTICLE cards pattern.

PATTERNS:
{patterns_text}

Pick the pattern with actual NEWS ARTICLES and return CSS selectors.

Return JSON only:
{{
    "pattern_index": <number>,
    "card": "<css selector>",
    "title": "<title selector within card>",
    "link": "<link selector within card>",
    "description": "<description selector or empty>",
    "image": "<image selector or empty>",
    "date": "<date selector or empty>"
}}"""

        try:
            response = self.ollama.generate(prompt)
            cleaned = re.sub(r'```json?\s*|```', '', response.strip())
            match = re.search(r'\{[\s\S]*?\}', cleaned)
            if match:
                parsed = json.loads(match.group())
                card_sel = parsed.get("card", "")
                if card_sel and self.page.locator(card_sel).count() >= 3:
                    return parsed
        except Exception:
            pass
        
        if patterns and patterns[0].get("score", 0) >= 5:
            best = patterns[0]
            return {
                "card": best["selector"],
                "title": "h2, h3, h4",
                "link": "a",
                "description": "p",
                "image": "img",
                "date": "time, .date",
            }
        
        return self._analyze_html_for_cards()

    def _get_card_patterns(self) -> list[dict]:
        """Find repeated card patterns in the page."""
        return self.page.evaluate("""
            () => {
                const results = [];
                const selectors = [
                    '.news-item', '.news-card', '.article-card', '.story-card',
                    '.post-item', '.card-news', '.teaser', '.listing-item',
                    '[class*="news-"][class*="item"]', '[class*="article-"][class*="card"]',
                    'article:has(h2)', 'article:has(h3)', '.views-row',
                    'ul.news li', '.news-list li', '.article-list li'
                ];
                
                for (const selector of selectors) {
                    try {
                        const elements = document.querySelectorAll(selector);
                        if (elements.length >= 3 && elements.length <= 100) {
                            const sample = elements[0];
                            const rect = sample.getBoundingClientRect();
                            
                            if (rect.width < 150 || rect.height < 80) continue;
                            
                            const hasHeading = sample.querySelector('h1, h2, h3, h4') !== null;
                            const hasLink = sample.querySelector('a') !== null;
                            const hasDate = sample.querySelector('time, [datetime], .date') !== null ||
                                          /\\d{1,2}[\\/-]\\d{1,2}[\\/-]\\d{2,4}/i.test(sample.innerText);
                            const hasImage = sample.querySelector('img') !== null;
                            
                            if (hasHeading && hasLink) {
                                const headingEl = sample.querySelector('h1, h2, h3, h4');
                                results.push({
                                    selector: selector,
                                    count: elements.length,
                                    hasDate: hasDate,
                                    hasImage: hasImage,
                                    sampleTitle: headingEl?.innerText?.trim().substring(0, 100) || '',
                                    score: (hasHeading ? 3 : 0) + (hasDate ? 3 : 0) + (hasImage ? 1 : 0)
                                });
                            }
                        }
                    } catch (e) {}
                }
                
                results.sort((a, b) => b.score - a.score);
                return results;
            }
        """)

    def _analyze_html_for_cards(self) -> dict | None:
        """Fallback: analyze HTML to find card patterns."""
        html = self.page.evaluate("""
            () => {
                const main = document.querySelector('main, .content, #content, article') || document.body;
                const clone = main.cloneNode(true);
                clone.querySelectorAll('script, style, svg').forEach(el => el.remove());
                return clone.innerHTML.substring(0, 5000);
            }
        """)
        
        prompt = f"""Find NEWS ARTICLE card selectors in this HTML.

HTML:
{html[:4000]}

Return JSON only:
{{
    "card": "<css selector for card container>",
    "title": "<title selector>",
    "link": "<link selector>",
    "description": "<description or empty>",
    "image": "<image or empty>",
    "date": "<date or empty>"
}}"""

        response = self.ollama.generate(prompt)
        
        try:
            cleaned = re.sub(r'```json?\s*|```', '', response.strip())
            match = re.search(r'\{[\s\S]*?\}', cleaned)
            if match:
                return json.loads(match.group())
        except Exception:
            pass
        
        return None

    # ==================== STEP 3: Get Article Links ====================
    
    def get_article_links(self, selectors: dict) -> list[str]:
        """Get all article links using the selectors."""
        card_selector = selectors.get("card", "")
        link_selector = selectors.get("link", "a")
        
        if not card_selector:
            return []
        
        current_url = self.page.url
        links = []
        
        try:
            cards = self.page.locator(card_selector).all()
            
            for card in cards:
                try:
                    link_el = card.locator(link_selector).first
                    href = link_el.get_attribute("href")
                    if href:
                        absolute_url = urljoin(current_url, href)
                        if self._is_article_url(absolute_url):
                            links.append(absolute_url)
                except Exception:
                    continue
        except Exception as e:
            print(f"   ⚠️ Error getting links: {e}")
        
        # Remove duplicates
        return list(dict.fromkeys(links))

    def _is_article_url(self, url: str) -> bool:
        """Check if URL looks like an article."""
        skip_patterns = [
            '/category/', '/tag/', '/author/', '/page/',
            '/search', '/login', '/register', '/contact',
            '/about', '/privacy', '/terms', '/feed',
            '#', 'javascript:', 'mailto:'
        ]
        url_lower = url.lower()
        return not any(pattern in url_lower for pattern in skip_patterns)

    # ==================== STEP 4: Extract Article Content ====================
    
    def extract_article(self, url: str) -> dict | None:
        """Extract full article content from URL."""
        try:
            self.navigate(url, wait_after=2.0)
        except Exception as e:
            print(f"      ⚠️ Failed to load: {str(e)[:30]}")
            return None
        
        # Extract from HTML
        article = self._extract_from_html()
        article["url"] = url
        
        # Use LLM if we didn't get enough
        if not article.get("title") or not article.get("maintext"):
            llm_data = self._extract_with_llm()
            for key, value in llm_data.items():
                if not article.get(key):
                    article[key] = value
        
        # Detect language
        if not article.get("language"):
            article["language"] = self.page.evaluate(
                "() => document.documentElement.lang || 'en'"
            ).split('-')[0]
        
        return article if article.get("title") else None

    def _extract_from_html(self) -> dict:
        """Extract article data using HTML patterns."""
        return self.page.evaluate("""
            () => {
                const data = {
                    title: '', authors: '', publish_date: '',
                    main_image: '', maintext: '', language: ''
                };
                
                // Title
                for (const sel of ['h1.title', 'article h1', '.article h1', 'h1', 'meta[property="og:title"]']) {
                    const el = document.querySelector(sel);
                    if (el) {
                        data.title = el.content || el.innerText?.trim();
                        if (data.title) break;
                    }
                }
                
                // Authors
                for (const sel of ['[itemprop="author"]', '.author', '.byline', 'meta[name="author"]']) {
                    const el = document.querySelector(sel);
                    if (el) {
                        data.authors = el.content || el.innerText?.trim();
                        if (data.authors) break;
                    }
                }
                
                // Date
                for (const sel of ['time[datetime]', '[itemprop="datePublished"]', 'meta[property="article:published_time"]', '.date']) {
                    const el = document.querySelector(sel);
                    if (el) {
                        data.publish_date = el.getAttribute('datetime') || el.content || el.innerText?.trim();
                        if (data.publish_date) break;
                    }
                }
                
                // Image
                for (const sel of ['meta[property="og:image"]', 'article img', '.article img', 'figure img']) {
                    const el = document.querySelector(sel);
                    if (el) {
                        data.main_image = el.content || el.src;
                        if (data.main_image) break;
                    }
                }
                
                // Main text
                for (const sel of ['.article-content', '.article-body', '.post-content', '[itemprop="articleBody"]', 'article']) {
                    const el = document.querySelector(sel);
                    if (el) {
                        const paragraphs = Array.from(el.querySelectorAll('p'))
                            .map(p => p.innerText?.trim())
                            .filter(t => t && t.length > 30);
                        data.maintext = paragraphs.join('\\n\\n');
                        if (data.maintext && data.maintext.length > 200) break;
                    }
                }
                
                data.language = document.documentElement.lang || '';
                return data;
            }
        """)

    def _extract_with_llm(self) -> dict:
        """Use LLM to extract article data."""
        text = self.page.evaluate("""
            () => {
                const article = document.querySelector('article, main, .article') || document.body;
                return article.innerText?.substring(0, 6000) || '';
            }
        """)
        
        prompt = f"""Extract article info from this text.

TEXT:
{text[:5000]}

Return JSON only:
{{
    "title": "<headline>",
    "authors": "<author or empty>",
    "publish_date": "<date or empty>",
    "maintext": "<main text, first 500 words>"
}}"""

        response = self.ollama.generate(prompt)
        
        try:
            cleaned = re.sub(r'```json?\s*|```', '', response.strip())
            match = re.search(r'\{[\s\S]*\}', cleaned)
            if match:
                return json.loads(match.group())
        except Exception:
            pass
        
        return {}

    # ==================== MAIN RUN METHOD ====================
    
    def run(self, url: str, article_limit: int = 10, skip_existing: bool = True) -> dict:
        """
        Full pipeline: find news section → find cards → extract articles.
        
        Args:
            url: Site URL to process
            article_limit: Max articles to extract
            skip_existing: Skip if site/articles already exist
        """
        result = {
            "success": False,
            "site_url": url,
            "news_url": None,
            "selectors": None,
            "articles_found": 0,
            "articles_extracted": 0,
            "articles_skipped": 0,
            "error": None,
        }

        # Check if site already processed
        if skip_existing and self.storage.site_exists(url):
            print(f"⏭️ Site already in database, skipping structure detection...")
            existing = self.storage.get_structure_by_site(url)
            if existing:
                result["news_url"] = existing.get("news_url")
                result["selectors"] = existing.get("selectors")
        
        try:
            # === STEP 1: Find news section (if not cached) ===
            if not result["news_url"]:
                print(f"\n📍 Step 1: Finding news section...")
                self.navigate(url)
                print(f"   Page: {self.page.title()}")
                
                news_link = self.find_news_section()
                
                if news_link:
                    result["news_url"] = news_link["href"]
                    print(f"   ✅ Found: {news_link['text']} → {news_link['href']}")
                else:
                    print(f"   ⚠️ No news section found, using current page")
                    result["news_url"] = url
            
            # === STEP 2: Find card structure (if not cached) ===
            if not result["selectors"]:
                print(f"\n📍 Step 2: Finding news card structure...")
                self.navigate(result["news_url"])
                print(f"   Page: {self.page.title()}")
                
                selectors = self.find_news_cards()
                
                if selectors:
                    result["selectors"] = selectors
                    print(f"   ✅ Found structure:")
                    print(f"      Card: {selectors.get('card', 'N/A')}")
                    print(f"      Title: {selectors.get('title', 'N/A')}")
                    
                    # Save structure
                    self.storage.save_news_structure(
                        site_url=url,
                        news_url=result["news_url"],
                        card_selector=selectors.get("card", ""),
                        title_selector=selectors.get("title", ""),
                        link_selector=selectors.get("link", ""),
                        description_selector=selectors.get("description", ""),
                        image_selector=selectors.get("image", ""),
                        date_selector=selectors.get("date", ""),
                        category_selector=selectors.get("category", ""),
                    )
                else:
                    result["error"] = "Could not find news card structure"
                    print(f"   ❌ Could not find card structure")
                    return result
            
            # === STEP 3: Get article links ===
            print(f"\n📍 Step 3: Getting article links...")
            self.navigate(result["news_url"])
            
            article_urls = self.get_article_links(result["selectors"])
            result["articles_found"] = len(article_urls)
            print(f"   Found {len(article_urls)} article links")
            
            if not article_urls:
                result["error"] = "No article links found"
                return result
            
            # Limit articles
            article_urls = article_urls[:article_limit]
            
            # === STEP 4: Extract articles ===
            print(f"\n📍 Step 4: Extracting articles...")
            
            for i, article_url in enumerate(article_urls, 1):
                print(f"\n   [{i}/{len(article_urls)}] {article_url[:60]}...")
                
                # Skip if exists
                if skip_existing and self.storage.article_exists(article_url):
                    print(f"      ⏭️ Already exists, skipping")
                    result["articles_skipped"] += 1
                    continue
                
                # Extract
                article = self.extract_article(article_url)
                
                if article and article.get("title"):
                    self.storage.save_article(article)
                    result["articles_extracted"] += 1
                    print(f"      ✅ {article['title'][:50]}...")
                else:
                    print(f"      ❌ Failed to extract")
            
            result["success"] = True
            
        except Exception as e:
            result["error"] = str(e)
            print(f"❌ Error: {e}")

        return result

    def stop_browser(self):
        """Clean up resources."""
        super().stop_browser()
        self.storage.close()


def main():
    parser = argparse.ArgumentParser(
        description="Find news sections and extract articles",
    )
    parser.add_argument("input", help="CSV file with URLs or a single URL")
    parser.add_argument("--limit", type=int, default=10, help="Max articles per site (default: 10)")
    parser.add_argument("--model", default="llama3.2-vision", help="Ollama model")
    parser.add_argument("--ollama-url", default="http://localhost:11434", help="Ollama server URL")
    parser.add_argument("--mongo-uri", default="mongodb://localhost:27017", help="MongoDB URI")
    parser.add_argument("--mongo-db", default="PARL", help="MongoDB database name")
    parser.add_argument("--headless", action="store_true", help="Run browser headless")
    parser.add_argument("--no-vision", action="store_true", help="Text-only mode")
    parser.add_argument("--force", action="store_true", help="Re-process existing sites/articles")
    parser.add_argument("--timeout", type=int, default=60000, help="Timeout in ms")
    parser.add_argument("--delay", type=int, default=2, help="Delay between sites (seconds)")

    args = parser.parse_args()

    # Load URLs
    input_path = Path(args.input)
    if input_path.exists() and input_path.suffix.lower() == ".csv":
        urls = load_sites_from_csv(args.input)
        print(f"📋 Loaded {len(urls)} sites from {args.input}")
    else:
        urls = [args.input if args.input.startswith("http") else f"https://{args.input}"]
        print(f"🔗 Single URL mode")

    print("\n" + "=" * 60)
    print("🤖 News Scraper Agent")
    print("=" * 60)
    print(f"   Model: {args.model}")
    print(f"   MongoDB: {args.mongo_db}")
    print(f"   Articles per site: {args.limit}")
    print(f"   Sites to process: {len(urls)}")
    print("=" * 60)

    # Create agent
    agent = ScraperAgent(
        ollama_model=args.model,
        ollama_url=args.ollama_url,
        headless=args.headless,
        use_vision=not args.no_vision,
        timeout=args.timeout,
        mongo_uri=args.mongo_uri,
        mongo_db=args.mongo_db,
    )
    
    print(f"   Vision mode: {agent.use_vision}")

    # Check services
    if not agent.ollama.is_available():
        print(f"\n❌ Ollama not available at {args.ollama_url}")
        sys.exit(1)
    
    if not agent.storage.is_available():
        print(f"\n❌ MongoDB not available at {args.mongo_uri}")
        sys.exit(1)
    print(f"   ✅ Services connected")

    # Process sites
    agent.start_browser()
    
    totals = {"success": 0, "failed": 0, "articles": 0, "skipped": 0}
    
    try:
        for i, url in enumerate(urls, 1):
            print(f"\n\n{'='*60}")
            print(f"[{i}/{len(urls)}] 🌐 {url}")
            print("=" * 60)
            
            result = agent.run(
                url,
                article_limit=args.limit,
                skip_existing=not args.force,
            )
            
            if result["success"]:
                totals["success"] += 1
                totals["articles"] += result["articles_extracted"]
                totals["skipped"] += result["articles_skipped"]
            else:
                totals["failed"] += 1
            
            # Delay between sites
            if i < len(urls) and args.delay > 0:
                print(f"\n⏳ Waiting {args.delay}s...")
                time.sleep(args.delay)
    
    finally:
        agent.stop_browser()

    # Summary
    print("\n\n" + "=" * 60)
    print("📊 FINAL SUMMARY")
    print("=" * 60)
    print(f"   Sites processed: {len(urls)}")
    print(f"   ✅ Successful: {totals['success']}")
    print(f"   ❌ Failed: {totals['failed']}")
    print(f"\n   📰 Articles extracted: {totals['articles']}")
    print(f"   ⏭️ Articles skipped: {totals['skipped']}")
    
    # Total in DB
    storage = Storage(uri=args.mongo_uri, database=args.mongo_db)
    print(f"\n💾 Total articles in database: {storage.get_articles_count()}")
    storage.close()

    return 0 if totals["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
