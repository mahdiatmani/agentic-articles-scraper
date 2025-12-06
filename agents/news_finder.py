"""
News Finder Agent - Finds news section and analyzes news card structure.
"""

import json
import re
from agents.base_agent import BaseAgent
from utils.storage import Storage


class NewsFinderAgent(BaseAgent):
    """Agent that finds news section and analyzes news card structure."""

    # Models known to support vision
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
        
        # Auto-detect if model supports vision
        model_lower = ollama_model.lower()
        is_vision_model = any(v in model_lower for v in self.VISION_MODELS)
        
        if use_vision and not is_vision_model:
            print(f"⚠️ Model '{ollama_model}' is text-only, disabling vision mode")
            self.use_vision = False
        else:
            self.use_vision = use_vision
            
        self.storage = Storage(uri=mongo_uri, database=mongo_db)

    def _get_page_html_sample(self) -> str:
        """Get a simplified HTML sample of the page for analysis."""
        return self.page.evaluate("""
            () => {
                // Get main content area, avoid headers/footers
                const main = document.querySelector('main, [role="main"], .main, #main, article, .content, #content') || document.body;
                
                // Clone and simplify
                const clone = main.cloneNode(true);
                
                // Remove scripts, styles, etc.
                clone.querySelectorAll('script, style, noscript, iframe, svg, path, defs').forEach(el => el.remove());
                
                // Get simplified HTML (first 8000 chars)
                return clone.innerHTML.substring(0, 8000);
            }
        """)

    def _get_repeated_elements(self) -> list[dict]:
        """Find repeated element patterns that could be news cards."""
        return self.page.evaluate("""
            () => {
                const results = [];
                
                // More specific selectors for news cards
                const selectors = [
                    // Specific news patterns
                    '.news-item', '.news-card', '.news-article', '.news-teaser',
                    '.article-card', '.article-item', '.article-teaser',
                    '.story-card', '.story-item', '.post-item', '.post-card',
                    '.card-news', '.item-news', '.teaser-news',
                    '.views-row', '.view-content > div', '.listing-item',
                    // Generic but common patterns
                    '[class*="news-"][class*="item"]', '[class*="news-"][class*="card"]',
                    '[class*="article-"][class*="item"]', '[class*="article-"][class*="card"]',
                    '[class*="teaser"]', '[class*="listing"]',
                    // Structural patterns
                    'article.card', 'article.teaser', 'article.item',
                    '.card:has(time)', '.card:has([datetime])', 
                    'article:has(time)', 'article:has([datetime])',
                    // List patterns
                    'ul.news li', 'ul.articles li', '.news-list li', '.article-list li',
                    'div[class*="grid"] > article', 'div[class*="list"] > article',
                ];
                
                const seenSelectors = new Set();
                
                for (const selector of selectors) {
                    try {
                        const elements = document.querySelectorAll(selector);
                        if (elements.length >= 3 && elements.length <= 100) {
                            const sample = elements[0];
                            const rect = sample.getBoundingClientRect();
                            
                            // Skip tiny or invisible elements
                            if (rect.width < 150 || rect.height < 80) continue;
                            
                            // Check for news-like content
                            const hasLink = sample.querySelector('a[href*="/news"], a[href*="/article"], a[href*="/story"], a[href*="/post"], a[href*="202"]') !== null 
                                         || sample.querySelector('a') !== null;
                            const hasHeading = sample.querySelector('h1, h2, h3, h4, h5, h6') !== null;
                            const hasDate = sample.querySelector('time, [datetime], .date, .time, [class*="date"]') !== null
                                         || /\\d{1,2}[\\/-]\\d{1,2}[\\/-]\\d{2,4}|\\d{4}[\\/-]\\d{1,2}[\\/-]\\d{1,2}|yesterday|today|ago|\\d{1,2}:\\d{2}/i.test(sample.innerText);
                            const hasImage = sample.querySelector('img') !== null;
                            const hasParagraph = sample.querySelector('p') !== null;
                            const hasCategory = sample.querySelector('.category, .tag, [class*="category"], [class*="tag"], .label') !== null;
                            
                            // Must have a heading and either date, category, or looks like news
                            const isNewsLike = hasHeading && (hasDate || hasCategory || hasImage);
                            
                            if (hasLink && isNewsLike) {
                                // Get unique identifier
                                const selectorId = selector + '_' + elements.length;
                                if (seenSelectors.has(selectorId)) continue;
                                seenSelectors.add(selectorId);
                                
                                // Extract sample headline
                                const headingEl = sample.querySelector('h1, h2, h3, h4, h5, h6');
                                const sampleTitle = headingEl ? headingEl.innerText?.trim().substring(0, 100) : '';
                                
                                results.push({
                                    selector: selector,
                                    count: elements.length,
                                    hasHeading: hasHeading,
                                    hasImage: hasImage,
                                    hasDate: hasDate,
                                    hasCategory: hasCategory,
                                    hasParagraph: hasParagraph,
                                    sampleTitle: sampleTitle,
                                    sampleText: sample.innerText?.substring(0, 200) || '',
                                    sampleHtml: sample.outerHTML?.substring(0, 800) || '',
                                    // Score for ranking
                                    score: (hasHeading ? 3 : 0) + (hasDate ? 3 : 0) + (hasCategory ? 2 : 0) + (hasImage ? 1 : 0) + (hasParagraph ? 1 : 0)
                                });
                            }
                        }
                    } catch (e) {
                        // Selector failed, skip it
                    }
                }
                
                // Also try to find by analyzing the DOM structure
                // Look for repeated sibling elements with similar structure
                const containers = document.querySelectorAll('main, [role="main"], .content, #content, .news, .articles, [class*="news"], [class*="article"]');
                for (const container of containers) {
                    const children = container.children;
                    if (children.length >= 3) {
                        const firstChild = children[0];
                        const tagName = firstChild.tagName;
                        const className = firstChild.className?.split(' ')[0];
                        
                        if (className && className.length > 2) {
                            const potentialCards = container.querySelectorAll(':scope > .' + className);
                            if (potentialCards.length >= 3) {
                                const sample = potentialCards[0];
                                const hasHeading = sample.querySelector('h1, h2, h3, h4, h5, h6') !== null;
                                const hasLink = sample.querySelector('a') !== null;
                                const hasDate = sample.querySelector('time, [datetime], .date') !== null 
                                             || /\\d{1,2}[\\/-]\\d{1,2}[\\/-]\\d{2,4}/i.test(sample.innerText);
                                
                                if (hasHeading && hasLink) {
                                    const headingEl = sample.querySelector('h1, h2, h3, h4, h5, h6');
                                    results.push({
                                        selector: '.' + className,
                                        count: potentialCards.length,
                                        hasHeading: true,
                                        hasImage: sample.querySelector('img') !== null,
                                        hasDate: hasDate,
                                        hasCategory: sample.querySelector('[class*="category"], [class*="tag"]') !== null,
                                        hasParagraph: sample.querySelector('p') !== null,
                                        sampleTitle: headingEl?.innerText?.trim().substring(0, 100) || '',
                                        sampleText: sample.innerText?.substring(0, 200) || '',
                                        sampleHtml: sample.outerHTML?.substring(0, 800) || '',
                                        score: 5 + (hasDate ? 3 : 0)
                                    });
                                }
                            }
                        }
                    }
                }
                
                // Sort by score (best matches first)
                results.sort((a, b) => b.score - a.score);
                
                return results;
            }
        """)

    def find_news_section(self) -> dict | None:
        """Find the news section link on the page."""
        elements = self.get_clickable_elements()
        links = [el for el in elements if el.get("href") and el["tag"] == "a"]
        
        # Filter to likely navigation links (shorter text, not too long URLs)
        nav_links = []
        for el in links:
            text = (el.get("text") or el.get("ariaLabel") or el.get("title") or "").strip()
            href = el.get("href", "")
            # Keep only short text links (navigation-like) 
            if text and len(text) < 50 and len(href) < 150:
                nav_links.append(el)
        
        # Limit to first 50 links to avoid request too large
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

        if self.use_vision:
            try:
                screenshot = self.take_screenshot()
                response = self.ollama.generate(prompt, images=[screenshot])
            except Exception as e:
                print(f"   ⚠️ Vision failed, using text-only: {str(e)[:40]}")
                response = self.ollama.generate(prompt)
        else:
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
                        "reason": parsed.get("reason", ""),
                    }
        except Exception as e:
            print(f"⚠️ Parse error: {e}")
        
        return None

    def analyze_news_structure(self) -> dict | None:
        """Analyze the news card structure on the current page."""
        # First, get repeated elements that could be news cards
        patterns = self._get_repeated_elements()
        
        if not patterns:
            print("   No repeated patterns found, using LLM to analyze HTML...")
            return self._analyze_with_llm()
        
        # Limit to top 10 patterns (already sorted by score)
        patterns = patterns[:10]
        
        # Ask LLM to pick the best pattern and identify selectors
        patterns_text = "\n".join([
            f"[{i}] selector='{p['selector']}' count={p['count']} hasDate={p.get('hasDate', False)} hasCategory={p.get('hasCategory', False)} score={p.get('score', 0)}\n    Title: {p.get('sampleTitle', 'N/A')[:60]}\n    Text: {p['sampleText'][:80]}"
            for i, p in enumerate(patterns)
        ])

        prompt = f"""Analyze these repeated element patterns from a NEWS PAGE.
Find the pattern that contains ACTUAL NEWS ARTICLE cards (not navigation or promo items).

NEWS ARTICLE cards typically have:
- A headline/title (the article title)
- A date (when published)
- Sometimes a category tag
- Sometimes a description/summary
- Sometimes an image

PATTERNS FOUND:
{patterns_text}

Pick the pattern that contains NEWS ARTICLES and identify CSS selectors for:
- card: The container element for each news article
- title: The headline element (h2, h3, etc.)
- link: The link to the full article
- description: Summary text paragraph (if any)
- image: The thumbnail image (if any)
- date: The date element (if any)
- category: The category/tag element (if any)

Return JSON only:
{{
    "pattern_index": <number>,
    "card": "<css selector for card>",
    "title": "<css selector for title within card>",
    "link": "<css selector for link within card>",
    "description": "<css selector or empty string>",
    "image": "<css selector or empty string>",
    "date": "<css selector or empty string>",
    "category": "<css selector or empty string>"
}}"""

        if self.use_vision:
            try:
                screenshot = self.take_screenshot()
                response = self.ollama.generate(prompt, images=[screenshot])
            except Exception as e:
                print(f"   ⚠️ Vision failed, using text-only: {str(e)[:40]}")
                response = self.ollama.generate(prompt)
        else:
            response = self.ollama.generate(prompt)

        try:
            cleaned = re.sub(r'```json?\s*|```', '', response.strip())
            match = re.search(r'\{[\s\S]*?\}', cleaned)
            if match:
                parsed = json.loads(match.group())
                
                # Validate the selectors by testing them
                card_sel = parsed.get("card", "")
                if card_sel:
                    test_count = self.page.locator(card_sel).count()
                    if test_count >= 3:
                        return {
                            "card": card_sel,
                            "title": parsed.get("title", "h2, h3"),
                            "link": parsed.get("link", "a"),
                            "description": parsed.get("description", ""),
                            "image": parsed.get("image", ""),
                            "date": parsed.get("date", ""),
                            "category": parsed.get("category", ""),
                        }
        except Exception as e:
            print(f"⚠️ Parse error: {e}")
        
        # If LLM analysis failed, try to use the best pattern directly
        if patterns and patterns[0].get("score", 0) >= 5:
            best = patterns[0]
            print(f"   Using best pattern directly: {best['selector']}")
            return {
                "card": best["selector"],
                "title": "h2, h3, h4",
                "link": "a",
                "description": "p",
                "image": "img",
                "date": "time, .date, [datetime]",
                "category": ".category, .tag, [class*='category'], [class*='tag']",
            }
        
        return self._analyze_with_llm()

    def _analyze_with_llm(self) -> dict | None:
        """Fallback: Use LLM to analyze page HTML directly."""
        html_sample = self._get_page_html_sample()
        
        prompt = f"""Analyze this HTML from a NEWS PAGE. Find the CSS selectors for NEWS ARTICLE cards.

A news article card typically contains:
- Headline/title (in h2, h3, etc.)
- Publication date
- Category/tag
- Description/summary
- Thumbnail image
- Link to full article

HTML SAMPLE:
{html_sample[:5000]}

Find the repeating element that contains NEWS ARTICLES and identify CSS selectors.

Return JSON only:
{{
    "card": "<css selector for the news card container>",
    "title": "<css selector for headline within card>",
    "link": "<css selector for article link within card>",
    "description": "<css selector for summary or empty>",
    "image": "<css selector for image or empty>",
    "date": "<css selector for date or empty>",
    "category": "<css selector for category/tag or empty>"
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

    def extract_sample_cards(self, selectors: dict, limit: int = 5) -> list[dict]:
        """Extract sample news cards using the identified selectors."""
        if not selectors or not selectors.get("card"):
            return []

        try:
            cards = self.page.locator(selectors["card"]).all()[:limit]
            samples = []
            
            for card in cards:
                sample = {
                    "title": "",
                    "link": "",
                    "description": "",
                    "image": "",
                    "date": "",
                    "category": ""
                }
                
                # Extract title
                if selectors.get("title"):
                    try:
                        title_el = card.locator(selectors["title"]).first
                        sample["title"] = title_el.inner_text(timeout=2000).strip()
                    except:
                        pass
                
                # Extract link
                if selectors.get("link"):
                    try:
                        link_el = card.locator(selectors["link"]).first
                        sample["link"] = link_el.get_attribute("href") or ""
                    except:
                        pass
                
                # Extract description
                if selectors.get("description"):
                    try:
                        desc_el = card.locator(selectors["description"]).first
                        sample["description"] = desc_el.inner_text(timeout=1000).strip()[:200]
                    except:
                        pass
                
                # Extract image
                if selectors.get("image"):
                    try:
                        img_el = card.locator(selectors["image"]).first
                        sample["image"] = img_el.get_attribute("src") or ""
                    except:
                        pass
                
                # Extract date
                if selectors.get("date"):
                    try:
                        date_el = card.locator(selectors["date"]).first
                        sample["date"] = date_el.inner_text(timeout=1000).strip()
                    except:
                        pass
                
                # Extract category
                if selectors.get("category"):
                    try:
                        cat_el = card.locator(selectors["category"]).first
                        sample["category"] = cat_el.inner_text(timeout=1000).strip()
                    except:
                        pass
                
                # Only add if we have a title (actual news article)
                if sample["title"]:
                    samples.append(sample)
            
            return samples
        except Exception as e:
            print(f"⚠️ Error extracting samples: {e}")
            return []

    def run(self, url: str, skip_existing: bool = True) -> dict:
        """
        Run the agent on a URL to find news section and analyze structure.
        
        Args:
            url: URL to navigate to
            skip_existing: Skip if site already exists in database
        
        Returns:
            Result dict with news_url and selectors
        """
        result = {
            "success": False,
            "source_url": url,
            "news_url": None,
            "selectors": None,
            "sample_cards": [],
            "error": None,
            "skipped": False,
        }

        # Check if site already exists
        if skip_existing and self.storage.site_exists(url):
            print(f"⏭️ Site already exists in database, skipping...")
            result["skipped"] = True
            result["success"] = True
            existing = self.storage.get_structure_by_site(url)
            if existing:
                result["news_url"] = existing.get("news_url")
                result["selectors"] = existing.get("selectors")
            return result

        try:
            # Step 1: Navigate to the site
            print(f"🌐 Navigating to {url}...")
            self.navigate(url)
            print(f"📄 Page: {self.page.title()}")

            # Step 2: Find the news section
            print(f"🔍 Looking for News section...")
            news_link = self.find_news_section()
            
            if news_link:
                result["news_url"] = news_link["href"]
                print(f"✅ Found: {news_link['text']} -> {news_link['href']}")
                
                # Save site info
                self.storage.save_site(url, news_link["href"], news_link.get("reason", ""))
                
                # Step 3: Navigate to news section
                print(f"\n🌐 Going to news section...")
                self.navigate(news_link["href"])
                print(f"📄 Page: {self.page.title()}")
            else:
                # Maybe we're already on a news page
                print("⚠️ No news link found, analyzing current page...")
                result["news_url"] = url

            # Step 4: Analyze news card structure
            print(f"\n🔍 Analyzing news card structure...")
            selectors = self.analyze_news_structure()
            
            if selectors:
                result["selectors"] = selectors
                print(f"✅ Found structure:")
                print(f"   Card:     {selectors.get('card', 'N/A')}")
                print(f"   Title:    {selectors.get('title', 'N/A')}")
                print(f"   Link:     {selectors.get('link', 'N/A')}")
                if selectors.get('date'):
                    print(f"   Date:     {selectors.get('date')}")
                if selectors.get('category'):
                    print(f"   Category: {selectors.get('category')}")
                
                # Step 5: Extract sample cards
                print(f"\n📰 Extracting sample cards...")
                samples = self.extract_sample_cards(selectors)
                result["sample_cards"] = samples
                
                if samples:
                    print(f"✅ Found {len(samples)} news articles:")
                    for i, s in enumerate(samples, 1):
                        title = s['title'][:50] if s['title'] else '(no title)'
                        date_str = f" [{s['date']}]" if s.get('date') else ""
                        print(f"   {i}. {title}...{date_str}")
                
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
                    sample_cards=samples,
                )
                print(f"\n💾 Saved to database")
                
                result["success"] = True
            else:
                result["error"] = "Could not identify news card structure"
                print("❌ Could not identify news card structure")

        except Exception as e:
            result["error"] = str(e)
            print(f"❌ Error: {e}")

        return result

    def stop_browser(self):
        """Clean up resources."""
        super().stop_browser()
        self.storage.close()
